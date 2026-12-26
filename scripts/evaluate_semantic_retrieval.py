
import json
import sys
from pathlib import Path
from urllib.parse import urlparse
from collections import defaultdict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.semantic_retriever import SemanticRetriever


EVALUATION_PATH = (
    PROJECT_ROOT / "data/evaluation/heldout_bugs.jsonl"
)

GROUND_TRUTH_PATH = (
    PROJECT_ROOT / "data/evaluation/heldout_ground_truth.jsonl"
)

TOP_K = 5
TARGET_REPOSITORY = "microsoft/vscode"


def load_jsonl(path):
    records = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON in {path}, line {line_number}"
                ) from exc

    return records


def get_pr_repository(pr):
    url = pr.get("html_url", "")

    if not url:
        return None

    parts = urlparse(url).path.strip("/").split("/")

    if len(parts) >= 3 and parts[2] == "pull":
        return f"{parts[0]}/{parts[1]}".lower()

    return None


def normalize_path(path):
    return path.replace("\\", "/").strip("/").lower()


def get_vscode_files(record):
    """Extract changed files only from microsoft/vscode PRs."""

    files = set()

    for pr in record.get("verified_prs", []):
        repository = (
            pr.get("repository")
            or get_pr_repository(pr)
        )

        if repository != TARGET_REPOSITORY:
            continue

        for changed_file in pr.get("changed_files", []):
            filename = changed_file.get("filename")

            if filename:
                files.add(normalize_path(filename))

    return files



def get_subsystems(files):
    """
    Identify more specific VS Code module areas.

    Examples:
    src/vs/workbench/contrib/terminal/browser/a.ts
        -> src/vs/workbench/contrib/terminal

    src/vs/platform/extensionManagement/common/a.ts
        -> src/vs/platform/extensionManagement

    extensions/copilot/src/a.ts
        -> extensions/copilot
    """

    subsystems = set()

    for filename in files:
        parts = filename.split("/")

        if len(parts) >= 5 and parts[:4] == [
            "src", "vs", "workbench", "contrib"
        ]:
            subsystem = "/".join(parts[:5])

        elif len(parts) >= 4 and parts[:2] == ["src", "vs"]:
            subsystem = "/".join(parts[:4])

        else:
            subsystem = "/".join(parts[:2])

        if subsystem:
            subsystems.add(subsystem)

    return subsystems


def calculate_metrics(per_query_results, total_queries):
    eligible = [
        item for item in per_query_results
        if item["total_relevant"] > 0
    ]

    if not eligible:
        return {
            "eligible_queries": 0,
            "hit_at_5": 0.0,
            "mrr_at_5": 0.0,
            "precision_at_5": 0.0,
            "recall_at_5": 0.0,
        }

    hit_count = 0
    reciprocal_ranks = []
    precisions = []
    recalls = []

    for item in eligible:
        relevant_ranks = item["relevant_ranks"]

        if relevant_ranks:
            hit_count += 1
            reciprocal_ranks.append(
                1.0 / min(relevant_ranks)
            )
        else:
            reciprocal_ranks.append(0.0)

        retrieved_relevant = len(relevant_ranks)

        precisions.append(
            retrieved_relevant / TOP_K
        )

        recalls.append(
            retrieved_relevant / item["total_relevant"]
        )

    return {
        "eligible_queries": len(eligible),
        "hit_at_5": hit_count / len(eligible),
        "mrr_at_5": sum(reciprocal_ranks) / len(eligible),
        "precision_at_5": sum(precisions) / len(eligible),
        "recall_at_5": sum(recalls) / len(eligible),
        "all_query_count": total_queries,
        "eligible_query_coverage": len(eligible) / total_queries,
        "hit_at_5_all_queries": hit_count / total_queries,
    }


def evaluate():
    print("=" * 70)
    print("PHASE 2E - SEMANTIC RETRIEVAL EVALUATION")
    print("=" * 70)

    evaluation_records = load_jsonl(EVALUATION_PATH)
    ground_truth_records = load_jsonl(GROUND_TRUTH_PATH)

    print(f"\nEvaluation issues: {len(evaluation_records)}")
    print(f"Ground-truth records: {len(ground_truth_records)}")

    # Ground truth is used only for scoring, never for retrieval.
    ground_truth_by_id = {
        record["issue_number"]: record
        for record in ground_truth_records
    }

    if len(ground_truth_by_id) != len(ground_truth_records):
        raise ValueError("Duplicate issue numbers in ground truth.")

    retriever = SemanticRetriever()

    exact_results = []
    subsystem_results = []

    no_exact_matches = 0
    no_subsystem_matches = 0
    missing_ground_truth = 0

    print("\nRunning retrieval evaluation...")
    print("-" * 70)

    for position, evaluation_issue in enumerate(
        evaluation_records, start=1
    ):
        issue_number = evaluation_issue["issue_number"]

        if issue_number not in ground_truth_by_id:
            missing_ground_truth += 1
            continue

        ground_truth = ground_truth_by_id[issue_number]

        evaluation_files = get_vscode_files(ground_truth)
        evaluation_subsystems = get_subsystems(evaluation_files)

        if not evaluation_files:
            no_exact_matches += 1
            no_subsystem_matches += 1
            continue

        query = (
            evaluation_issue.get("title", "")
            + "\n\n"
            + evaluation_issue.get("body", "")
        ).strip()

        if not query:
            continue

        # No ground-truth information enters this search call.
        retrieved = retriever.search(
            query=query,
            top_k=TOP_K,
        )

        exact_relevant_ids = set()
        subsystem_relevant_ids = set()

        # Determine relevance against the complete historical corpus.
        # The historical metadata is read-only and never modified.
        for historical in retriever.metadata:
            historical_id = historical["document_id"]

            historical_files = get_vscode_files(historical)

            if evaluation_files.intersection(historical_files):
                exact_relevant_ids.add(historical_id)

            historical_subsystems = get_subsystems(
                historical_files
            )

            if evaluation_subsystems.intersection(
                historical_subsystems
            ):
                subsystem_relevant_ids.add(historical_id)

        retrieved_ids = [
            item["document_id"] for item in retrieved
        ]

        exact_ranks = [
            rank
            for rank, document_id in enumerate(
                retrieved_ids, start=1
            )
            if document_id in exact_relevant_ids
        ]

        subsystem_ranks = [
            rank
            for rank, document_id in enumerate(
                retrieved_ids, start=1
            )
            if document_id in subsystem_relevant_ids
        ]

        if not exact_relevant_ids:
            no_exact_matches += 1

        if not subsystem_relevant_ids:
            no_subsystem_matches += 1

        exact_results.append({
            "issue_number": issue_number,
            "total_relevant": len(exact_relevant_ids),
            "relevant_ranks": exact_ranks,
        })

        subsystem_results.append({
            "issue_number": issue_number,
            "total_relevant": len(subsystem_relevant_ids),
            "relevant_ranks": subsystem_ranks,
        })

        if position % 10 == 0:
            print(
                f"Processed {position}/"
                f"{len(evaluation_records)} issues"
            )

    exact_metrics = calculate_metrics(
        exact_results,
        len(evaluation_records),
    )

    subsystem_metrics = calculate_metrics(
        subsystem_results,
        len(evaluation_records),
    )

    print("\n" + "=" * 70)
    print("EVALUATION SUMMARY")
    print("=" * 70)

    print(f"Total evaluation issues: {len(evaluation_records)}")
    print(f"Missing ground truth: {missing_ground_truth}")
    print(f"No exact file matches: {no_exact_matches}")
    print(f"No subsystem matches: {no_subsystem_matches}")

    for name, metrics in [
        ("EXACT FILE RELEVANCE", exact_metrics),
        ("SUBSYSTEM RELEVANCE", subsystem_metrics),
    ]:
        print(f"\n{name}")
        print("-" * 70)

        for metric, value in metrics.items():
            if isinstance(value, float):
                print(f"{metric}: {value:.4f}")
            else:
                print(f"{metric}: {value}")

    report = {
        "evaluation_type": "historical_code_change_overlap",
        "repository": TARGET_REPOSITORY,
        "total_evaluation_issues": len(evaluation_records),
        "missing_ground_truth": missing_ground_truth,
        "no_exact_file_matches": no_exact_matches,
        "no_subsystem_matches": no_subsystem_matches,
        "top_k": TOP_K,
        "exact_file_metrics": exact_metrics,
        "subsystem_metrics": subsystem_metrics,
        "limitations": [
            "File overlap is a proxy for relevance, not semantic equivalence.",
            "Ground truth is used only for scoring.",
            "Only microsoft/vscode PR file paths are compared.",
            "Evaluation issues are not added to the historical index.",
        ],
    }

    report_path = (
        PROJECT_ROOT
        / "data/reports/phase2e_retrieval_evaluation.json"
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with report_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\nReport saved:")
    print(report_path)

    print("\nPHASE 2E EVALUATION COMPLETED.")


if __name__ == "__main__":
    evaluate()
