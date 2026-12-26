
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT_DIR = Path(__file__).resolve().parents[1]

INPUT_FILE = (
    ROOT_DIR / "data/processed/historical_issues_with_verified_prs.jsonl"
)

TRAIN_FILE = ROOT_DIR / "data/processed/historical_bugs.jsonl"

EVALUATION_INPUT_FILE = (
    ROOT_DIR / "data/evaluation/heldout_bugs.jsonl"
)

GROUND_TRUTH_FILE = (
    ROOT_DIR / "data/evaluation/heldout_ground_truth.jsonl"
)

REPORT_FILE = (
    ROOT_DIR / "data/reports/phase1d_split_report.json"
)

TRAIN_RATIO = 0.85

# Explicit allowlist: evaluation agents receive only issue-level information.
EVALUATION_ALLOWED_FIELDS = {
    "issue_number",
    "repository",
    "title",
    "body",
    "html_url",
    "created_at",
}


def read_jsonl(path):
    records = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON at line {line_number}: {error}"
                )

    return records


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )


def parse_datetime(value):
    if not value:
        raise ValueError("Missing created_at timestamp")

    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def remove_pull_request_urls(text):
    """
    Remove GitHub pull-request URLs from issue descriptions.
    """

    if not isinstance(text, str):
        return ""

    pattern = (
        r"https?://github\.com/"
        r"[^/\s]+/[^/\s]+/pull/\d+"
        r"(?:[^\s]*)?"
    )

    return re.sub(
        pattern,
        "[PULL_REQUEST_REFERENCE_REMOVED]",
        text,
        flags=re.IGNORECASE,
    )


def build_evaluation_input(record):
    """
    Construct evaluation input using an explicit field allowlist.

    Labels and all PR/fix metadata are intentionally excluded.
    """

    result = {}

    for field in EVALUATION_ALLOWED_FIELDS:
        if field not in record:
            continue

        value = record[field]

        if field == "body":
            value = remove_pull_request_urls(value)

        result[field] = value

    return result


def build_ground_truth(record):
    """
    Store target labels and verified PR information separately.
    Never provide this file to evaluation agents.
    """

    return {
        "issue_number": record["issue_number"],
        "created_at": record["created_at"],
        "ground_truth_labels": record.get("labels", []),
        "verified_prs": record.get("verified_prs", []),
        "verified_pr_count": record.get("verified_pr_count", 0),
    }


def main():
    print("=" * 70)
    print("PHASE 1D - CHRONOLOGICAL DATASET SPLIT")
    print("=" * 70)

    records = read_jsonl(INPUT_FILE)

    if not records:
        raise ValueError("Accepted dataset is empty.")

    # Validate issue IDs.
    issue_ids = [
        int(record["issue_number"])
        for record in records
    ]

    if len(issue_ids) != len(set(issue_ids)):
        raise ValueError("Duplicate issue IDs found.")

    # Validate and parse dates.
    for record in records:
        record["_parsed_created_at"] = parse_datetime(
            record.get("created_at")
        )

    # Oldest issues first.
    records.sort(
        key=lambda record: (
            record["_parsed_created_at"],
            int(record["issue_number"]),
        )
    )

    train_count = round(len(records) * TRAIN_RATIO)

    train_records = records[:train_count]
    evaluation_records = records[train_count:]

    if not train_records or not evaluation_records:
        raise ValueError("Invalid split: one partition is empty.")

    # Create historical memory records.
    historical_memory = []

    for record in train_records:
        clean_record = {
            key: value
            for key, value in record.items()
            if key != "_parsed_created_at"
        }

        historical_memory.append(clean_record)

    # Create sanitized evaluation inputs and separate ground truth.
    evaluation_inputs = []
    evaluation_ground_truth = []

    for record in evaluation_records:
        evaluation_inputs.append(
            build_evaluation_input(record)
        )

        evaluation_ground_truth.append(
            build_ground_truth(record)
        )

    # Verify chronological ordering.
    train_dates = [
        record["_parsed_created_at"]
        for record in train_records
    ]

    evaluation_dates = [
        record["_parsed_created_at"]
        for record in evaluation_records
    ]

    chronological_order_valid = (
        max(train_dates) <= min(evaluation_dates)
    )

    # Verify issue IDs do not overlap.
    train_ids = {
        int(record["issue_number"])
        for record in train_records
    }

    evaluation_ids = {
        int(record["issue_number"])
        for record in evaluation_records
    }

    no_overlap = train_ids.isdisjoint(evaluation_ids)

    # Verify evaluation inputs contain no target/fix fields.
    forbidden_fields = {
        "labels",
        "verified_prs",
        "verified_pr_count",
        "verified_at",
        "changed_files",
        "pr_number",
        "pr_owner",
        "pr_repository",
    }

    evaluation_field_leaks = []

    for record in evaluation_inputs:
        leaked = forbidden_fields.intersection(record.keys())

        if leaked:
            evaluation_field_leaks.append({
                "issue_number": record.get("issue_number"),
                "fields": sorted(leaked),
            })

    # Verify that PR URLs were scrubbed from evaluation bodies.
    remaining_pr_urls = []

    for record in evaluation_inputs:
        body = record.get("body", "")

        if re.search(
            r"https?://github\.com/[^/\s]+/[^/\s]+/pull/\d+",
            body,
            flags=re.IGNORECASE,
        ):
            remaining_pr_urls.append(record["issue_number"])

    checks = {
        "train_and_evaluation_nonempty": bool(train_records and evaluation_records),
        "no_issue_id_overlap": no_overlap,
        "chronological_order_valid": chronological_order_valid,
        "all_evaluation_fields_allowlisted": all(
            set(record.keys()).issubset(EVALUATION_ALLOWED_FIELDS)
            for record in evaluation_inputs
        ),
        "no_target_or_pr_field_leakage": len(evaluation_field_leaks) == 0,
        "no_pull_request_urls_in_evaluation_bodies": len(remaining_pr_urls) == 0,
        "all_records_accounted_for": (
            len(train_records) + len(evaluation_records) == len(records)
        ),
    }

    # Remove internal parsed datetime before writing.
    write_jsonl(TRAIN_FILE, historical_memory)
    write_jsonl(EVALUATION_INPUT_FILE, evaluation_inputs)
    write_jsonl(GROUND_TRUTH_FILE, evaluation_ground_truth)

    report = {
        "phase": "1D",
        "strategy": "chronological",
        "train_ratio": TRAIN_RATIO,
        "evaluation_ratio": round(1 - TRAIN_RATIO, 2),

        "source_record_count": len(records),

        "training": {
            "record_count": len(train_records),
            "first_created_at": train_records[0]["created_at"],
            "last_created_at": train_records[-1]["created_at"],
            "output_file": str(TRAIN_FILE.relative_to(ROOT_DIR)),
        },

        "evaluation": {
            "record_count": len(evaluation_records),
            "first_created_at": evaluation_records[0]["created_at"],
            "last_created_at": evaluation_records[-1]["created_at"],
            "output_file": str(
                EVALUATION_INPUT_FILE.relative_to(ROOT_DIR)
            ),
            "ground_truth_file": str(
                GROUND_TRUTH_FILE.relative_to(ROOT_DIR)
            ),
        },

        "cutoff": {
            "last_training_issue_created_at": train_records[-1]["created_at"],
            "first_evaluation_issue_created_at": evaluation_records[0]["created_at"],
        },

        "leakage_prevention": {
            "evaluation_allowed_fields": sorted(EVALUATION_ALLOWED_FIELDS),
            "forbidden_fields": sorted(forbidden_fields),
            "evaluation_field_leaks": evaluation_field_leaks,
            "remaining_pull_request_urls": remaining_pr_urls,
            "ground_truth_stored_separately": True,
        },

        "checks": checks,
        "passed_checks": sum(checks.values()),
        "failed_checks": len(checks) - sum(checks.values()),
        "validation_status": (
            "PASS" if all(checks.values()) else "FAIL"
        ),

        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\nDATASET SPLIT SUMMARY")
    print("-" * 70)
    print(f"Total accepted issues: {len(records)}")
    print(f"Historical memory:    {len(train_records)}")
    print(f"Held-out evaluation:  {len(evaluation_records)}")

    print("\nCHRONOLOGICAL CUTOFF")
    print("-" * 70)
    print(
        "Last training issue: ",
        train_records[-1]["created_at"],
    )
    print(
        "First evaluation issue:",
        evaluation_records[0]["created_at"],
    )

    print("\nLEAKAGE VALIDATION")
    print("-" * 70)

    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL':6} | {name}")

    print("\nOUTPUT FILES")
    print("-" * 70)
    print(TRAIN_FILE)
    print(EVALUATION_INPUT_FILE)
    print(GROUND_TRUTH_FILE)
    print(REPORT_FILE)

    print("\nFINAL RESULT")
    print("-" * 70)
    print(f"Passed: {sum(checks.values())}/{len(checks)}")
    print(f"Status: {report['validation_status']}")

    if not all(checks.values()):
        raise SystemExit(1)

    print("\nPhase 1D chronological split completed successfully.")


if __name__ == "__main__":
    main()
