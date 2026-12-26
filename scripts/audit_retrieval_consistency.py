
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.evaluate_multi_query_fusion import (
    VALIDATION_PATH,
    GROUND_TRUTH_PATH,
    CORPUS_PATH,
    INDEX_PATH,
    METADATA_PATH,
    MODEL_NAME,
    TOP_K,
    load_jsonl,
    build_relevance_maps,
    retrieve_ids,
    calculate_metrics,
    SemanticRetriever,
)

PHASE2F7_REPORT = (
    ROOT / "data/reports/phase2f7_query_formulation_report.json"
)

PHASE2F8_REPORT = (
    ROOT / "data/reports/phase2f8_multi_query_fusion_report.json"
)

OUTPUT_REPORT = (
    ROOT / "data/reports/phase2f9_consistency_audit_report.json"
)

TOLERANCE = 0.0001


# ---------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------

def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def compare_rankings(first, second):
    """
    Compare per-issue ordered retrieval rankings.
    """
    if len(first) != len(second):
        return {
            "identical": False,
            "different_issues": [],
            "count": abs(len(first) - len(second)),
        }

    differences = []

    for result_a, result_b in zip(first, second):
        if (
            result_a["issue_number"] != result_b["issue_number"]
            or result_a["retrieved_ids"] != result_b["retrieved_ids"]
        ):
            differences.append({
                "issue_number": result_a["issue_number"],
                "first_ranking": result_a["retrieved_ids"],
                "second_ranking": result_b["retrieved_ids"],
            })

    return {
        "identical": len(differences) == 0,
        "different_issues": differences,
        "count": len(differences),
    }


def compare_metrics(current, historical):
    """
    Compare numeric metrics with a small floating-point tolerance.
    """
    comparisons = {}

    for metric, current_value in current.items():
        historical_value = historical.get(metric)

        if not isinstance(current_value, (int, float)):
            continue

        if not isinstance(historical_value, (int, float)):
            comparisons[metric] = {
                "status": "MISSING_HISTORICAL_VALUE",
                "current": current_value,
                "historical": historical_value,
            }
            continue

        difference = abs(current_value - historical_value)

        comparisons[metric] = {
            "current": current_value,
            "historical": historical_value,
            "absolute_difference": difference,
            "status": (
                "PASS" if difference <= TOLERANCE else "MISMATCH"
            ),
        }

    return comparisons


def metric_comparison_passed(comparisons):
    return all(
        item["status"] == "PASS"
        for item in comparisons.values()
    )


# ---------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------

def main():
    print("=" * 75)
    print("PHASE 2F.9 - RETRIEVAL CONSISTENCY AUDIT")
    print("=" * 75)

    validation = load_jsonl(VALIDATION_PATH)
    ground_truth = load_jsonl(GROUND_TRUTH_PATH)
    corpus = load_jsonl(CORPUS_PATH)

    previous_2f7 = load_json(PHASE2F7_REPORT)
    previous_2f8 = load_json(PHASE2F8_REPORT)

    print(f"\nValidation issues: {len(validation)}")
    print(f"Ground-truth records: {len(ground_truth)}")
    print(f"Training corpus documents: {len(corpus)}")

    print("\nBuilding relevance maps...")

    relevance = build_relevance_maps(
        validation,
        ground_truth,
        corpus,
    )

    print("\nInitializing semantic retriever...")

    retriever = SemanticRetriever(
        index_path=INDEX_PATH,
        metadata_path=METADATA_PATH,
        model_name=MODEL_NAME,
    )

    first_run = {
        "title_only": [],
        "title_plus_body": [],
    }

    second_run = {
        "title_only": [],
        "title_plus_body": [],
    }

    print("\nRunning first retrieval pass...")
    print("-" * 75)

    for position, issue in enumerate(validation, start=1):
        issue_number = str(issue["issue_number"])

        title = (issue.get("title") or "").strip()
        body = (issue.get("body") or "").strip()

        combined = f"{title}\n\n{body}".strip()

        first_run["title_only"].append({
            "issue_number": issue_number,
            "retrieved_ids": retrieve_ids(
                retriever, title, TOP_K
            ),
        })

        first_run["title_plus_body"].append({
            "issue_number": issue_number,
            "retrieved_ids": retrieve_ids(
                retriever, combined, TOP_K
            ),
        })

        if position % 25 == 0:
            print(f"First pass: {position}/{len(validation)}")

    print("\nRunning second retrieval pass...")
    print("-" * 75)

    for position, issue in enumerate(validation, start=1):
        issue_number = str(issue["issue_number"])

        title = (issue.get("title") or "").strip()
        body = (issue.get("body") or "").strip()

        combined = f"{title}\n\n{body}".strip()

        second_run["title_only"].append({
            "issue_number": issue_number,
            "retrieved_ids": retrieve_ids(
                retriever, title, TOP_K
            ),
        })

        second_run["title_plus_body"].append({
            "issue_number": issue_number,
            "retrieved_ids": retrieve_ids(
                retriever, combined, TOP_K
            ),
        })

        if position % 25 == 0:
            print(f"Second pass: {position}/{len(validation)}")

    # -----------------------------------------------------------------
    # RANKING CONSISTENCY
    # -----------------------------------------------------------------

    ranking_audits = {}

    for strategy in first_run:
        ranking_audits[strategy] = compare_rankings(
            first_run[strategy],
            second_run[strategy],
        )

    # -----------------------------------------------------------------
    # RECALCULATE METRICS
    # -----------------------------------------------------------------

    current_metrics = {}

    for strategy, results in first_run.items():
        current_metrics[strategy] = {
            "exact_file": calculate_metrics(
                results,
                relevance["exact"],
                len(validation),
            ),
            "subsystem": calculate_metrics(
                results,
                relevance["subsystem"],
                len(validation),
            ),
        }

    # -----------------------------------------------------------------
    # HISTORICAL METRIC COMPARISON
    # -----------------------------------------------------------------

    historical_comparisons = {}

    for strategy in ("title_only", "title_plus_body"):

        historical_2f7 = previous_2f7["results"][strategy]

        historical_2f8 = previous_2f8["results"][strategy]

        historical_comparisons[strategy] = {
            "phase2f7": {},
            "phase2f8": {},
        }

        for relevance_type in ("exact_file", "subsystem"):

            current = current_metrics[strategy][relevance_type]

            old_2f7 = historical_2f7[relevance_type]
            old_2f8 = historical_2f8[relevance_type]

            historical_comparisons[strategy]["phase2f7"][
                relevance_type
            ] = compare_metrics(current, old_2f7)

            historical_comparisons[strategy]["phase2f8"][
                relevance_type
            ] = compare_metrics(current, old_2f8)

    # -----------------------------------------------------------------
    # OVERALL STATUS
    # -----------------------------------------------------------------

    ranking_passed = all(
        audit["identical"]
        for audit in ranking_audits.values()
    )

    metric_passed = True

    for strategy_data in historical_comparisons.values():
        for phase_data in strategy_data.values():
            for comparisons in phase_data.values():
                if not metric_comparison_passed(comparisons):
                    metric_passed = False

    report = {
        "phase": "2F.9",
        "experiment": "retrieval_consistency_and_robustness_audit",
        "dataset": {
            "validation_issues": len(validation),
            "ground_truth_records": len(ground_truth),
            "training_corpus_documents": len(corpus),
        },
        "configuration": {
            "model": MODEL_NAME,
            "top_k": TOP_K,
            "tolerance": TOLERANCE,
        },
        "ranking_consistency": ranking_audits,
        "recalculated_metrics": current_metrics,
        "historical_metric_comparisons": historical_comparisons,
        "checks": {
            "title_only_ranking_deterministic": (
                ranking_audits["title_only"]["identical"]
            ),
            "title_plus_body_ranking_deterministic": (
                ranking_audits["title_plus_body"]["identical"]
            ),
            "historical_metrics_match": metric_passed,
        },
        "overall_status": (
            "PASS" if ranking_passed and metric_passed
            else "REVIEW"
        ),
        "limitations": [
            "Historical Phase 2F.7 and 2F.8 per-issue rankings "
            "were not saved, so historical ranking identity "
            "cannot be verified.",
            "This audit checks repeated-run determinism and "
            "aggregate metric reproducibility.",
        ],
    }

    # -----------------------------------------------------------------
    # PRINT SUMMARY
    # -----------------------------------------------------------------

    print("\n" + "=" * 75)
    print("CONSISTENCY AUDIT SUMMARY")
    print("=" * 75)

    for strategy, audit in ranking_audits.items():
        print(f"\n{strategy.upper()}")
        print(f"Identical rankings: {audit['identical']}")
        print(f"Differing issues:   {audit['count']}")

    print("\nHistorical metric consistency:")
    print(f"Metrics match: {metric_passed}")

    for strategy, strategy_data in historical_comparisons.items():
        print(f"\n{strategy.upper()}")

        for phase, phase_data in strategy_data.items():
            for relevance_type, comparisons in phase_data.items():

                mismatches = [
                    metric
                    for metric, item in comparisons.items()
                    if item["status"] != "PASS"
                ]

                print(
                    f"{phase} / {relevance_type}: "
                    f"{'PASS' if not mismatches else 'MISMATCH'}"
                )

                if mismatches:
                    print("  Mismatches:", ", ".join(mismatches))

    print("\nOverall status:", report["overall_status"])

    # -----------------------------------------------------------------
    # SAVE REPORT
    # -----------------------------------------------------------------

    OUTPUT_REPORT.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with open(
        OUTPUT_REPORT,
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
    print(OUTPUT_REPORT)

    print("\nPHASE 2F.9 COMPLETED.")


if __name__ == "__main__":
    main()
