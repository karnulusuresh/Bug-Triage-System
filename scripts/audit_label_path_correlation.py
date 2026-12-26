
import json
import sys
from pathlib import Path
from collections import Counter, defaultdict

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

INPUT_FILE = (
    ROOT_DIR
    / "data"
    / "processed"
    / "phase1b_verified_issues.jsonl"
)

OUTPUT_FILE = (
    ROOT_DIR
    / "data"
    / "reports"
    / "phase1b_label_path_correlation.json"
)

PATH_DEPTH = 3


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
                    f"Invalid JSON at line {line_number}: {exc}"
                )

    return records


def get_path_prefix(filename):
    """Normalize a filename into a repository-area prefix."""

    parts = [
        part.strip()
        for part in filename.replace("\\", "/").split("/")
        if part.strip()
    ]

    return "/".join(parts[:PATH_DEPTH])


def main():
    print("=" * 70)
    print("PHASE 1B.5 - LABEL TO PATH CORRELATION AUDIT")
    print("=" * 70)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    issues = load_jsonl(INPUT_FILE)

    # Number of accepted issues carrying each label.
    label_issue_counts = Counter()

    # Distinct issue count for each label/path combination.
    label_path_issue_counts = defaultdict(Counter)

    # Changed-file count for each label/path combination.
    label_path_file_counts = defaultdict(Counter)

    # Overall repository-area frequency.
    overall_path_counts = Counter()

    total_changed_files = 0
    missing_paths = 0

    for issue in issues:

        labels = {
            label.strip().lower()
            for label in issue.get("labels", [])
            if isinstance(label, str) and label.strip()
        }

        issue_path_prefixes = set()
        issue_file_prefix_counts = Counter()

        verified_prs = issue.get("verified_prs", [])

        for pr in verified_prs:

            for changed_file in pr.get("changed_files", []):

                filename = changed_file.get("filename")

                if not filename:
                    missing_paths += 1
                    continue

                prefix = get_path_prefix(filename)

                if not prefix:
                    missing_paths += 1
                    continue

                total_changed_files += 1

                issue_path_prefixes.add(prefix)
                issue_file_prefix_counts[prefix] += 1
                overall_path_counts[prefix] += 1

        # Count each issue only once per label/path combination.
        for label in labels:

            label_issue_counts[label] += 1

            for prefix in issue_path_prefixes:
                label_path_issue_counts[label][prefix] += 1

            for prefix, file_count in issue_file_prefix_counts.items():
                label_path_file_counts[label][prefix] += file_count

    # Construct detailed correlation results.
    correlations = {}

    for label, issue_count in sorted(label_issue_counts.items()):

        associations = []

        for prefix, supporting_issues in (
            label_path_issue_counts[label].items()
        ):

            supporting_files = (
                label_path_file_counts[label][prefix]
            )

            support_percentage = (
                supporting_issues / issue_count
            ) * 100

            associations.append({
                "path_prefix": prefix,
                "supporting_issues": supporting_issues,
                "supporting_files": supporting_files,
                "label_issue_count": issue_count,
                "support_percentage": round(
                    support_percentage, 2
                )
            })

        associations.sort(
            key=lambda item: (
                item["supporting_issues"],
                item["supporting_files"]
            ),
            reverse=True
        )

        correlations[label] = {
            "issue_count": issue_count,
            "path_associations": associations
        }

    report = {
        "audit_name": "Phase 1B.5 - Label Path Correlation",
        "accepted_issues": len(issues),
        "total_changed_files": total_changed_files,
        "missing_file_paths": missing_paths,
        "path_prefix_depth": PATH_DEPTH,
        "overall_path_frequency": dict(
            overall_path_counts.most_common()
        ),
        "label_frequencies": dict(
            label_issue_counts.most_common()
        ),
        "label_path_correlations": correlations
    }

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        json.dump(
            report,
            file,
            indent=4,
            ensure_ascii=False
        )

    # Console summary.
    print(f"\nAccepted issues: {len(issues)}")
    print(f"Changed files: {total_changed_files}")
    print(f"Missing paths: {missing_paths}")
    print(f"Unique labels: {len(label_issue_counts)}")

    print("\nLABEL-TO-PATH CORRELATIONS")
    print("-" * 70)

    for label, details in sorted(
        correlations.items(),
        key=lambda item: item[1]["issue_count"],
        reverse=True
    ):

        if details["issue_count"] < 2:
            continue

        print(
            f"\n{label} "
            f"({details['issue_count']} issues)"
        )

        for association in details["path_associations"][:5]:

            print(
                f"  {association['path_prefix']:<45}"
                f"Issues: {association['supporting_issues']:>3}  "
                f"Files: {association['supporting_files']:>3}  "
                f"Support: {association['support_percentage']:>6.2f}%"
            )

    print("\nREPORT SAVED")
    print(OUTPUT_FILE)

    print("\nPhase 1B.5 completed.")


if __name__ == "__main__":
    main()
