
import json
import re
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

SOURCE_PATH = (
    PROJECT_ROOT / "data/processed/historical_bugs.jsonl"
)

TRAIN_PATH = (
    PROJECT_ROOT / "data/processed/validation_training_bugs.jsonl"
)

VALIDATION_INPUT_PATH = (
    PROJECT_ROOT / "data/validation/validation_bugs.jsonl"
)

VALIDATION_GROUND_TRUTH_PATH = (
    PROJECT_ROOT / "data/validation/validation_ground_truth.jsonl"
)

REPORT_PATH = (
    PROJECT_ROOT / "data/reports/phase2f1_validation_split_report.json"
)

EXPECTED_RECORD_COUNT = 925
TRAIN_RATIO = 0.80

# Only these fields are exposed to the validation retrieval pipeline.
VALIDATION_INPUT_FIELDS = [
    "issue_number",
    "repository",
    "title",
    "body",
    "html_url",
    "created_at"
]

# PR and label information is kept separately for evaluation only.
GROUND_TRUTH_FIELDS = [
    "issue_number",
    "created_at",
    "ground_truth_labels",
    "verified_prs",
    "verified_pr_count"
]

PR_URL_PATTERN = re.compile(
    r"https?://github\.com/[^/\s)]+/[^/\s)]+/pull/\d+[^\s)]*",
    re.IGNORECASE
)


def load_jsonl(path):
    records = []

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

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


def save_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def parse_timestamp(value):
    if not value:
        raise ValueError("Missing created_at timestamp.")

    try:
        return datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise ValueError(
            f"Invalid created_at timestamp: {value}"
        ) from exc


def sanitize_body(body):
    if not body:
        return ""

    # Remove GitHub pull-request URLs from validation inputs.
    return PR_URL_PATTERN.sub("[PR URL REMOVED]", body)


def create_validation_input(record):
    return {
        "issue_number": record["issue_number"],
        "repository": record.get("repository", ""),
        "title": record.get("title", ""),
        "body": sanitize_body(record.get("body", "")),
        "html_url": record.get("html_url", ""),
        "created_at": record["created_at"]
    }


def create_ground_truth(record):
    verified_prs = record.get("verified_prs", [])

    return {
        "issue_number": record["issue_number"],
        "created_at": record["created_at"],
        "ground_truth_labels": record.get("labels", {}),
        "verified_prs": verified_prs,
        "verified_pr_count": len(verified_prs)
    }


def validate_split(source, training, validation, ground_truth):
    checks = {}

    source_ids = {
        record["issue_number"] for record in source
    }

    training_ids = {
        record["issue_number"] for record in training
    }

    validation_ids = {
        record["issue_number"] for record in validation
    }

    ground_truth_ids = {
        record["issue_number"] for record in ground_truth
    }

    checks["source_count_correct"] = (
        len(source) == EXPECTED_RECORD_COUNT
    )

    checks["unique_source_issue_ids"] = (
        len(source_ids) == len(source)
    )

    checks["no_training_validation_overlap"] = (
        training_ids.isdisjoint(validation_ids)
    )

    checks["all_source_records_accounted_for"] = (
        training_ids.union(validation_ids) == source_ids
    )

    checks["training_and_validation_counts"] = (
        len(training) + len(validation) == len(source)
    )

    checks["ground_truth_alignment"] = (
        validation_ids == ground_truth_ids
    )

    checks["validation_input_allowlist"] = all(
        set(record.keys()) == set(VALIDATION_INPUT_FIELDS)
        for record in validation
    )

    checks["ground_truth_has_pr_evidence"] = all(
        isinstance(record.get("verified_prs"), list)
        for record in ground_truth
    )

    checks["no_pr_urls_in_validation_bodies"] = all(
        not PR_URL_PATTERN.search(record.get("body", ""))
        for record in validation
    )

    checks["chronological_order"] = (
        max(
            parse_timestamp(record["created_at"])
            for record in training
        )
        <=
        min(
            parse_timestamp(record["created_at"])
            for record in validation
        )
    )

    return checks


def main():
    print("=" * 75)
    print("PHASE 2F.1 - CHRONOLOGICAL VALIDATION SPLIT")
    print("=" * 75)

    source = load_jsonl(SOURCE_PATH)

    print(f"\nSource records: {len(source)}")

    if len(source) != EXPECTED_RECORD_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_RECORD_COUNT} historical records, "
            f"found {len(source)}. Aborting to protect the split."
        )

    # Validate IDs and timestamps before splitting.
    issue_ids = [
        record.get("issue_number")
        for record in source
    ]

    if None in issue_ids or len(issue_ids) != len(set(issue_ids)):
        raise ValueError(
            "Missing or duplicate issue numbers in source."
        )

    for record in source:
        parse_timestamp(record.get("created_at"))

        if not isinstance(record.get("verified_prs"), list):
            raise ValueError(
                f"Issue #{record['issue_number']} has invalid verified_prs."
            )

    # Deterministic chronological ordering.
    ordered = sorted(
        source,
        key=lambda record: (
            parse_timestamp(record["created_at"]),
            record["issue_number"]
        )
    )

    # Initial 80/20 split.
    train_count = round(len(ordered) * TRAIN_RATIO)

    # Avoid splitting records with identical creation timestamps.
    boundary_timestamp = ordered[train_count - 1]["created_at"]

    while (
        train_count > 0
        and train_count < len(ordered)
        and ordered[train_count]["created_at"] == boundary_timestamp
    ):
        train_count -= 1

    training_records = ordered[:train_count]
    validation_records = ordered[train_count:]

    if not training_records or not validation_records:
        raise ValueError("Training or validation split is empty.")

    # Training documents retain their full historical metadata.
    training_output = training_records

    # Validation inputs contain no labels or PR/fix metadata.
    validation_output = [
        create_validation_input(record)
        for record in validation_records
    ]

    # Ground truth is stored separately and never indexed.
    ground_truth_output = [
        create_ground_truth(record)
        for record in validation_records
    ]

    checks = validate_split(
        ordered,
        training_output,
        validation_output,
        ground_truth_output
    )

    print("\nSPLIT SUMMARY")
    print("-" * 75)
    print(f"Total historical records: {len(ordered)}")
    print(f"Training records:         {len(training_output)}")
    print(f"Validation records:       {len(validation_output)}")
    print(
        f"Training percentage:      "
        f"{len(training_output) / len(ordered):.2%}"
    )
    print(
        f"Validation percentage:    "
        f"{len(validation_output) / len(ordered):.2%}"
    )

    print("\nCHRONOLOGICAL BOUNDARY")
    print("-" * 75)
    print(
        "Last training issue:     "
        f"#{training_records[-1]['issue_number']} "
        f"({training_records[-1]['created_at']})"
    )
    print(
        "First validation issue:  "
        f"#{validation_records[0]['issue_number']} "
        f"({validation_records[0]['created_at']})"
    )

    print("\nVALIDATION CHECKS")
    print("-" * 75)

    for name, passed in checks.items():
        print(f"{name}: {'PASS' if passed else 'FAIL'}")

    failed_checks = [
        name for name, passed in checks.items()
        if not passed
    ]

    if failed_checks:
        raise RuntimeError(
            f"Validation split failed: {failed_checks}"
        )

    # Save only after all checks pass.
    save_jsonl(TRAIN_PATH, training_output)
    save_jsonl(VALIDATION_INPUT_PATH, validation_output)
    save_jsonl(
        VALIDATION_GROUND_TRUTH_PATH,
        ground_truth_output
    )

    report = {
        "phase": "2F.1",
        "split_type": "chronological_validation_split",
        "source_file": str(SOURCE_PATH.relative_to(PROJECT_ROOT)),
        "total_records": len(ordered),
        "training_records": len(training_output),
        "validation_records": len(validation_output),
        "training_ratio": len(training_output) / len(ordered),
        "validation_ratio": len(validation_output) / len(ordered),
        "last_training_created_at": training_records[-1]["created_at"],
        "first_validation_created_at": validation_records[0]["created_at"],
        "training_file": str(TRAIN_PATH.relative_to(PROJECT_ROOT)),
        "validation_input_file": str(
            VALIDATION_INPUT_PATH.relative_to(PROJECT_ROOT)
        ),
        "validation_ground_truth_file": str(
            VALIDATION_GROUND_TRUTH_PATH.relative_to(PROJECT_ROOT)
        ),
        "validation_input_fields": VALIDATION_INPUT_FIELDS,
        "ground_truth_fields": GROUND_TRUTH_FIELDS,
        "checks": checks,
        "limitations": [
            "Validation relevance is based on historical PR/file evidence.",
            "File overlap is a proxy, not human-confirmed semantic relevance.",
            "Validation ground truth must never enter retrieval.",
            "The existing 163-issue held-out dataset remains separate."
        ]
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_PATH.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\nOUTPUT FILES")
    print("-" * 75)
    print(TRAIN_PATH)
    print(VALIDATION_INPUT_PATH)
    print(VALIDATION_GROUND_TRUTH_PATH)
    print(REPORT_PATH)

    print("\nPHASE 2F.1 COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    main()
