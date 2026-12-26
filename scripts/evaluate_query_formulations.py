
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.semantic_retriever import SemanticRetriever


VALIDATION_PATH = PROJECT_ROOT / "data/validation/validation_bugs.jsonl"
GROUND_TRUTH_PATH = PROJECT_ROOT / "data/validation/validation_ground_truth.jsonl"
CORPUS_PATH = PROJECT_ROOT / "data/processed/validation_retrieval_corpus.jsonl"

INDEX_PATH = (
    PROJECT_ROOT / "data/processed/embeddings/"
    "validation_training_faiss.index"
)
METADATA_PATH = (
    PROJECT_ROOT / "data/processed/embeddings/"
    "validation_training_embedding_metadata.jsonl"
)

REPORT_PATH = (
    PROJECT_ROOT / "data/reports/"
    "phase2f7_query_formulation_report.json"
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
                    f"Invalid JSON at {path}, line {line_number}"
                ) from exc

    return records


def get_pr_repository(pr):
    repository = pr.get("repository")

    if repository:
        return repository.lower()

    url = pr.get("html_url", "")
    if not url:
        return None

    parts = urlparse(url).path.strip("/").split("/")

    if len(parts) >= 3 and parts[2] == "pull":
        return f"{parts[0]}/{parts[1]}".lower()

    return None


def normalize_path(path):
    """
    Normalize path separators and surrounding slashes.
    Preserve filename and directory casing because GitHub paths
    are case-sensitive.
    """
    return path.replace("\\", "/").strip("/")


def get_vscode_files(record):
    files = set()

    for pr in record.get("verified_prs", []):
        if get_pr_repository(pr) != TARGET_REPOSITORY:
            continue

        for changed_file in pr.get("changed_files", []):
            filename = changed_file.get("filename")

            if filename:
                files.add(normalize_path(filename))

    return files


def get_subsystems(files):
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



def calculate_metrics(query_results, relevant_by_issue, total_issues):
    eligible = [
        result for result in query_results
        if relevant_by_issue.get(result["issue_number"])
    ]

    hit_count = 0
    reciprocal_rank_sum = 0.0
    precision_sum = 0.0
    recall_sum = 0.0

    for result in eligible:
        relevant_ids = relevant_by_issue[result["issue_number"]]
        retrieved_ids = result["retrieved_ids"][:TOP_K]

        relevant_ranks = [
            rank
            for rank, document_id in enumerate(retrieved_ids, start=1)
            if document_id in relevant_ids
        ]

        relevant_retrieved = len(set(retrieved_ids) & relevant_ids)

        if relevant_ranks:
            hit_count += 1
            reciprocal_rank_sum += 1.0 / min(relevant_ranks)

        precision_sum += relevant_retrieved / TOP_K
        recall_sum += relevant_retrieved / len(relevant_ids)

    eligible_count = len(eligible)

    return {
        "eligible_queries": eligible_count,
        "hit_at_5": (
            hit_count / eligible_count if eligible_count else 0.0
        ),
        "mrr_at_5": (
            reciprocal_rank_sum / eligible_count
            if eligible_count else 0.0
        ),
        "precision_at_5": (
            precision_sum / eligible_count
            if eligible_count else 0.0
        ),
        "recall_at_5": (
            recall_sum / eligible_count
            if eligible_count else 0.0
        ),
        "eligible_query_coverage": (
            eligible_count / total_issues if total_issues else 0.0
        ),
        "hit_at_5_all_queries": (
            hit_count / total_issues if total_issues else 0.0
        ),
    }

def main():
    print("=" * 75)
    print("PHASE 2F.7 - QUERY FORMULATION EVALUATION")
    print("=" * 75)

    validation_records = load_jsonl(VALIDATION_PATH)
    ground_truth_records = load_jsonl(GROUND_TRUTH_PATH)
    corpus_records = load_jsonl(CORPUS_PATH)

    print(f"\nValidation issues: {len(validation_records)}")
    print(f"Ground-truth records: {len(ground_truth_records)}")
    print(f"Training corpus documents: {len(corpus_records)}")

    ground_truth_by_id = {
        record["issue_number"]: record
        for record in ground_truth_records
    }

    if len(ground_truth_by_id) != len(ground_truth_records):
        raise ValueError("Duplicate issue numbers in ground truth.")

    corpus_ids = {
        record["document_id"] for record in corpus_records
    }

    if len(corpus_ids) != len(corpus_records):
        raise ValueError("Duplicate document IDs in corpus.")

    print("\nInitializing validation semantic retriever...")

    retriever = SemanticRetriever(
        index_path=INDEX_PATH,
        metadata_path=METADATA_PATH,
        model_name="BAAI/bge-small-en-v1.5",
    )

    metadata_ids = {
        record["document_id"] for record in retriever.metadata
    }

    if metadata_ids != corpus_ids:
        raise ValueError(
            "FAISS metadata and validation corpus IDs do not match."
        )

    # Precompute ground-truth relevance for each validation issue.
    exact_relevant_by_issue = {}
    subsystem_relevant_by_issue = {}

    historical_evidence = []

    for historical in retriever.metadata:
        files = get_vscode_files(historical)

        historical_evidence.append({
            "document_id": historical["document_id"],
            "files": files,
            "subsystems": get_subsystems(files),
        })

    no_exact_matches = 0
    no_subsystem_matches = 0
    missing_ground_truth = 0

    for issue in validation_records:
        issue_number = issue["issue_number"]

        if issue_number not in ground_truth_by_id:
            missing_ground_truth += 1
            continue

        evaluation_files = get_vscode_files(
            ground_truth_by_id[issue_number]
        )
        evaluation_subsystems = get_subsystems(evaluation_files)

        exact_relevant = set()
        subsystem_relevant = set()

        for historical in historical_evidence:
            if evaluation_files.intersection(historical["files"]):
                exact_relevant.add(historical["document_id"])

            if evaluation_subsystems.intersection(
                historical["subsystems"]
            ):
                subsystem_relevant.add(historical["document_id"])

        exact_relevant_by_issue[issue_number] = exact_relevant
        subsystem_relevant_by_issue[issue_number] = subsystem_relevant

        if not exact_relevant:
            no_exact_matches += 1

        if not subsystem_relevant:
            no_subsystem_matches += 1

    query_strategies = {
        "title_only": lambda issue: issue.get("title", "").strip(),
        "body_only": lambda issue: issue.get("body", "").strip(),
        "title_plus_body": lambda issue: (
            issue.get("title", "").strip()
            + "\n\n"
            + issue.get("body", "").strip()
        ).strip(),
    }

    results = {
        strategy: {
            "exact_file": [],
            "subsystem": [],
            "empty_query_count": 0,
        }
        for strategy in query_strategies
    }

    print("\nRunning three query formulation experiments...")
    print("-" * 75)

    for position, issue in enumerate(validation_records, start=1):
        issue_number = issue["issue_number"]

        if issue_number not in ground_truth_by_id:
            continue

        for strategy_name, query_builder in query_strategies.items():
            query = query_builder(issue)

            if not query:
                results[strategy_name]["empty_query_count"] += 1

                results[strategy_name]["exact_file"].append({
                    "issue_number": issue_number,
                    "retrieved_ids": [],
                })

                results[strategy_name]["subsystem"].append({
                    "issue_number": issue_number,
                    "retrieved_ids": [],
                })

                continue

            retrieved = retriever.search(
                query=query,
                top_k=TOP_K,
            )

            retrieved_ids = [
                item["document_id"] for item in retrieved
            ]

            results[strategy_name]["exact_file"].append({
                "issue_number": issue_number,
                "retrieved_ids": retrieved_ids,
            })

            results[strategy_name]["subsystem"].append({
                "issue_number": issue_number,
                "retrieved_ids": retrieved_ids,
            })

        if position % 10 == 0:
            print(
                f"Processed {position}/"
                f"{len(validation_records)} validation issues"
            )

    report_results = {}

    for strategy_name, strategy_results in results.items():
        report_results[strategy_name] = {
            "empty_query_count": strategy_results["empty_query_count"],
            "exact_file": calculate_metrics(
                strategy_results["exact_file"],
                exact_relevant_by_issue,
                len(validation_records),
            ),
            "subsystem": calculate_metrics(
                strategy_results["subsystem"],
                subsystem_relevant_by_issue,
                len(validation_records),
            ),
        }

    report = {
        "phase": "2F.7",
        "experiment": "query_formulation_comparison",
        "validation_issue_count": len(validation_records),
        "ground_truth_count": len(ground_truth_records),
        "training_corpus_count": len(corpus_records),
        "top_k": TOP_K,
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "retrieval_method": "dense_faiss",
        "missing_ground_truth": missing_ground_truth,
        "no_exact_file_matches": no_exact_matches,
        "no_subsystem_matches": no_subsystem_matches,
        "results": report_results,
        "methodology": {
            "title_only": "GitHub issue title",
            "body_only": "GitHub issue body",
            "title_plus_body": "GitHub issue title and body",
            "ground_truth_used_for_retrieval": False,
            "validation_issues_added_to_corpus": False,
            "same_faiss_index_for_all_strategies": True,
            "same_relevance_definitions": True,
        },
        "limitations": [
            "File overlap is a proxy for relevance, not semantic equivalence.",
            "Subsystem overlap is a coarse-grained relevance proxy.",
            "Only microsoft/vscode pull request file paths are compared.",
            "Recall denominator is the number of relevant training documents.",
            "The three strategies use the same embedding model and index.",
        ],
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_PATH.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\n" + "=" * 75)
    print("QUERY FORMULATION EVALUATION SUMMARY")
    print("=" * 75)

    for strategy_name, strategy_result in report_results.items():
        print(f"\n{strategy_name.upper()}")
        print("-" * 60)

        for relevance_type in ["exact_file", "subsystem"]:
            metrics = strategy_result[relevance_type]

            print(f"\n{relevance_type.upper()}")

            for metric in [
                "eligible_queries",
                "hit_at_5",
                "mrr_at_5",
                "precision_at_5",
                "recall_at_5",
                "eligible_query_coverage",
                "hit_at_5_all_queries",
            ]:
                print(f"{metric:<28} {metrics[metric]:.4f}"
                      if isinstance(metrics[metric], float)
                      else f"{metric:<28} {metrics[metric]}")

        print(
            f"\nEmpty queries: "
            f"{strategy_result['empty_query_count']}"
        )

    print("\nReport saved:")
    print(REPORT_PATH)

    print("\nPHASE 2F.7 COMPLETED.")


if __name__ == "__main__":
    main()
