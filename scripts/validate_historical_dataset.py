
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

CANDIDATE_FILE = (
    ROOT_DIR / "data/raw/historical_issue_candidates.jsonl"
)

ACCEPTED_FILE = (
    ROOT_DIR / "data/processed/historical_issues_with_verified_prs.jsonl"
)

REJECTED_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_rejections.jsonl"
)

ERROR_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_errors.jsonl"
)

COLLECTION_REPORT_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_report.json"
)

OUTPUT_REPORT_FILE = (
    ROOT_DIR / "data/reports/phase1c3_dataset_validation_report.json"
)


def load_jsonl(path):
    records = []
    malformed = []

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                malformed.append({
                    "line": line_number,
                    "error": str(error),
                })

    return records, malformed


def load_json(path):
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def get_pr_identity(pr):
    """
    Resolve repository identity from explicit fields or PR URL.
    Supports both legacy and updated accepted records.
    """

    url = pr.get("html_url") or pr.get("url")

    if not url:
        return None, "missing_pr_url"

    parsed = urlparse(url)
    parts = parsed.path.strip("/").split("/")

    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or len(parts) != 4
        or parts[2] != "pull"
    ):
        return None, "invalid_pr_url"

    url_owner = parts[0]
    url_repo = parts[1]

    try:
        url_number = int(parts[3])
        pr_number = int(pr["number"])
    except (KeyError, TypeError, ValueError):
        return None, "invalid_pr_number"

    if url_number != pr_number:
        return None, "pr_number_url_mismatch"

    owner = pr.get("owner") or pr.get("pr_owner") or url_owner
    repo = (
        pr.get("repository")
        or pr.get("pr_repository")
        or url_repo
    )

    if owner != url_owner or repo != url_repo:
        return None, "repository_url_mismatch"

    return (owner, repo, pr_number), None


def main():
    print("=" * 70)
    print("PHASE 1C.3 - HISTORICAL DATASET VALIDATION")
    print("=" * 70)

    candidates, candidate_malformed = load_jsonl(CANDIDATE_FILE)
    accepted, accepted_malformed = load_jsonl(ACCEPTED_FILE)
    rejected, rejected_malformed = load_jsonl(REJECTED_FILE)
    errors, error_malformed = load_jsonl(ERROR_FILE)

    collection_report = load_json(COLLECTION_REPORT_FILE)

    malformed_total = (
        len(candidate_malformed)
        + len(accepted_malformed)
        + len(rejected_malformed)
        + len(error_malformed)
    )

    candidate_ids = [
        int(record["issue_number"])
        for record in candidates
        if record.get("issue_number") is not None
    ]

    accepted_ids = [
        int(record["issue_number"])
        for record in accepted
        if record.get("issue_number") is not None
    ]

    rejected_ids = [
        int(record["issue_number"])
        for record in rejected
        if record.get("issue_number") is not None
    ]

    candidate_set = set(candidate_ids)
    accepted_set = set(accepted_ids)
    rejected_set = set(rejected_ids)

    checks = {}

    checks["candidate_count_is_4000"] = len(candidates) == 4000

    checks["candidate_ids_unique"] = (
        len(candidate_ids) == len(candidate_set)
    )

    checks["accepted_ids_unique"] = (
        len(accepted_ids) == len(accepted_set)
    )

    checks["rejected_ids_unique"] = (
        len(rejected_ids) == len(rejected_set)
    )

    checks["accepted_rejected_do_not_overlap"] = (
        accepted_set.isdisjoint(rejected_set)
    )

    checks["all_records_accounted_for"] = (
        candidate_set == accepted_set | rejected_set
    )

    checks["accepted_count_matches_expected"] = len(accepted) == 1088
    checks["rejected_count_matches_expected"] = len(rejected) == 2912

    checks["no_malformed_jsonl"] = malformed_total == 0

    # Validate accepted issue records and their PR data.
    invalid_accepted_records = []
    invalid_pr_records = []
    duplicate_pr_records = []

    total_verified_prs = 0
    total_changed_files = 0

    repository_counts = Counter()

    for record in accepted:
        issue_number = record.get("issue_number")
        verified_prs = record.get("verified_prs")

        if not isinstance(verified_prs, list) or not verified_prs:
            invalid_accepted_records.append({
                "issue_number": issue_number,
                "reason": "missing_verified_prs",
            })
            continue

        if record.get("verified_pr_count") != len(verified_prs):
            invalid_accepted_records.append({
                "issue_number": issue_number,
                "reason": "verified_pr_count_mismatch",
            })

        seen_prs = set()

        for pr in verified_prs:
            total_verified_prs += 1

            identity, identity_error = get_pr_identity(pr)

            if identity_error:
                invalid_pr_records.append({
                    "issue_number": issue_number,
                    "pr_number": pr.get("number"),
                    "reason": identity_error,
                })
            else:
                owner, repo, pr_number = identity
                repository_counts[f"{owner}/{repo}"] += 1

                if identity in seen_prs:
                    duplicate_pr_records.append({
                        "issue_number": issue_number,
                        "pr_identity": identity,
                    })

                seen_prs.add(identity)

            merged_at = pr.get("merged_at")

            if not merged_at:
                invalid_pr_records.append({
                    "issue_number": issue_number,
                    "pr_number": pr.get("number"),
                    "reason": "missing_merged_at",
                })

            changed_files = pr.get("changed_files")

            if not isinstance(changed_files, list) or not changed_files:
                invalid_pr_records.append({
                    "issue_number": issue_number,
                    "pr_number": pr.get("number"),
                    "reason": "missing_changed_files",
                })
                continue

            total_changed_files += len(changed_files)

            if pr.get("changed_files_count") != len(changed_files):
                invalid_pr_records.append({
                    "issue_number": issue_number,
                    "pr_number": pr.get("number"),
                    "reason": "changed_files_count_mismatch",
                })

            for changed_file in changed_files:
                if not changed_file.get("filename"):
                    invalid_pr_records.append({
                        "issue_number": issue_number,
                        "pr_number": pr.get("number"),
                        "reason": "missing_changed_file_path",
                    })

    checks["all_accepted_records_have_verified_prs"] = (
        len(invalid_accepted_records) == 0
    )

    checks["all_pr_records_have_valid_identity"] = (
        len(invalid_pr_records) == 0
    )

    checks["no_duplicate_prs_within_issue"] = (
        len(duplicate_pr_records) == 0
    )

    # Check report consistency.
    checks["report_candidate_count_matches"] = (
        collection_report.get("candidate_count") == len(candidates)
    )

    checks["report_accepted_count_matches"] = (
        collection_report.get("accepted_issue_count") == len(accepted)
    )

    checks["report_rejected_count_matches"] = (
        collection_report.get("rejected_issue_count") == len(rejected)
    )

    checks["report_verified_pr_count_matches"] = (
        collection_report.get("verified_pr_count") == total_verified_prs
    )

    checks["report_changed_file_count_matches"] = (
        collection_report.get("changed_file_count") == total_changed_files
    )

    checks["report_unprocessed_count_is_zero"] = (
        collection_report.get("unprocessed_issue_count") == 0
    )

    # Historical errors are retained for audit.
    error_issue_ids = {
        int(record["issue_number"])
        for record in errors
        if record.get("issue_number") is not None
    }

    classified_ids = accepted_set | rejected_set

    resolved_error_issue_ids = error_issue_ids & classified_ids
    unresolved_error_issue_ids = error_issue_ids - classified_ids

    checks["all_error_affected_issues_eventually_classified"] = (
        len(unresolved_error_issue_ids) == 0
    )

    passed = sum(checks.values())
    failed = len(checks) - passed

    report = {
        "phase": "1C.3",
        "validated_at_utc": datetime.now(timezone.utc).isoformat(),

        "dataset_counts": {
            "candidate_issues": len(candidates),
            "accepted_issues": len(accepted),
            "rejected_issues": len(rejected),
            "verified_prs": total_verified_prs,
            "changed_files": total_changed_files,
        },

        "integrity": {
            "unique_candidate_ids": len(candidate_set),
            "unique_accepted_ids": len(accepted_set),
            "unique_rejected_ids": len(rejected_set),
            "overlapping_issue_ids": len(
                accepted_set & rejected_set
            ),
            "unaccounted_candidate_ids": len(
                candidate_set - classified_ids
            ),
            "unexpected_classified_ids": len(
                classified_ids - candidate_set
            ),
            "malformed_jsonl_lines": malformed_total,
            "duplicate_pr_records": len(duplicate_pr_records),
        },

        "repository_distribution": dict(repository_counts),

        "historical_error_audit": {
            "error_events": len(errors),
            "unique_issues_with_errors": len(error_issue_ids),
            "eventually_classified_issues": len(
                resolved_error_issue_ids
            ),
            "unresolved_issues": sorted(unresolved_error_issue_ids),
        },

        "invalid_records": {
            "accepted_records": invalid_accepted_records,
            "pr_records": invalid_pr_records,
            "duplicate_pr_records": duplicate_pr_records,
        },

        "checks": checks,
        "passed_checks": passed,
        "failed_checks": failed,
        "validation_status": "PASS" if failed == 0 else "FAIL",
    }

    OUTPUT_REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\nDATASET SUMMARY")
    print("-" * 70)
    print(f"Candidates:       {len(candidates)}")
    print(f"Accepted:         {len(accepted)}")
    print(f"Rejected:         {len(rejected)}")
    print(f"Verified PRs:     {total_verified_prs}")
    print(f"Changed files:    {total_changed_files}")
    print(f"Historical errors:{len(errors)}")

    print("\nVALIDATION CHECKS")
    print("-" * 70)

    for name, passed_check in checks.items():
        status = "PASS" if passed_check else "FAIL"
        print(f"{status:6} | {name}")

    print("\nREPOSITORY DISTRIBUTION")
    print("-" * 70)

    for repository, count in repository_counts.most_common():
        print(f"{repository}: {count} PRs")

    print("\nFINAL RESULT")
    print("-" * 70)
    print(f"Passed checks: {passed}/{len(checks)}")
    print(f"Failed checks: {failed}")
    print(f"Status: {report['validation_status']}")
    print(f"Report: {OUTPUT_REPORT_FILE}")

    if failed:
        print("\nInspect the validation report before proceeding.")
        raise SystemExit(1)

    print("\nHistorical dataset validation completed successfully.")


if __name__ == "__main__":
    main()
