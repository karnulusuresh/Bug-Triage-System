
import json
import hashlib
from collections import Counter
from datetime import datetime
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]

CANDIDATES_FILE = ROOT / "data/raw/historical_issue_candidates.jsonl"
PLAN_FILE = ROOT / "data/reports/phase1c_collection_window_plan.json"
CHECKPOINT_FILE = ROOT / "data/reports/historical_collection_checkpoint.json"
REPORT_FILE = ROOT / "data/reports/historical_candidate_validation_report.json"

SAMPLING_SEED = "vscode-bug-triage-phase1c-v1"


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def stable_hash(issue_number):
    value = f"{SAMPLING_SEED}:{issue_number}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main():
    print("=" * 65)
    print("PHASE 1C.1A - CANDIDATE DATASET VALIDATION")
    print("=" * 65)

    plan = load_json(PLAN_FILE)
    checkpoint = load_json(CHECKPOINT_FILE)

    records = []
    malformed_lines = []

    with CANDIDATES_FILE.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                malformed_lines.append(line_number)

    issue_numbers = [
        record.get("issue_number")
        for record in records
    ]

    duplicate_numbers = [
        number
        for number, count in Counter(issue_numbers).items()
        if count > 1
    ]

    window_counts = Counter(
        record.get("window_id")
        for record in records
    )

    window_lookup = {
        f"WINDOW_{index + 1:03d}": window
        for index, window in enumerate(plan["windows"])
    }

    missing_fields = []
    invalid_records = []
    invalid_dates = []
    invalid_hashes = []
    invalid_windows = []

    for record in records:
        number = record.get("issue_number")

        required_fields = [
            "issue_number",
            "title",
            "created_at",
            "closed_at",
            "author",
            "labels",
            "html_url",
            "window_id",
            "sampling_hash",
        ]

        for field in required_fields:
            if record.get(field) is None:
                missing_fields.append({
                    "issue_number": number,
                    "field": field,
                })

        labels = {
            str(label).lower().strip()
            for label in record.get("labels", [])
        }

        if record.get("state") != "closed" or "bug" not in labels:
            invalid_records.append(number)

        if record.get("source") != "github_search_api":
            invalid_records.append(number)

        if record.get("repository") != "microsoft/vscode":
            invalid_records.append(number)

        if record.get("sampling_hash") != stable_hash(number):
            invalid_hashes.append(number)

        window_id = record.get("window_id")

        if window_id not in window_lookup:
            invalid_windows.append(number)
            continue

        try:
            created_date = datetime.fromisoformat(
                record["created_at"].replace("Z", "+00:00")
            ).date()

            window = window_lookup[window_id]

            start_date = datetime.strptime(
                window["start_date"], "%Y-%m-%d"
            ).date()

            end_date = datetime.strptime(
                window["end_date"], "%Y-%m-%d"
            ).date()

            if not start_date <= created_date <= end_date:
                invalid_dates.append(number)

        except (ValueError, TypeError, KeyError):
            invalid_dates.append(number)

    # Check window quota consistency.
    quota_mismatches = []

    for window_id, window in window_lookup.items():
        actual = window_counts.get(window_id, 0)
        expected = window["candidate_quota"]

        if actual != expected:
            quota_mismatches.append({
                "window_id": window_id,
                "expected": expected,
                "actual": actual,
            })

    # Check checkpoint completion.
    completed_windows = set(
        checkpoint.get("completed_windows", [])
    )

    expected_windows = set(window_lookup)

    missing_completed_windows = sorted(
        expected_windows - completed_windows
    )

    unexpected_completed_windows = sorted(
        completed_windows - expected_windows
    )

    # Summary.
    checks = {
        "target_count": len(records) == plan["initial_candidate_target"],
        "unique_issue_numbers": len(duplicate_numbers) == 0,
        "valid_jsonl": len(malformed_lines) == 0,
        "required_fields_present": len(missing_fields) == 0,
        "closed_bug_issues": len(invalid_records) == 0,
        "valid_sampling_hashes": len(invalid_hashes) == 0,
        "valid_window_ids": len(invalid_windows) == 0,
        "created_dates_within_windows": len(invalid_dates) == 0,
        "window_quotas_match": len(quota_mismatches) == 0,
        "all_windows_completed": len(missing_completed_windows) == 0,
    }

    passed = all(checks.values())

    validation_report = {
        "phase": "1C.1A",
        "repository": "microsoft/vscode",
        "candidate_count": len(records),
        "unique_issue_count": len(set(issue_numbers)),
        "duplicate_issue_numbers": duplicate_numbers,
        "malformed_jsonl_lines": malformed_lines,
        "missing_fields": missing_fields,
        "invalid_records": sorted(set(invalid_records)),
        "invalid_sampling_hashes": invalid_hashes,
        "invalid_window_records": invalid_windows,
        "invalid_created_dates": invalid_dates,
        "quota_mismatches": quota_mismatches,
        "missing_completed_windows": missing_completed_windows,
        "unexpected_completed_windows": unexpected_completed_windows,
        "window_distribution": dict(sorted(window_counts.items())),
        "checks": checks,
        "validation_passed": passed,
        "validated_at_utc": datetime.now(timezone.utc).isoformat() + "Z",
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(validation_report, file, indent=2)

    print(f"\nCandidate records: {len(records)}")
    print(f"Unique issue numbers: {len(set(issue_numbers))}")
    print(f"Duplicate issue numbers: {len(duplicate_numbers)}")
    print(f"Malformed JSONL lines: {len(malformed_lines)}")
    print(f"Missing required fields: {len(missing_fields)}")
    print(f"Invalid records: {len(set(invalid_records))}")
    print(f"Invalid sampling hashes: {len(invalid_hashes)}")
    print(f"Invalid date-window assignments: {len(invalid_dates)}")
    print(f"Window quota mismatches: {len(quota_mismatches)}")
    print(f"Missing completed windows: {len(missing_completed_windows)}")

    print("\nVALIDATION CHECKS")

    for name, result in checks.items():
        print(f"{name}: {'PASS' if result else 'FAIL'}")

    print("\n" + "=" * 65)

    if passed:
        print("CANDIDATE DATASET VALIDATION PASSED")
    else:
        print("CANDIDATE DATASET VALIDATION FAILED")

    print(f"Report: {REPORT_FILE}")

    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
