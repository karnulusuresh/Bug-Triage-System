
import json
import sys
from pathlib import Path
from urllib.parse import urlparse
from collections import Counter

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sentence_transformers import CrossEncoder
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
    "phase2f6_retrieval_error_analysis.json"
)

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
CANDIDATE_K = 20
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
    return path.replace("\\", "/").strip("/").lower()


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


def classify_case(candidate_ids, dense_ids, reranked_ids, relevant_ids):
    candidate_hits = set(candidate_ids) & relevant_ids
    dense_hits = set(dense_ids) & relevant_ids
    reranked_hits = set(reranked_ids) & relevant_ids

    if not candidate_hits:
        category = "candidate_generation_failure"

    elif not dense_hits:
        category = "dense_ranking_failure"

    elif not reranked_hits:
        category = "reranking_regression"

    elif not dense_hits and reranked_hits:
        category = "reranking_improvement"

    else:
        dense_rank = min(
            i for i, doc_id in enumerate(dense_ids, 1)
            if doc_id in relevant_ids
        )
        reranked_rank = min(
            i for i, doc_id in enumerate(reranked_ids, 1)
            if doc_id in relevant_ids
        )

        if reranked_rank < dense_rank:
            category = "reranking_rank_improvement"
        elif reranked_rank > dense_rank:
            category = "reranking_rank_degradation"
        else:
            category = "stable_relevant_rank"

    return {
        "category": category,
        "candidate_relevant_count": len(candidate_hits),
        "dense_top5_relevant_count": len(dense_hits),
        "reranked_top5_relevant_count": len(reranked_hits),
        "candidate_relevant_ids": sorted(candidate_hits),
        "dense_top5_relevant_ids": sorted(dense_hits),
        "reranked_top5_relevant_ids": sorted(reranked_hits),
    }


def analyze_metric(relevant_ids, candidate_ids, dense_ids, reranked_ids):
    if not relevant_ids:
        return {
            "eligible": False,
            "total_relevant": 0,
            "candidate_recall_at_20": None,
            "dense_hit_at_5": None,
            "reranked_hit_at_5": None,
            "category": "no_ground_truth_relevance",
        }

    candidate_hits = set(candidate_ids) & relevant_ids
    dense_hits = set(dense_ids) & relevant_ids
    reranked_hits = set(reranked_ids) & relevant_ids

    classification = classify_case(
        candidate_ids,
        dense_ids,
        reranked_ids,
        relevant_ids,
    )

    return {
        "eligible": True,
        "total_relevant": len(relevant_ids),
        "candidate_relevant_count": len(candidate_hits),
        "dense_top5_relevant_count": len(dense_hits),
        "reranked_top5_relevant_count": len(reranked_hits),
        "candidate_recall_at_20": (
            len(candidate_hits) / len(relevant_ids)
        ),
        "dense_hit_at_5": bool(dense_hits),
        "reranked_hit_at_5": bool(reranked_hits),
        "dense_relevant_ranks": [
            i for i, doc_id in enumerate(dense_ids, 1)
            if doc_id in relevant_ids
        ],
        "reranked_relevant_ranks": [
            i for i, doc_id in enumerate(reranked_ids, 1)
            if doc_id in relevant_ids
        ],
        **classification,
    }


def main():
    print("=" * 75)
    print("PHASE 2F.6 - RETRIEVAL ERROR ANALYSIS")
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

    corpus_by_id = {
        record["document_id"]: record
        for record in corpus_records
    }

    if len(corpus_by_id) != len(corpus_records):
        raise ValueError("Duplicate document IDs in corpus.")

    print("\nInitializing validation retriever...")

    retriever = SemanticRetriever(
        index_path=INDEX_PATH,
        metadata_path=METADATA_PATH,
        model_name="BAAI/bge-small-en-v1.5",
    )

    metadata_ids = {
        record["document_id"] for record in retriever.metadata
    }

    if metadata_ids != set(corpus_by_id):
        raise ValueError(
            "FAISS metadata and validation corpus document IDs differ."
        )

    print("\nLoading cross-encoder...")
    cross_encoder = CrossEncoder(
        MODEL_NAME,
        max_length=512,
    )

    # Build relevance information from the complete training corpus.
    # Ground truth is used only for scoring, never retrieval.
    historical_evidence = []

    for historical in retriever.metadata:
        historical_files = get_vscode_files(historical)

        historical_evidence.append({
            "document_id": historical["document_id"],
            "files": historical_files,
            "subsystems": get_subsystems(historical_files),
        })

    detailed_results = []
    category_counts = {
        "exact_file": Counter(),
        "subsystem": Counter(),
    }

    missing_ground_truth = 0
    no_exact_matches = 0
    no_subsystem_matches = 0
    empty_queries = 0

    print("\nRunning retrieval error analysis...")
    print("-" * 75)

    for position, issue in enumerate(validation_records, start=1):
        issue_number = issue["issue_number"]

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
            issue.get("title", "")
            + "\n\n"
            + issue.get("body", "")
        ).strip()

        if not query:
            empty_queries += 1
            continue

        # Retrieve top 20 candidates using dense retrieval.
        candidates = retriever.search(
            query=query,
            top_k=CANDIDATE_K,
        )

        candidate_ids = [
            item["document_id"] for item in candidates
        ]

        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError(
                f"Duplicate candidates for issue {issue_number}"
            )

        # Cross-encoder scores query/document pairs.
        pairs = []

        for document_id in candidate_ids:
            document = corpus_by_id[document_id]

            document_text = (
                document.get("title", "")
                + "\n\n"
                + document.get("document_text", "")
            ).strip()

            pairs.append((query, document_text))

        scores = cross_encoder.predict(
            pairs,
            batch_size=16,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

        scores = np.asarray(scores).reshape(-1)

        if len(scores) != len(candidate_ids):
            raise ValueError("Cross-encoder score count mismatch.")

        reranked_items = sorted(
            zip(candidates, scores.tolist()),
            key=lambda item: item[1],
            reverse=True,
        )

        reranked_ids = [
            item["document_id"]
            for item, score in reranked_items
        ]

        reranked_top5 = reranked_ids[:TOP_K]
        dense_top5 = candidate_ids[:TOP_K]

        # Determine relevant historical documents.
        exact_relevant_ids = set()
        subsystem_relevant_ids = set()

        for historical in historical_evidence:
            if evaluation_files.intersection(historical["files"]):
                exact_relevant_ids.add(historical["document_id"])

            if evaluation_subsystems.intersection(
                historical["subsystems"]
            ):
                subsystem_relevant_ids.add(historical["document_id"])

        if not exact_relevant_ids:
            no_exact_matches += 1

        if not subsystem_relevant_ids:
            no_subsystem_matches += 1

        exact_analysis = analyze_metric(
            exact_relevant_ids,
            candidate_ids,
            dense_top5,
            reranked_top5,
        )

        subsystem_analysis = analyze_metric(
            subsystem_relevant_ids,
            candidate_ids,
            dense_top5,
            reranked_top5,
        )

        if exact_analysis["eligible"]:
            category_counts["exact_file"][
                exact_analysis["category"]
            ] += 1

        if subsystem_analysis["eligible"]:
            category_counts["subsystem"][
                subsystem_analysis["category"]
            ] += 1

        dense_results = [
            {
                "rank": rank,
                "document_id": item["document_id"],
                "issue_number": item.get("issue_number"),
                "title": item.get("title"),
                "similarity_score": item.get("similarity_score"),
            }
            for rank, item in enumerate(candidates, start=1)
        ]

        reranked_results = [
            {
                "rank": rank,
                "document_id": item["document_id"],
                "issue_number": item.get("issue_number"),
                "title": item.get("title"),
                "cross_encoder_score": score,
            }
            for rank, (item, score) in enumerate(
                reranked_items, start=1
            )
        ]

        detailed_results.append({
            "issue_number": issue_number,
            "title": issue.get("title", ""),
            "query": query,
            "exact_file_analysis": exact_analysis,
            "subsystem_analysis": subsystem_analysis,
            "dense_candidates": dense_results,
            "reranked_candidates": reranked_results,
        })

        if position % 10 == 0:
            print(
                f"Processed {position}/"
                f"{len(validation_records)} issues"
            )

    report = {
        "phase": "2F.6",
        "analysis_type": "validation_retrieval_error_analysis",
        "validation_issue_count": len(validation_records),
        "ground_truth_count": len(ground_truth_records),
        "training_corpus_count": len(corpus_records),
        "candidate_k": CANDIDATE_K,
        "top_k": TOP_K,
        "missing_ground_truth": missing_ground_truth,
        "no_exact_file_matches": no_exact_matches,
        "no_subsystem_matches": no_subsystem_matches,
        "empty_queries": empty_queries,
        "failure_category_counts": {
            name: dict(counts)
            for name, counts in category_counts.items()
        },
        "issue_level_results": detailed_results,
        "limitations": [
            "File overlap is a proxy for relevance, not semantic equivalence.",
            "Subsystem overlap is a coarse-grained relevance proxy.",
            "Only microsoft/vscode pull request file paths are compared.",
            "Ground truth is used only for relevance scoring.",
            "Validation issues are never added to the retrieval corpus.",
            "Cross-encoder scores are ranking scores, not probabilities.",
            "The analysis evaluates only the top 20 dense candidates.",
        ],
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_PATH.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\n" + "=" * 75)
    print("PHASE 2F.6 SUMMARY")
    print("=" * 75)

    print(f"Validation issues: {len(validation_records)}")
    print(f"Analyzed issues: {len(detailed_results)}")
    print(f"Missing ground truth: {missing_ground_truth}")
    print(f"No exact file matches: {no_exact_matches}")
    print(f"No subsystem matches: {no_subsystem_matches}")
    print(f"Empty queries: {empty_queries}")

    for metric_name, counts in category_counts.items():
        print(f"\n{metric_name.upper()} FAILURE CATEGORIES")
        print("-" * 60)

        for category, count in sorted(counts.items()):
            print(f"{category:<38} {count}")

    print("\nReport saved:")
    print(REPORT_PATH)

    print("\nPHASE 2F.6 COMPLETED.")


if __name__ == "__main__":
    main()
