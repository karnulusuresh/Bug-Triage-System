
import json
import sys
from pathlib import Path
from urllib.parse import urlparse
from collections import defaultdict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.hybrid_retriever import HybridRetriever


EVALUATION_PATH = PROJECT_ROOT / "data/evaluation/heldout_bugs.jsonl"
GROUND_TRUTH_PATH = PROJECT_ROOT / "data/evaluation/heldout_ground_truth.jsonl"

METADATA_PATH = (
    PROJECT_ROOT
    / "data/processed/embeddings/historical_embedding_metadata.jsonl"
)

REPORT_PATH = (
    PROJECT_ROOT
    / "data/reports/phase2e2_comparative_retrieval_report.json"
)

TOP_K = 5
CANDIDATE_K = 100
RRF_K = 60
TARGET_REPOSITORY = "microsoft/vscode"

METHODS = ["dense", "sparse", "hybrid"]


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
    Preserve the subsystem grouping from Phase 2E.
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


def fuse_rrf(dense_results, sparse_results):
    """
    Reciprocal Rank Fusion using the same formula and
    RRF constant as HybridRetriever.
    """

    fused_scores = defaultdict(float)

    for rank, result in enumerate(dense_results, start=1):
        document_id = result["document_id"]
        fused_scores[document_id] += 1.0 / (RRF_K + rank)

    for rank, result in enumerate(sparse_results, start=1):
        document_id = result["document_id"]
        fused_scores[document_id] += 1.0 / (RRF_K + rank)

    ranked = sorted(
        fused_scores.items(),
        key=lambda item: item[1],
        reverse=True
    )

    dense_by_id = {
        item["document_id"]: item
        for item in dense_results
    }

    sparse_by_id = {
        item["document_id"]: item
        for item in sparse_results
    }

    results = []

    for rank, (document_id, score) in enumerate(
        ranked[:TOP_K], start=1
    ):
        item = (
            dense_by_id.get(document_id)
            or sparse_by_id[document_id]
        )

        results.append({
            **item,
            "rank": rank,
            "score": score
        })

    return results


def calculate_metrics(per_query_results, total_queries):
    eligible = [
        item for item in per_query_results
        if item["total_relevant"] > 0
    ]

    if not eligible:
        return {
            "eligible_queries": 0,
            "eligible_query_coverage": 0.0,
            "hit_at_5": 0.0,
            "hit_at_5_all_queries": 0.0,
            "mrr_at_5": 0.0,
            "precision_at_5": 0.0,
            "recall_at_5": 0.0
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
        "eligible_query_coverage": len(eligible) / total_queries,
        "hit_at_5": hit_count / len(eligible),
        "hit_at_5_all_queries": hit_count / total_queries,
        "mrr_at_5": sum(reciprocal_ranks) / len(eligible),
        "precision_at_5": sum(precisions) / len(eligible),
        "recall_at_5": sum(recalls) / len(eligible)
    }


def evaluate():
    print("=" * 75)
    print("PHASE 2E.2 - COMPARATIVE RETRIEVAL EVALUATION")
    print("=" * 75)

    evaluation_records = load_jsonl(EVALUATION_PATH)
    ground_truth_records = load_jsonl(GROUND_TRUTH_PATH)
    historical_metadata = load_jsonl(METADATA_PATH)

    print(f"\nEvaluation issues: {len(evaluation_records)}")
    print(f"Ground-truth records: {len(ground_truth_records)}")
    print(f"Historical documents: {len(historical_metadata)}")

    ground_truth_by_id = {
        record["issue_number"]: record
        for record in ground_truth_records
    }

    if len(ground_truth_by_id) != len(ground_truth_records):
        raise ValueError("Duplicate issue numbers in ground truth.")

    # Initialize retrieval components once.
    retriever = HybridRetriever(
        rrf_k=RRF_K,
        candidate_k=CANDIDATE_K
    )

    # Precompute historical file and subsystem information.
    historical_relevance_data = []

    for historical in historical_metadata:
        historical_files = get_vscode_files(historical)

        historical_relevance_data.append({
            "document_id": historical["document_id"],
            "files": historical_files,
            "subsystems": get_subsystems(historical_files)
        })

    results = {
        method: {
            "exact": [],
            "subsystem": []
        }
        for method in METHODS
    }

    missing_ground_truth = 0
    missing_files = 0
    no_exact_matches = 0
    no_subsystem_matches = 0
    processed_queries = 0

    print("\nRunning evaluation...")
    print("-" * 75)

    for position, evaluation_issue in enumerate(
        evaluation_records, start=1
    ):
        issue_number = evaluation_issue["issue_number"]

        if issue_number not in ground_truth_by_id:
            missing_ground_truth += 1
            continue

        ground_truth = ground_truth_by_id[issue_number]

        evaluation_files = get_vscode_files(ground_truth)

        if not evaluation_files:
            missing_files += 1
            no_exact_matches += 1
            no_subsystem_matches += 1
            continue

        evaluation_subsystems = get_subsystems(evaluation_files)

        query = (
            evaluation_issue.get("title", "")
            + "\n\n"
            + evaluation_issue.get("body", "")
        ).strip()

        if not query:
            continue

        # Build relevance sets exclusively for evaluation scoring.
        exact_relevant_ids = set()
        subsystem_relevant_ids = set()

        for historical in historical_relevance_data:
            historical_id = historical["document_id"]

            if evaluation_files.intersection(historical["files"]):
                exact_relevant_ids.add(historical_id)

            if evaluation_subsystems.intersection(
                historical["subsystems"]
            ):
                subsystem_relevant_ids.add(historical_id)

        if not exact_relevant_ids:
            no_exact_matches += 1

        if not subsystem_relevant_ids:
            no_subsystem_matches += 1

        # Retrieval receives only the evaluation issue's title/body.
        dense_results = retriever.search_dense(
            query=query,
            top_k=CANDIDATE_K
        )

        sparse_results = retriever.search_sparse(
            query=query,
            top_k=CANDIDATE_K
        )

        hybrid_results = fuse_rrf(
            dense_results,
            sparse_results
        )

        method_results = {
            "dense": dense_results[:TOP_K],
            "sparse": sparse_results[:TOP_K],
            "hybrid": hybrid_results
        }

        for method, retrieved in method_results.items():
            retrieved_ids = [
                item["document_id"]
                for item in retrieved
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

            results[method]["exact"].append({
                "issue_number": issue_number,
                "total_relevant": len(exact_relevant_ids),
                "relevant_ranks": exact_ranks
            })

            results[method]["subsystem"].append({
                "issue_number": issue_number,
                "total_relevant": len(subsystem_relevant_ids),
                "relevant_ranks": subsystem_ranks
            })

        processed_queries += 1

        if position % 10 == 0:
            print(
                f"Processed {position}/"
                f"{len(evaluation_records)} evaluation issues"
            )

    # Calculate metrics independently for all three methods.
    report_results = {}

    for method in METHODS:
        report_results[method] = {
            "exact_file_metrics": calculate_metrics(
                results[method]["exact"],
                len(evaluation_records)
            ),
            "subsystem_metrics": calculate_metrics(
                results[method]["subsystem"],
                len(evaluation_records)
            )
        }

    print("\n" + "=" * 75)
    print("COMPARATIVE RESULTS")
    print("=" * 75)

    for relevance_type, metric_key in [
        ("EXACT FILE RELEVANCE", "exact_file_metrics"),
        ("SUBSYSTEM RELEVANCE", "subsystem_metrics")
    ]:
        print(f"\n{relevance_type}")
        print("-" * 75)

        print(
            f"{'Method':<12}"
            f"{'Hit@5':>12}"
            f"{'MRR@5':>12}"
            f"{'Precision':>12}"
            f"{'Recall':>12}"
            f"{'Coverage':>12}"
        )

        for method in METHODS:
            metrics = report_results[method][metric_key]

            print(
                f"{method:<12}"
                f"{metrics['hit_at_5']:>12.4f}"
                f"{metrics['mrr_at_5']:>12.4f}"
                f"{metrics['precision_at_5']:>12.4f}"
                f"{metrics['recall_at_5']:>12.4f}"
                f"{metrics['eligible_query_coverage']:>12.4f}"
            )

    print("\n" + "=" * 75)
    print("DATASET VALIDATION")
    print("=" * 75)

    print(f"Total evaluation issues: {len(evaluation_records)}")
    print(f"Processed queries: {processed_queries}")
    print(f"Missing ground truth: {missing_ground_truth}")
    print(f"Issues without VS Code changed files: {missing_files}")
    print(f"No exact-file matches: {no_exact_matches}")
    print(f"No subsystem matches: {no_subsystem_matches}")

    report = {
        "evaluation_type": "comparative_historical_code_change_overlap",
        "repository": TARGET_REPOSITORY,
        "total_evaluation_issues": len(evaluation_records),
        "processed_queries": processed_queries,
        "missing_ground_truth": missing_ground_truth,
        "issues_without_vscode_files": missing_files,
        "no_exact_file_matches": no_exact_matches,
        "no_subsystem_matches": no_subsystem_matches,
        "top_k": TOP_K,
        "candidate_k": CANDIDATE_K,
        "rrf_k": RRF_K,
        "methods": report_results,
        "limitations": [
            "File overlap is a proxy for relevance, not semantic equivalence.",
            "Ground truth is used only for evaluation scoring.",
            "Only microsoft/vscode PR file paths are compared.",
            "Evaluation issues are not added to the historical index.",
            "Recall is a proxy based on historical code-change overlap.",
            "GitHub issue and PR data do not establish actual internal team ownership."
        ]
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_PATH.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\nReport saved:")
    print(REPORT_PATH)

    print("\nPHASE 2E.2 COMPLETED.")


if __name__ == "__main__":
    evaluate()
