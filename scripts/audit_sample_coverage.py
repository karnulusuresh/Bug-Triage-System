
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

INPUT_FILE = (
    ROOT_DIR / "data" / "processed"
    / "phase1b_verified_issues.jsonl"
)

REPORT_FILE = (
    ROOT_DIR / "data" / "reports"
    / "phase1b_coverage_audit.json"
)


def load_jsonl(path):
    records = []

    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    return records


def get_path_prefix(filename):
    """Return a useful directory prefix without assuming ownership."""

    parts = filename.replace("\\", "/").strip("/").split("/")

    if len(parts) >= 3:
        return "/".join(parts[:3])

    return "/".join(parts)


def get_extension(filename):
    name = filename.rsplit("/", 1)[-1]

    if "." not in name or name.startswith("."):
        return "[no extension]"

    return "." + name.rsplit(".", 1)[-1].lower()


def main():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    issues = load_jsonl(INPUT_FILE)

    label_issue_counts = Counter()
    path_issue_counts = Counter()
    path_file_counts = Counter()
    extension_file_counts = Counter()
    pr_counts = Counter()
    file_status_counts = Counter()

    missing_paths = []
    total_prs = 0
    total_files = 0

    for issue in issues:
        issue_number = issue.get("issue_number")
        labels = {
            label.strip().lower()
            for label in issue.get("labels", [])
            if label.strip()
        }

        for label in labels:
            label_issue_counts[label] += 1

        prs = issue.get("verified_prs", [])
        pr_counts[len(prs)] += 1
        total_prs += len(prs)

        issue_prefixes = set()

        for pr in prs:
            for changed_file in pr.get("changed_files", []):
                filename = changed_file.get("filename")

                if not filename:
                    missing_paths.append({
                        "issue_number": issue_number,
                        "pr_number": pr.get("number"),
                    })
                    continue

                total_files += 1

                prefix = get_path_prefix(filename)
                extension = get_extension(filename)

                path_file_counts[prefix] += 1
                extension_file_counts[extension] += 1
                file_status_counts[
                    changed_file.get("status", "unknown")
                ] += 1

                issue_prefixes.add(prefix)

        for prefix in issue_prefixes:
            path_issue_counts[prefix] += 1

    report = {
        "phase": "Phase 1B.4 - Sample Coverage Audit",
        "repository": "microsoft/vscode",
        "accepted_issue_count": len(issues),
        "total_verified_prs": total_prs,
        "total_changed_files": total_files,
        "issues_with_missing_file_paths": len(missing_paths),
        "label_issue_frequency": dict(
            label_issue_counts.most_common()
        ),
        "path_prefix_issue_frequency": dict(
            path_issue_counts.most_common()
        ),
        "path_prefix_file_frequency": dict(
            path_file_counts.most_common()
        ),
        "file_extension_frequency": dict(
            extension_file_counts.most_common()
        ),
        "file_status_frequency": dict(file_status_counts),
        "pull_requests_per_issue": dict(pr_counts),
        "missing_path_records": missing_paths,
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print("=" * 70)
    print("PHASE 1B.4 - SAMPLE COVERAGE AUDIT")
    print("=" * 70)

    print(f"Accepted issues:       {len(issues)}")
    print(f"Verified PRs:          {total_prs}")
    print(f"Changed files:         {total_files}")
    print(f"Missing file paths:    {len(missing_paths)}")

    print("\nLABEL FREQUENCY")
    print("-" * 70)

    for label, count in label_issue_counts.most_common():
        print(f"{label:<40} {count:>5}")

    print("\nTOP FILE PATH PREFIXES")
    print("-" * 70)

    for prefix, count in path_file_counts.most_common(25):
        print(f"{prefix:<45} {count:>5}")

    print("\nTOP FILE EXTENSIONS")
    print("-" * 70)

    for extension, count in extension_file_counts.most_common(20):
        print(f"{extension:<25} {count:>5}")

    print("\nFILE CHANGE STATUSES")
    print("-" * 70)

    for status, count in file_status_counts.items():
        print(f"{status:<25} {count:>5}")

    print("\nREPORT SAVED")
    print(REPORT_FILE)

    print("\nPhase 1B.4 completed.")


if __name__ == "__main__":
    main()
