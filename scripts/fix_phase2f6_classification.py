
import json
from pathlib import Path
from collections import Counter

PROJECT_ROOT = Path(__file__).resolve().parents[1]

REPORT_PATH = (
    PROJECT_ROOT
    / "data/reports/phase2f6_retrieval_error_analysis.json"
)


def corrected_category(result):
    candidate_count = result["candidate_relevant_count"]
    dense_count = result["dense_top5_relevant_count"]
    reranked_count = result["reranked_top5_relevant_count"]

    # No relevant document was retrieved among the top 20.
    if candidate_count == 0:
        return "candidate_generation_failure"

    # Reranking recovered a relevant result that dense top 5 missed.
    if dense_count == 0 and reranked_count > 0:
        return "reranking_improvement"

    # Relevant candidates existed, but dense top 5 missed them.
    if dense_count == 0:
        return "dense_ranking_failure"

    # Dense top 5 had a relevant result, but reranking lost all of them.
    if reranked_count == 0:
        return "reranking_regression"

    dense_ranks = result["dense_relevant_ranks"]
    reranked_ranks = result["reranked_relevant_ranks"]

    best_dense_rank = min(dense_ranks)
    best_reranked_rank = min(reranked_ranks)

    if best_reranked_rank < best_dense_rank:
        return "reranking_rank_improvement"

    if best_reranked_rank > best_dense_rank:
        return "reranking_rank_degradation"

    return "stable_relevant_rank"


def main():
    if not REPORT_PATH.exists():
        raise FileNotFoundError(REPORT_PATH)

    with REPORT_PATH.open("r", encoding="utf-8") as file:
        report = json.load(file)

    counters = {
        "exact_file": Counter(),
        "subsystem": Counter(),
    }

    for issue in report["issue_level_results"]:
        for metric_name, field_name in [
            ("exact_file", "exact_file_analysis"),
            ("subsystem", "subsystem_analysis"),
        ]:
            result = issue[field_name]

            if not result["eligible"]:
                continue

            category = corrected_category(result)
            result["category"] = category
            counters[metric_name][category] += 1

    report["failure_category_counts"] = {
        name: dict(counter)
        for name, counter in counters.items()
    }

    report["classification_correction"] = {
        "applied": True,
        "reason": (
            "Corrected classification precedence so reranking "
            "improvements are detected before dense ranking failures."
        ),
        "retrieval_and_reranking_recomputed": False,
        "original_rankings_preserved": True,
    }

    with REPORT_PATH.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("=" * 70)
    print("PHASE 2F.6 - CLASSIFICATION CORRECTION")
    print("=" * 70)

    for name, counter in counters.items():
        print(f"\n{name.upper()}")
        print("-" * 55)

        for category, count in sorted(counter.items()):
            print(f"{category:<38} {count}")

    print("\nUpdated report:")
    print(REPORT_PATH)
    print("\nClassification correction completed.")


if __name__ == "__main__":
    main()
