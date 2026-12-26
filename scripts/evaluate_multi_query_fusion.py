
import json
import sys
from pathlib import Path
from urllib.parse import urlparse
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.retrieval.semantic_retriever import SemanticRetriever


# ---------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------

VALIDATION_PATH = ROOT / "data/validation/validation_bugs.jsonl"
GROUND_TRUTH_PATH = ROOT / "data/validation/validation_ground_truth.jsonl"
CORPUS_PATH = ROOT / "data/processed/validation_retrieval_corpus.jsonl"

INDEX_PATH = (
    ROOT / "data/processed/embeddings/validation_training_faiss.index"
)
METADATA_PATH = (
    ROOT / "data/processed/embeddings/"
    "validation_training_embedding_metadata.jsonl"
)

REPORT_PATH = (
    ROOT / "data/reports/phase2f8_multi_query_fusion_report.json"
)

MODEL_NAME = "BAAI/bge-small-en-v1.5"

TOP_K = 5
CANDIDATE_K = 20
RRF_K = 60

TARGET_REPOSITORY = "microsoft/vscode"


# ---------------------------------------------------------------------
# FILE LOADING
# ---------------------------------------------------------------------

def load_jsonl(path):
    records = []

    with open(path, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON in {path}, line {line_number}: {exc}"
                ) from exc

    return records


def normalize_repository(value):
    if not value:
        return None

    value = str(value).strip().lower().strip("/")

    if value.endswith(".git"):
        value = value[:-4]

    return value


def repository_from_url(url):
    if not url:
        return None

    parsed = urlparse(str(url))
    parts = [part for part in parsed.path.split("/") if part]

    if len(parts) >= 2:
        return normalize_repository("/".join(parts[:2]))

    return None


# ---------------------------------------------------------------------
# CHANGED-FILE EXTRACTION
# ---------------------------------------------------------------------

def extract_file_paths(value):
    """
    Extract changed file paths from common GitHub PR data structures.
    Supports strings, lists, and nested dictionaries.
    """
    paths = set()

    if isinstance(value, str):
        candidate = value.strip()

        if candidate and (
            candidate.startswith("src/")
            or candidate.startswith("extensions/")
            or candidate.startswith("build/")
            or candidate.startswith("scripts/")
            or candidate.startswith("test/")
            or candidate.startswith("tests/")
        ):
            paths.add(candidate)

        return paths

    if isinstance(value, list):
        for item in value:
            paths.update(extract_file_paths(item))

        return paths

    if isinstance(value, dict):
        for key in ("filename", "file_path", "path"):
            candidate = value.get(key)

            if isinstance(candidate, str) and candidate.strip():
                paths.add(candidate.strip())

        for key in ("changed_files", "files", "file_changes"):
            if key in value:
                paths.update(extract_file_paths(value[key]))

    return paths


def get_vscode_changed_files(record):
    """
    Return changed files belonging only to microsoft/vscode.
    External repository PR files are deliberately excluded.
    """
    files = set()

    prs = record.get("verified_prs", [])

    if not isinstance(prs, list):
        return files

    for pr in prs:
        if not isinstance(pr, dict):
            continue

        repository = (
            pr.get("repository")
            or pr.get("repo")
            or pr.get("repository_full_name")
            or repository_from_url(
                pr.get("html_url") or pr.get("url")
            )
            or record.get("repository")
        )

        if normalize_repository(repository) != TARGET_REPOSITORY:
            continue

        for key in ("changed_files", "files", "file_changes"):
            if key in pr:
                files.update(extract_file_paths(pr[key]))

    return files


# ---------------------------------------------------------------------
# SUBSYSTEM RELEVANCE
# ---------------------------------------------------------------------

def get_subsystem(file_path):
    parts = file_path.replace("\\", "/").strip("/").split("/")

    if len(parts) < 2:
        return None

    if (
        len(parts) >= 5
        and parts[0:4] == ["src", "vs", "workbench", "contrib"]
    ):
        return "/".join(parts[:5])

    if len(parts) >= 4 and parts[0:2] == ["src", "vs"]:
        return "/".join(parts[:4])

    return "/".join(parts[:2])


def get_subsystems(files):
    return {
        subsystem
        for file_path in files
        if (subsystem := get_subsystem(file_path))
    }


# ---------------------------------------------------------------------
# BUILD GROUND-TRUTH RELEVANCE
# ---------------------------------------------------------------------

def build_relevance_maps(validation, ground_truth, corpus):
    ground_truth_by_issue = {
        str(record["issue_number"]): record
        for record in ground_truth
    }

    corpus_files = {}
    corpus_subsystems = {}

    for document in corpus:
        document_id = document["document_id"]

        files = get_vscode_changed_files(document)

        corpus_files[document_id] = files
        corpus_subsystems[document_id] = get_subsystems(files)

    exact_relevant_by_issue = {}
    subsystem_relevant_by_issue = {}

    no_exact_matches = 0
    no_subsystem_matches = 0

    for issue in validation:
        issue_number = str(issue["issue_number"])
        gt = ground_truth_by_issue.get(issue_number)

        if gt is None:
            raise ValueError(
                f"Missing ground truth for issue {issue_number}"
            )

        query_files = get_vscode_changed_files(gt)
        query_subsystems = get_subsystems(query_files)

        exact_relevant = set()
        subsystem_relevant = set()

        for document_id, historical_files in corpus_files.items():

            # Exact-file relevance
            if query_files.intersection(historical_files):
                exact_relevant.add(document_id)

            # Subsystem-level relevance
            if query_subsystems.intersection(
                corpus_subsystems[document_id]
            ):
                subsystem_relevant.add(document_id)

        exact_relevant_by_issue[issue_number] = exact_relevant
        subsystem_relevant_by_issue[issue_number] = subsystem_relevant

        if not exact_relevant:
            no_exact_matches += 1

        if not subsystem_relevant:
            no_subsystem_matches += 1

    return {
        "exact": exact_relevant_by_issue,
        "subsystem": subsystem_relevant_by_issue,
        "no_exact_matches": no_exact_matches,
        "no_subsystem_matches": no_subsystem_matches,
    }


# ---------------------------------------------------------------------
# RETRIEVAL RESULT NORMALIZATION
# ---------------------------------------------------------------------

def get_document_id(result):
    document_id = (
        result.get("doc_id")
        or result.get("document_id")
    )

    if not document_id:
        raise ValueError(
            f"Retrieval result has no document ID: {result}"
        )

    return str(document_id)


def retrieve_ids(retriever, query, top_k):
    if not query or not query.strip():
        return []

    results = retriever.search(query, top_k=top_k)

    return [get_document_id(result) for result in results]


# ---------------------------------------------------------------------
# RECIPROCAL RANK FUSION
# ---------------------------------------------------------------------

def reciprocal_rank_fusion(
    title_results,
    body_results,
    rrf_k=RRF_K,
):
    """
    Fuse two independently retrieved rankings.

    RRF score:
        1 / (k + title_rank)
        +
        1 / (k + body_rank)

    Ranks are one-based.
    """
    scores = defaultdict(float)
    best_ranks = {}

    for ranking in (title_results, body_results):
        for rank, document_id in enumerate(ranking, start=1):

            scores[document_id] += 1.0 / (rrf_k + rank)

            best_ranks[document_id] = min(
                best_ranks.get(document_id, rank),
                rank,
            )

    fused = sorted(
        scores,
        key=lambda document_id: (
            -scores[document_id],
            best_ranks[document_id],
            document_id,
        ),
    )

    return fused


# ---------------------------------------------------------------------
# METRICS — MACRO AVERAGE PER QUERY
# ---------------------------------------------------------------------

def calculate_metrics(
    query_results,
    relevant_by_issue,
    total_issues,
):
    eligible = [
        result
        for result in query_results
        if relevant_by_issue.get(result["issue_number"])
    ]

    hit_count = 0
    reciprocal_rank_sum = 0.0
    precision_sum = 0.0
    recall_sum = 0.0

    for result in eligible:
        relevant_ids = relevant_by_issue[
            result["issue_number"]
        ]

        retrieved_ids = result["retrieved_ids"][:TOP_K]

        relevant_ranks = [
            rank
            for rank, document_id in enumerate(
                retrieved_ids,
                start=1,
            )
            if document_id in relevant_ids
        ]

        relevant_retrieved = (
            len(set(retrieved_ids) & relevant_ids)
        )

        if relevant_ranks:
            hit_count += 1
            reciprocal_rank_sum += (
                1.0 / min(relevant_ranks)
            )

        precision_sum += relevant_retrieved / TOP_K
        recall_sum += (
            relevant_retrieved / len(relevant_ids)
        )

    eligible_count = len(eligible)

    return {
        "eligible_queries": eligible_count,

        "hit_at_5": (
            hit_count / eligible_count
            if eligible_count else 0.0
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
            eligible_count / total_issues
            if total_issues else 0.0
        ),

        "hit_at_5_all_queries": (
            hit_count / total_issues
            if total_issues else 0.0
        ),
    }


# ---------------------------------------------------------------------
# MAIN EXPERIMENT
# ---------------------------------------------------------------------

def main():
    print("=" * 75)
    print("PHASE 2F.8 - MULTI-QUERY RETRIEVAL FUSION")
    print("=" * 75)

    validation = load_jsonl(VALIDATION_PATH)
    ground_truth = load_jsonl(GROUND_TRUTH_PATH)
    corpus = load_jsonl(CORPUS_PATH)

    print(f"\nValidation issues: {len(validation)}")
    print(f"Ground-truth records: {len(ground_truth)}")
    print(f"Training corpus documents: {len(corpus)}")

    if len(validation) != len(ground_truth):
        raise ValueError(
            "Validation and ground-truth counts do not match."
        )

    print("\nBuilding evaluation relevance maps...")

    relevance = build_relevance_maps(
        validation,
        ground_truth,
        corpus,
    )

    print(
        f"Exact-file queries without matches: "
        f"{relevance['no_exact_matches']}"
    )

    print(
        f"Subsystem queries without matches: "
        f"{relevance['no_subsystem_matches']}"
    )

    print("\nInitializing validation semantic retriever...")

    retriever = SemanticRetriever(
        index_path=INDEX_PATH,
        metadata_path=METADATA_PATH,
        model_name=MODEL_NAME,
    )

    experiments = {
        "title_only": [],
        "title_plus_body": [],
        "title_body_rrf": [],
    }

    empty_queries = 0

    print("\nRunning retrieval experiments...")
    print("-" * 75)

    for position, issue in enumerate(validation, start=1):

        issue_number = str(issue["issue_number"])
        title = (issue.get("title") or "").strip()
        body = (issue.get("body") or "").strip()

        combined_query = (
            f"{title}\n\n{body}".strip()
        )

        if not title and not body:
            empty_queries += 1

        # Experiment 1: title-only dense retrieval
        title_top5 = retrieve_ids(
            retriever,
            title,
            TOP_K,
        )

        # Experiment 2: combined title + body dense retrieval
        combined_top5 = retrieve_ids(
            retriever,
            combined_query,
            TOP_K,
        )

        # Experiment 3: separate title and body retrieval
        title_candidates = retrieve_ids(
            retriever,
            title,
            CANDIDATE_K,
        )

        body_candidates = retrieve_ids(
            retriever,
            body,
            CANDIDATE_K,
        )

        fused_ranking = reciprocal_rank_fusion(
            title_candidates,
            body_candidates,
            RRF_K,
        )

        fused_top5 = fused_ranking[:TOP_K]

        experiments["title_only"].append({
            "issue_number": issue_number,
            "retrieved_ids": title_top5,
        })

        experiments["title_plus_body"].append({
            "issue_number": issue_number,
            "retrieved_ids": combined_top5,
        })

        experiments["title_body_rrf"].append({
            "issue_number": issue_number,
            "retrieved_ids": fused_top5,
        })

        if position % 10 == 0:
            print(
                f"Processed {position}/{len(validation)} "
                f"validation issues"
            )

    # -----------------------------------------------------------------
    # EVALUATION
    # -----------------------------------------------------------------

    report = {
        "phase": "2F.8",
        "experiment": "multi_query_retrieval_fusion",
        "dataset": {
            "validation_issues": len(validation),
            "ground_truth_records": len(ground_truth),
            "training_corpus_documents": len(corpus),
        },
        "configuration": {
            "model": MODEL_NAME,
            "candidate_k": CANDIDATE_K,
            "top_k": TOP_K,
            "rrf_constant": RRF_K,
            "relevance_repository": TARGET_REPOSITORY,
        },
        "methodology": {
            "recall_aggregation": "macro_average_per_query",
            "ground_truth_used_for_retrieval": False,
            "external_repository_files_excluded": True,
            "rrf_formula": (
                "sum(1 / (rrf_constant + rank)) "
                "across title and body rankings"
            ),
        },
        "relevance_coverage": {
            "issues_without_exact_matches": (
                relevance["no_exact_matches"]
            ),
            "issues_without_subsystem_matches": (
                relevance["no_subsystem_matches"]
            ),
        },
        "empty_queries": empty_queries,
        "results": {},
    }

    for experiment_name, query_results in experiments.items():

        report["results"][experiment_name] = {
            "exact_file": calculate_metrics(
                query_results,
                relevance["exact"],
                len(validation),
            ),
            "subsystem": calculate_metrics(
                query_results,
                relevance["subsystem"],
                len(validation),
            ),
        }

    # -----------------------------------------------------------------
    # PRINT SUMMARY
    # -----------------------------------------------------------------

    print("\n" + "=" * 75)
    print("MULTI-QUERY FUSION EVALUATION SUMMARY")
    print("=" * 75)

    for experiment_name, results in report["results"].items():

        print(f"\n{experiment_name.upper()}")
        print("-" * 60)

        for relevance_type, metrics in results.items():

            print(f"\n{relevance_type.upper()}")

            for metric, value in metrics.items():

                if isinstance(value, float):
                    print(f"{metric:<28} {value:.4f}")
                else:
                    print(f"{metric:<28} {value}")

    print(f"\nEmpty queries: {empty_queries}")

    # -----------------------------------------------------------------
    # SAVE REPORT
    # -----------------------------------------------------------------

    REPORT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with open(
        REPORT_PATH,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            report,
            file,
            indent=4,
            ensure_ascii=False,
        )

    print("\nReport saved:")
    print(REPORT_PATH)

    print("\nPHASE 2F.8 COMPLETED.")


if __name__ == "__main__":
    main()
