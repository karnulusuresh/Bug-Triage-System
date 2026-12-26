
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]

HISTORICAL_FILE = ROOT / "data/processed/historical_bugs.jsonl"
EVALUATION_FILE = ROOT / "data/evaluation/heldout_bugs.jsonl"
GROUND_TRUTH_FILE = ROOT / "data/evaluation/heldout_ground_truth.jsonl"
MAPPING_FILE = ROOT / "config/component_mapping.json"
TAXONOMY_FILE = ROOT / "config/label_taxonomy.json"
REPORT_FILE = ROOT / "data/reports/phase1e_final_dataset_audit.json"

EXPECTED_REPOSITORY = "microsoft/vscode"
MIN_EVAL_EXAMPLES_PER_COMPONENT = 10

EVALUATION_ALLOWED_FIELDS = {
    "issue_number",
    "repository",
    "title",
    "body",
    "html_url",
    "created_at",
}

PR_URL_PATTERN = re.compile(
    r"https?://github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)",
    re.IGNORECASE,
)


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_jsonl(path):
    records = []
    malformed = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                malformed.append({
                    "line": line_number,
                    "error": str(exc),
                })

    return records, malformed


def parse_datetime(value):
    if not value:
        return None

    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


def get_pr_repository(pr):
    """
    Derive the actual PR repository from its GitHub URL.
    Do not assume every PR belongs to the issue repository.
    """
    url = pr.get("html_url", "")
    match = PR_URL_PATTERN.search(url)

    if not match:
        return None

    return f"{match.group(1)}/{match.group(2)}"


def get_pr_number_from_url(pr):
    match = PR_URL_PATTERN.search(pr.get("html_url", ""))

    if not match:
        return None

    return int(match.group(3))


def normalize_labels(labels):
    result = []

    if not isinstance(labels, list):
        return result

    for label in labels:
        if isinstance(label, dict):
            name = label.get("name")
        else:
            name = label

        if isinstance(name, str):
            result.append(name)

    return result


def write_report(report):
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)


def main():
    print("=" * 70)
    print("PHASE 1E - FINAL DATASET QUALITY AND LEAKAGE AUDIT")
    print("=" * 70)

    required_files = [
        HISTORICAL_FILE,
        EVALUATION_FILE,
        GROUND_TRUTH_FILE,
        MAPPING_FILE,
        TAXONOMY_FILE,
    ]

    missing_files = [
        str(path)
        for path in required_files
        if not path.exists()
    ]

    if missing_files:
        print("\nMissing required files:")
        for path in missing_files:
            print(" -", path)
        raise SystemExit(1)

    historical, historical_errors = load_jsonl(HISTORICAL_FILE)
    evaluation, evaluation_errors = load_jsonl(EVALUATION_FILE)
    ground_truth, ground_truth_errors = load_jsonl(GROUND_TRUTH_FILE)

    mapping = load_json(MAPPING_FILE)
    taxonomy = load_json(TAXONOMY_FILE)

    report = {
        "phase": "1E",
        "audit_name": "Final Dataset Quality and Leakage Audit",
        "repository": EXPECTED_REPOSITORY,
        "configuration": {
            "minimum_eval_examples_per_component":
                MIN_EVAL_EXAMPLES_PER_COMPONENT,
        },
        "dataset_counts": {
            "historical": len(historical),
            "evaluation": len(evaluation),
            "ground_truth": len(ground_truth),
        },
        "checks": {},
        "warnings": [],
        "errors": [],
    }

    def check(name, passed, details=None, severity="FAIL"):
        report["checks"][name] = {
            "status": "PASS" if passed else severity,
            "details": details or {},
        }

        if not passed:
            message = f"{name}: {details}"

            if severity == "FAIL":
                report["errors"].append(message)
            else:
                report["warnings"].append(message)

    # ---------------------------------------------------------
    # 1. JSONL integrity
    # ---------------------------------------------------------

    malformed_total = (
        len(historical_errors)
        + len(evaluation_errors)
        + len(ground_truth_errors)
    )

    check(
        "jsonl_integrity",
        malformed_total == 0,
        {
            "historical_malformed": len(historical_errors),
            "evaluation_malformed": len(evaluation_errors),
            "ground_truth_malformed": len(ground_truth_errors),
        },
    )

    check(
        "all_datasets_nonempty",
        bool(historical) and bool(evaluation) and bool(ground_truth),
        {
            "historical": len(historical),
            "evaluation": len(evaluation),
            "ground_truth": len(ground_truth),
        },
    )

    # ---------------------------------------------------------
    # 2. Issue identity and partition integrity
    # ---------------------------------------------------------

    historical_ids = [
        record.get("issue_number")
        for record in historical
    ]

    evaluation_ids = [
        record.get("issue_number")
        for record in evaluation
    ]

    ground_truth_ids = [
        record.get("issue_number")
        for record in ground_truth
    ]

    historical_set = set(historical_ids)
    evaluation_set = set(evaluation_ids)
    ground_truth_set = set(ground_truth_ids)

    duplicate_historical = (
        len(historical_ids) != len(historical_set)
    )

    duplicate_evaluation = (
        len(evaluation_ids) != len(evaluation_set)
    )

    duplicate_ground_truth = (
        len(ground_truth_ids) != len(ground_truth_set)
    )

    check(
        "unique_issue_ids",
        not (
            duplicate_historical
            or duplicate_evaluation
            or duplicate_ground_truth
        ),
        {
            "historical_duplicates": (
                len(historical_ids) - len(historical_set)
            ),
            "evaluation_duplicates": (
                len(evaluation_ids) - len(evaluation_set)
            ),
            "ground_truth_duplicates": (
                len(ground_truth_ids) - len(ground_truth_set)
            ),
        },
    )

    check(
        "no_historical_evaluation_overlap",
        historical_set.isdisjoint(evaluation_set),
        {
            "overlap_count": len(historical_set & evaluation_set),
        },
    )

    check(
        "evaluation_ground_truth_alignment",
        evaluation_set == ground_truth_set,
        {
            "missing_ground_truth_ids": sorted(
                evaluation_set - ground_truth_set
            )[:20],
            "extra_ground_truth_ids": sorted(
                ground_truth_set - evaluation_set
            )[:20],
        },
    )

    # ---------------------------------------------------------
    # 3. Evaluation input isolation
    # ---------------------------------------------------------

    invalid_fields = {}

    for record in evaluation:
        issue_id = record.get("issue_number")
        unexpected = sorted(
            set(record.keys()) - EVALUATION_ALLOWED_FIELDS
        )

        if unexpected:
            invalid_fields[str(issue_id)] = unexpected

    check(
        "evaluation_field_allowlist",
        not invalid_fields,
        {
            "unexpected_fields": invalid_fields,
            "allowed_fields": sorted(EVALUATION_ALLOWED_FIELDS),
        },
    )

    leaked_pr_urls = []

    for record in evaluation:
        body = record.get("body") or ""
        matches = PR_URL_PATTERN.findall(body)

        if matches:
            leaked_pr_urls.append(record.get("issue_number"))

    check(
        "no_pr_urls_in_evaluation_bodies",
        not leaked_pr_urls,
        {
            "affected_issue_count": len(leaked_pr_urls),
            "sample_issue_ids": leaked_pr_urls[:20],
        },
    )

    evaluation_repository_errors = [
        record.get("issue_number")
        for record in evaluation
        if record.get("repository") != EXPECTED_REPOSITORY
    ]

    check(
        "evaluation_repository_consistency",
        not evaluation_repository_errors,
        {
            "unexpected_repository_issue_ids":
                evaluation_repository_errors[:20],
        },
    )

    # ---------------------------------------------------------
    # 4. Chronological split
    # ---------------------------------------------------------

    historical_dates = [
        parse_datetime(record.get("created_at"))
        for record in historical
    ]

    evaluation_dates = [
        parse_datetime(record.get("created_at"))
        for record in evaluation
    ]

    invalid_dates = (
        sum(value is None for value in historical_dates)
        + sum(value is None for value in evaluation_dates)
    )

    valid_historical_dates = [
        value for value in historical_dates if value is not None
    ]

    valid_evaluation_dates = [
        value for value in evaluation_dates if value is not None
    ]

    chronology_valid = (
        not invalid_dates
        and bool(valid_historical_dates)
        and bool(valid_evaluation_dates)
        and max(valid_historical_dates) <= min(valid_evaluation_dates)
    )

    check(
        "chronological_order",
        chronology_valid,
        {
            "invalid_date_count": invalid_dates,
            "last_historical_date": (
                max(valid_historical_dates).isoformat()
                if valid_historical_dates else None
            ),
            "first_evaluation_date": (
                min(valid_evaluation_dates).isoformat()
                if valid_evaluation_dates else None
            ),
        },
    )

    # ---------------------------------------------------------
    # 5. Taxonomy coverage
    # ---------------------------------------------------------

    categories = taxonomy.get("categories", {})

    taxonomy_labels = {}

    for category, labels in categories.items():
        for label in labels:
            taxonomy_labels.setdefault(label, []).append(category)

    duplicate_taxonomy_labels = {
        label: category_list
        for label, category_list in taxonomy_labels.items()
        if len(category_list) > 1
    }

    observed_labels = Counter()

    for record in historical:
        observed_labels.update(
            normalize_labels(record.get("labels", []))
        )

    unmapped_labels = {
        label: count
        for label, count in observed_labels.items()
        if label not in taxonomy_labels
    }

    check(
        "taxonomy_has_no_duplicate_labels",
        not duplicate_taxonomy_labels,
        {
            "duplicate_labels": duplicate_taxonomy_labels,
        },
    )

    check(
        "historical_label_taxonomy_coverage",
        not unmapped_labels,
        {
            "unmapped_label_count": len(unmapped_labels),
            "unmapped_labels": unmapped_labels,
            "observed_unique_labels": len(observed_labels),
            "taxonomy_unique_labels": len(taxonomy_labels),
        },
        severity="REVIEW",
    )

    report["label_distribution"] = {
        "observed_unique_labels": len(observed_labels),
        "top_25_labels": dict(observed_labels.most_common(25)),
        "unmapped_labels": unmapped_labels,
        "taxonomy_category_sizes": {
            category: len(labels)
            for category, labels in categories.items()
        },
    }

    # ---------------------------------------------------------
    # 6. Component mapping quality
    # ---------------------------------------------------------

    components = mapping.get("components", {})
    mapping_issues = []
    mapped_component_labels = set()

    for component_name, component_data in components.items():
        labels = component_data.get("labels", [])
        paths = component_data.get("paths", [])

        mapped_component_labels.update(labels)

        for path_info in paths:
            prefix = path_info.get("prefix", "")
            support = path_info.get("supporting_issues", 0)
            confidence = path_info.get("confidence", "unknown")

            if not prefix.startswith("src/"):
                mapping_issues.append({
                    "component": component_name,
                    "problem": "invalid_repository_path_prefix",
                    "prefix": prefix,
                })

            if support < 0:
                mapping_issues.append({
                    "component": component_name,
                    "problem": "negative_support_count",
                    "support": support,
                })

            if support < 10 or confidence == "low":
                mapping_issues.append({
                    "component": component_name,
                    "problem": "insufficient_mapping_evidence",
                    "prefix": prefix,
                    "supporting_issues": support,
                    "confidence": confidence,
                })

    taxonomy_component_labels = set(categories.get("component", []))

    invalid_component_labels = sorted(
        mapped_component_labels - taxonomy_component_labels
    )

    check(
        "component_mapping_labels_valid",
        not invalid_component_labels,
        {
            "invalid_component_labels": invalid_component_labels,
        },
    )

    check(
        "component_mapping_evidence_strength",
        not mapping_issues,
        {
            "mapping_issues": mapping_issues,
            "automatic_routing_minimum": 10,
        },
        severity="REVIEW",
    )

    report["component_mapping_audit"] = {
        "mapped_component_count": len(components),
        "mapped_component_labels": sorted(mapped_component_labels),
        "fallback_paths": mapping.get("fallback_paths", []),
        "minimum_support_for_automatic_routing":
            mapping.get("mapping_policy", {}).get(
                "minimum_support_for_automatic_routing"
            ),
        "low_support_mappings": mapping_issues,
        "mapping_is_provisional":
            mapping.get("mapping_policy", {}).get(
                "mapping_is_provisional"
            ),
        "paths_are_team_assignments": False,
    }

    # ---------------------------------------------------------
    # 7. Historical PR evidence and provenance
    # ---------------------------------------------------------

    pr_audit = {
        "total_prs": 0,
        "missing_pr_urls": 0,
        "invalid_pr_urls": 0,
        "url_number_mismatches": 0,
        "missing_merged_at": 0,
        "missing_changed_files": 0,
        "changed_file_count_mismatches": 0,
        "external_repository_prs": 0,
        "vscode_repository_prs": 0,
        "repository_distribution": Counter(),
        "path_prefix_distribution": Counter(),
        "invalid_changed_file_paths": 0,
        "missing_prs_per_issue": 0,
    }

    for record in historical:
        prs = record.get("verified_prs", [])

        if not isinstance(prs, list) or not prs:
            pr_audit["missing_prs_per_issue"] += 1
            continue

        for pr in prs:
            pr_audit["total_prs"] += 1

            url = pr.get("html_url", "")
            actual_repository = get_pr_repository(pr)

            if not url:
                pr_audit["missing_pr_urls"] += 1

            if not actual_repository:
                pr_audit["invalid_pr_urls"] += 1
                continue

            pr_audit["repository_distribution"][
                actual_repository
            ] += 1

            if actual_repository == EXPECTED_REPOSITORY:
                pr_audit["vscode_repository_prs"] += 1
            else:
                pr_audit["external_repository_prs"] += 1

            url_pr_number = get_pr_number_from_url(pr)

            if url_pr_number != pr.get("number"):
                pr_audit["url_number_mismatches"] += 1

            if not pr.get("merged_at"):
                pr_audit["missing_merged_at"] += 1

            changed_files = pr.get("changed_files")

            if not isinstance(changed_files, list) or not changed_files:
                pr_audit["missing_changed_files"] += 1
                continue

            if pr.get("changed_files_count") != len(changed_files):
                pr_audit["changed_file_count_mismatches"] += 1

            for changed_file in changed_files:
                filename = changed_file.get("filename", "")

                if not filename or filename.startswith("/"):
                    pr_audit["invalid_changed_file_paths"] += 1
                    continue

                parts = filename.split("/")

                if len(parts) >= 3:
                    prefix = "/".join(parts[:3])
                    pr_audit["path_prefix_distribution"][prefix] += 1

    pr_audit["repository_distribution"] = dict(
        pr_audit["repository_distribution"].most_common()
    )

    pr_audit["path_prefix_distribution"] = dict(
        pr_audit["path_prefix_distribution"].most_common(20)
    )

    pr_checks = {
        "historical_issues_have_verified_prs":
            pr_audit["missing_prs_per_issue"] == 0,

        "pr_urls_valid":
            pr_audit["missing_pr_urls"] == 0
            and pr_audit["invalid_pr_urls"] == 0,

        "pr_url_numbers_match":
            pr_audit["url_number_mismatches"] == 0,

        "pr_merge_evidence_present":
            pr_audit["missing_merged_at"] == 0,

        "changed_file_evidence_present":
            pr_audit["missing_changed_files"] == 0,

        "changed_file_counts_consistent":
            pr_audit["changed_file_count_mismatches"] == 0,

        "changed_file_paths_valid":
            pr_audit["invalid_changed_file_paths"] == 0,
    }

    for name, passed in pr_checks.items():
        check(
            name,
            passed,
            pr_audit,
        )

    report["pr_provenance_audit"] = pr_audit

    # ---------------------------------------------------------
    # 8. Issue and PR repository consistency
    # ---------------------------------------------------------

    wrong_issue_repositories = [
        record.get("issue_number")
        for record in historical
        if record.get("repository") != EXPECTED_REPOSITORY
    ]

    check(
        "historical_issue_repository_consistency",
        not wrong_issue_repositories,
        {
            "unexpected_issue_repositories":
                wrong_issue_repositories[:20],
        },
    )

    # External PRs are valid historical references, but their
    # paths must not be treated as microsoft/vscode source paths.
    report["pr_provenance_audit"]["external_pr_policy"] = (
        "External PR paths must retain their repository identity "
        "and must not be used as microsoft/vscode file paths."
    )

    # ---------------------------------------------------------
    # 9. Evaluation ground-truth label coverage
    # ---------------------------------------------------------

    evaluation_component_counts = Counter()
    evaluation_unmapped_labels = Counter()
    evaluation_empty_labels = 0

    for record in ground_truth:
        labels = normalize_labels(
            record.get("ground_truth_labels", [])
        )

        if not labels:
            evaluation_empty_labels += 1

        for label in labels:
            if label in taxonomy_component_labels:
                evaluation_component_counts[label] += 1
            elif label not in taxonomy_labels:
                evaluation_unmapped_labels[label] += 1

    insufficient_eval_support = {
        label: count
        for label, count in evaluation_component_counts.items()
        if count < MIN_EVAL_EXAMPLES_PER_COMPONENT
    }

    report["evaluation_label_audit"] = {
        "component_label_counts": dict(
            evaluation_component_counts.most_common()
        ),
        "insufficient_component_support":
            insufficient_eval_support,
        "unmapped_ground_truth_labels":
            dict(evaluation_unmapped_labels),
        "issues_without_ground_truth_labels":
            evaluation_empty_labels,
        "minimum_examples_for_component_benchmark":
            MIN_EVAL_EXAMPLES_PER_COMPONENT,
        "note": (
            "Low-support categories should be reported separately. "
            "Do not claim reliable per-component performance "
            "without sufficient evaluation examples."
        ),
    }

    check(
        "ground_truth_labels_present",
        evaluation_empty_labels == 0,
        {
            "issues_without_labels": evaluation_empty_labels,
        },
    )

    check(
        "evaluation_component_support",
        not insufficient_eval_support,
        {
            "insufficient_component_support":
                insufficient_eval_support,
        },
        severity="REVIEW",
    )

    # ---------------------------------------------------------
    # 10. Final status
    # ---------------------------------------------------------

    statuses = [
        item["status"]
        for item in report["checks"].values()
    ]

    passed = statuses.count("PASS")
    reviewed = statuses.count("REVIEW")
    failed = statuses.count("FAIL")

    if failed:
        final_status = "FAIL"
    elif reviewed:
        final_status = "REVIEW"
    else:
        final_status = "PASS"

    report["summary"] = {
        "total_checks": len(statuses),
        "passed": passed,
        "review_required": reviewed,
        "failed": failed,
        "final_status": final_status,
    }

    write_report(report)

    print("\n" + "=" * 70)
    print("PHASE 1E AUDIT RESULTS")
    print("=" * 70)

    for name, result in report["checks"].items():
        print(
            f"{result['status']:<7} | {name}"
        )

    print("\nDATASET SUMMARY")
    print("-" * 70)
    print("Historical issues:", len(historical))
    print("Evaluation issues:", len(evaluation))
    print("Ground-truth records:", len(ground_truth))
    print("Verified PRs:", pr_audit["total_prs"])
    print(
        "External repository PRs:",
        pr_audit["external_repository_prs"],
    )
    print(
        "VS Code repository PRs:",
        pr_audit["vscode_repository_prs"],
    )
    print(
        "Unmapped historical labels:",
        len(unmapped_labels),
    )
    print(
        "Evaluation component categories:",
        len(evaluation_component_counts),
    )

    print("\nFINAL SUMMARY")
    print("-" * 70)
    print("Passed:", passed)
    print("Review required:", reviewed)
    print("Failed:", failed)
    print("Status:", final_status)

    print("\nReport saved:")
    print(REPORT_FILE)

    if final_status == "FAIL":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
