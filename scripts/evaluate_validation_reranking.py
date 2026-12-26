
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from sentence_transformers import CrossEncoder


# ============================================================
# PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.semantic_retriever import SemanticRetriever


VALIDATION_PATH = (
    PROJECT_ROOT / "data/validation/validation_bugs.jsonl"
)

GROUND_TRUTH_PATH = (
    PROJECT_ROOT / "data/validation/validation_ground_truth.jsonl"
)

CORPUS_PATH = (
    PROJECT_ROOT / "data/processed/validation_retrieval_corpus.jsonl"
)

INDEX_PATH = (
    PROJECT_ROOT
    / "data/processed/embeddings/validation_training_faiss.index"
)

METADATA_PATH = (
    PROJECT_ROOT
    / "data/processed/embeddings/validation_training_embedding_metadata.jsonl"
)

REPORT_PATH = (
    PROJECT_ROOT / "data/reports/phase2f5_reranking_evaluation_report.json"
)


# ============================================================
# CONFIGURATION
# ============================================================

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"

CROSS_ENCODER_MODEL = (
    "cross-encoder/ms-marco-MiniLM-L-6-v2"
)

TARGET_REPOSITORY = "microsoft/vscode"

CANDIDATE_K = 20
TOP_K = 5

CROSS_ENCODER_BATCH_SIZE = 16

# Keep this consistent with the existing evaluation methodology.
NORMALIZE_PATHS = True


# ============================================================
# JSONL LOADING
# ============================================================

def load_jsonl(path):

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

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


# ============================================================
# GROUND-TRUTH FILE EXTRACTION
# ============================================================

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

    path = path.replace("\\", "/").strip("/")

    if NORMALIZE_PATHS:
        path = path.lower()

    return path


def get_vscode_files(record):
    """Extract changed files only from microsoft/vscode PRs."""

    files = set()

    for pr in record.get("verified_prs", []):

        repository = get_pr_repository(pr)

        if repository != TARGET_REPOSITORY:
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


# ============================================================
# CROSS-ENCODER DOCUMENT TEXT
# ============================================================

def build_document_text(record):

    title = record.get("title", "")
    body = record.get("document_text", "")

    return (
        str(title).strip()
        + "\n\n"
        + str(body).strip()
    ).strip()


# ============================================================
# METRIC CALCULATION
# ============================================================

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
            "candidate_recall_at_20": 0.0,
            "eligible_query_coverage": 0.0,
            "hit_at_5_all_queries": 0.0,
        }

    hit_count = 0
    reciprocal_ranks = []
    precisions = []
    recalls = []
    candidate_recalls = []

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

        candidate_recalls.append(
            item["candidate_relevant_count"]
            / item["total_relevant"]
        )

    return {
        "eligible_queries": len(eligible),
        "hit_at_5": hit_count / len(eligible),
        "mrr_at_5": sum(reciprocal_ranks) / len(eligible),
        "precision_at_5": sum(precisions) / len(eligible),
        "recall_at_5": sum(recalls) / len(eligible),
        "candidate_recall_at_20": (
            sum(candidate_recalls) / len(eligible)
        ),
        "all_query_count": total_queries,
        "eligible_query_coverage": len(eligible) / total_queries,
        "hit_at_5_all_queries": hit_count / total_queries,
    }


# ============================================================
# EVALUATION
# ============================================================

def evaluate():

    print("=" * 75)
    print("PHASE 2F.5 - VALIDATION CROSS-ENCODER RERANKING EVALUATION")
    print("=" * 75)

    # --------------------------------------------------------
    # Load validation data
    # --------------------------------------------------------

    validation_records = load_jsonl(VALIDATION_PATH)

    ground_truth_records = load_jsonl(GROUND_TRUTH_PATH)

    corpus_records = load_jsonl(CORPUS_PATH)

    print(f"\nValidation queries: {len(validation_records)}")
    print(f"Ground-truth records: {len(ground_truth_records)}")
    print(f"Training corpus documents: {len(corpus_records)}")

    if len(validation_records) != 185:
        raise ValueError(
            f"Expected 185 validation issues, "
            f"got {len(validation_records)}"
        )

    if len(corpus_records) != 740:
        raise ValueError(
            f"Expected 740 training documents, "
            f"got {len(corpus_records)}"
        )

    ground_truth_by_id = {
        record["issue_number"]: record
        for record in ground_truth_records
    }

    if len(ground_truth_by_id) != len(ground_truth_records):
        raise ValueError("Duplicate issue numbers in ground truth.")

    # Corpus documents are used only as reranking candidates.
    corpus_by_id = {
        record["document_id"]: record
        for record in corpus_records
    }

    if len(corpus_by_id) != len(corpus_records):
        raise ValueError("Duplicate document IDs in corpus.")

    # --------------------------------------------------------
    # Initialize validation retriever
    # --------------------------------------------------------

    print("\nInitializing validation semantic retriever...")

    retriever = SemanticRetriever(
        index_path=INDEX_PATH,
        metadata_path=METADATA_PATH,
        model_name=EMBEDDING_MODEL,
    )

    if retriever.index.ntotal != len(corpus_records):
        raise ValueError("Validation index and corpus count mismatch.")

    metadata_ids = [
        record["document_id"]
        for record in retriever.metadata
    ]

    corpus_ids = [
        record["document_id"]
        for record in corpus_records
    ]

    if metadata_ids != corpus_ids:
        raise ValueError(
            "Validation corpus and index metadata ordering mismatch."
        )

    # --------------------------------------------------------
    # Initialize cross-encoder
    # --------------------------------------------------------

    print("\nLoading cross-encoder model...")
    print(f"Model: {CROSS_ENCODER_MODEL}")

    cross_encoder = CrossEncoder(
        CROSS_ENCODER_MODEL,
        max_length=512,
    )

    # --------------------------------------------------------
    # Evaluation containers
    # --------------------------------------------------------

    exact_dense_results = []
    exact_reranked_results = []

    subsystem_dense_results = []
    subsystem_reranked_results = []

    no_exact_matches = 0
    no_subsystem_matches = 0
    missing_ground_truth = 0
    empty_queries = 0

    print("\nRunning validation retrieval and reranking...")
    print("-" * 75)

    # --------------------------------------------------------
    # Process each validation issue
    # --------------------------------------------------------

    for position, evaluation_issue in enumerate(
        validation_records,
        start=1,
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

            empty_queries += 1
            continue

        # ----------------------------------------------------
        # Step 1: Dense retrieval - top 20 candidates
        # ----------------------------------------------------

        candidates = retriever.search(
            query=query,
            top_k=CANDIDATE_K,
        )

        if not candidates:
            continue

        candidate_ids = [
            item["document_id"]
            for item in candidates
        ]

        candidate_documents = [
            corpus_by_id[document_id]
            for document_id in candidate_ids
        ]

        # ----------------------------------------------------
        # Step 2: Cross-encoder reranking
        # ----------------------------------------------------

        pairs = []

        for document in candidate_documents:

            document_text = build_document_text(document)

            pairs.append([
                query,
                document_text,
            ])

        scores = cross_encoder.predict(
            pairs,
            batch_size=CROSS_ENCODER_BATCH_SIZE,
            show_progress_bar=False,
            convert_to_numpy=True,
        )

        scores = np.asarray(scores).reshape(-1)

        if len(scores) != len(candidates):
            raise ValueError(
                "Cross-encoder score count mismatch."
            )

        if not np.isfinite(scores).all():
            raise ValueError(
                "Cross-encoder produced invalid scores."
            )

        # Stable descending sort.
        reranked_positions = sorted(
            range(len(candidates)),
            key=lambda index: (-float(scores[index]), index),
        )

        reranked_candidates = []

        for new_rank, old_position in enumerate(
            reranked_positions,
            start=1,
        ):

            item = dict(candidates[old_position])

            item["rank"] = new_rank
            item["cross_encoder_score"] = float(
                scores[old_position]
            )

            reranked_candidates.append(item)

        dense_top5 = candidates[:TOP_K]

        reranked_top5 = reranked_candidates[:TOP_K]

        # ----------------------------------------------------
        # Step 3: Determine relevance from ground truth
        # ----------------------------------------------------

        exact_relevant_ids = set()
        subsystem_relevant_ids = set()

        # Compare against all 740 historical training documents.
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

        # Candidate recall measures whether FAISS found
        # relevant documents within its top 20.
        exact_candidate_relevant = (
            set(candidate_ids) & exact_relevant_ids
        )

        subsystem_candidate_relevant = (
            set(candidate_ids) & subsystem_relevant_ids
        )

        # Dense top-5 ranks.
        exact_dense_ranks = [
            rank
            for rank, item in enumerate(dense_top5, start=1)
            if item["document_id"] in exact_relevant_ids
        ]

        subsystem_dense_ranks = [
            rank
            for rank, item in enumerate(dense_top5, start=1)
            if item["document_id"] in subsystem_relevant_ids
        ]

        # Reranked top-5 ranks.
        exact_reranked_ranks = [
            rank
            for rank, item in enumerate(reranked_top5, start=1)
            if item["document_id"] in exact_relevant_ids
        ]

        subsystem_reranked_ranks = [
            rank
            for rank, item in enumerate(reranked_top5, start=1)
            if item["document_id"] in subsystem_relevant_ids
        ]

        if not exact_relevant_ids:
            no_exact_matches += 1

        if not subsystem_relevant_ids:
            no_subsystem_matches += 1

        # ----------------------------------------------------
        # Store per-query evaluation results
        # ----------------------------------------------------

        exact_common = {
            "issue_number": issue_number,
            "total_relevant": len(exact_relevant_ids),
            "candidate_relevant_count": len(
                exact_candidate_relevant
            ),
        }

        subsystem_common = {
            "issue_number": issue_number,
            "total_relevant": len(subsystem_relevant_ids),
            "candidate_relevant_count": len(
                subsystem_candidate_relevant
            ),
        }

        exact_dense_results.append({
            **exact_common,
            "relevant_ranks": exact_dense_ranks,
        })

        exact_reranked_results.append({
            **exact_common,
            "relevant_ranks": exact_reranked_ranks,
        })

        subsystem_dense_results.append({
            **subsystem_common,
            "relevant_ranks": subsystem_dense_ranks,
        })

        subsystem_reranked_results.append({
            **subsystem_common,
            "relevant_ranks": subsystem_reranked_ranks,
        })

        if position % 10 == 0:

            print(
                f"Processed {position}/"
                f"{len(validation_records)} validation issues"
            )

    # ========================================================
    # CALCULATE METRICS
    # ========================================================

    total_queries = len(validation_records)

    exact_dense_metrics = calculate_metrics(
        exact_dense_results,
        total_queries,
    )

    exact_reranked_metrics = calculate_metrics(
        exact_reranked_results,
        total_queries,
    )

    subsystem_dense_metrics = calculate_metrics(
        subsystem_dense_results,
        total_queries,
    )

    subsystem_reranked_metrics = calculate_metrics(
        subsystem_reranked_results,
        total_queries,
    )

    # ========================================================
    # PRINT RESULTS
    # ========================================================

    print("\n" + "=" * 75)
    print("VALIDATION EVALUATION SUMMARY")
    print("=" * 75)

    print(f"Total validation issues: {total_queries}")
    print(f"Missing ground truth: {missing_ground_truth}")
    print(f"No exact file matches: {no_exact_matches}")
    print(f"No subsystem matches: {no_subsystem_matches}")
    print(f"Empty queries: {empty_queries}")

    metric_groups = [
        (
            "EXACT FILE RELEVANCE",
            exact_dense_metrics,
            exact_reranked_metrics,
        ),
        (
            "SUBSYSTEM RELEVANCE",
            subsystem_dense_metrics,
            subsystem_reranked_metrics,
        ),
    ]

    for name, dense_metrics, reranked_metrics in metric_groups:

        print(f"\n{name}")
        print("-" * 75)

        for metric in dense_metrics:

            dense_value = dense_metrics[metric]
            reranked_value = reranked_metrics[metric]

            if isinstance(dense_value, float):

                print(
                    f"{metric:28s} "
                    f"Dense: {dense_value:.4f} | "
                    f"Reranked: {reranked_value:.4f}"
                )

            else:

                print(
                    f"{metric:28s} "
                    f"Dense: {dense_value} | "
                    f"Reranked: {reranked_value}"
                )

    # ========================================================
    # SAVE REPORT
    # ========================================================

    report = {
        "phase": "2F.5",
        "evaluation_type": "validation_cross_encoder_reranking",
        "repository": TARGET_REPOSITORY,
        "validation_issue_count": total_queries,
        "training_corpus_count": len(corpus_records),
        "missing_ground_truth": missing_ground_truth,
        "no_exact_file_matches": no_exact_matches,
        "no_subsystem_matches": no_subsystem_matches,
        "empty_queries": empty_queries,
        "embedding_model": EMBEDDING_MODEL,
        "cross_encoder_model": CROSS_ENCODER_MODEL,
        "candidate_k": CANDIDATE_K,
        "top_k": TOP_K,
        "cross_encoder_batch_size": CROSS_ENCODER_BATCH_SIZE,
        "exact_file_metrics": {
            "dense_baseline": exact_dense_metrics,
            "cross_encoder_reranked": exact_reranked_metrics,
        },
        "subsystem_metrics": {
            "dense_baseline": subsystem_dense_metrics,
            "cross_encoder_reranked": subsystem_reranked_metrics,
        },
        "limitations": [
            "Ground truth is used only for scoring.",
            "Only microsoft/vscode PR file paths are compared.",
            "Validation issues are never added to the retrieval index.",
            "Reranking only reorders the top-20 dense candidates.",
            "File overlap is a proxy for relevance, not semantic equivalence.",
            "Recall is measured against relevant documents in the 740-document training corpus.",
            "Cross-encoder scores are ranking scores, not calibrated probabilities.",
        ],
    }

    REPORT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with REPORT_PATH.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
        )

    print("\nReport saved:")
    print(REPORT_PATH)

    print("\nPHASE 2F.5 COMPLETED.")


if __name__ == "__main__":
    evaluate()
