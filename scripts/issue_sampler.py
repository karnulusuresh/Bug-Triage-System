
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from src.ingestion.github_client import GitHubClient


SAMPLE_SIZE = 100

RAW_DIR = ROOT_DIR / "data" / "raw"
REPORT_DIR = ROOT_DIR / "data" / "reports"

SAMPLE_FILE = RAW_DIR / "phase1b_issue_sample.jsonl"
REPORT_FILE = REPORT_DIR / "phase1b_sampling_report.json"


def normalize_issue(issue):
    """Keep useful issue metadata while preserving the original labels."""

    labels = [
        label.get("name", "")
        for label in issue.get("labels", [])
        if isinstance(label, dict)
    ]

    return {
        "issue_number": issue.get("number"),
        "title": issue.get("title"),
        "body": issue.get("body"),
        "state": issue.get("state"),
        "state_reason": issue.get("state_reason"),
        "created_at": issue.get("created_at"),
        "updated_at": issue.get("updated_at"),
        "closed_at": issue.get("closed_at"),
        "html_url": issue.get("html_url"),
        "labels": labels,
        "author": (
            issue.get("user", {}).get("login")
            if issue.get("user")
            else None
        ),
        "assignees": [
            user.get("login")
            for user in issue.get("assignees", [])
        ],
        "comments_count": issue.get("comments", 0),
    }


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    client = GitHubClient()

    query = (
        f"repo:{client.owner}/{client.repo} "
        "is:issue is:closed label:bug"
    )

    params = {
        "q": query,
        "per_page": SAMPLE_SIZE,
        "page": 1,
        "sort": "created",
        "order": "desc",
    }

    print("=" * 65)
    print("PHASE 1B.2 - GITHUB ISSUE SAMPLING")
    print("=" * 65)
    print(f"Repository: {client.owner}/{client.repo}")
    print(f"Sample size: {SAMPLE_SIZE}")
    print(f"Query: {query}")

    # Search API returns an object containing total_count and items.
    # It is not a normal paginated list response.
    response = client._request(
        "GET",
        client._build_rest_url("search/issues"),
        params=params,
    )

    result = response.json()
    issues = result.get("items", [])

    normalized_issues = []

    for issue in issues:
        # Defensive check: exclude pull requests.
        if "pull_request" in issue:
            continue

        normalized_issues.append(normalize_issue(issue))

    # Save the sampled issues as JSON Lines.
    with SAMPLE_FILE.open("w", encoding="utf-8") as file:
        for issue in normalized_issues:
            file.write(
                json.dumps(issue, ensure_ascii=False) + "\n"
            )

    # Analyze label distribution.
    label_counter = Counter()

    for issue in normalized_issues:
        label_counter.update(
            label.lower().strip()
            for label in issue["labels"]
            if label.strip()
        )

    # Identify missing or questionable metadata.
    missing_fields = {
        "title": 0,
        "created_at": 0,
        "closed_at": 0,
        "labels": 0,
        "author": 0,
    }

    for issue in normalized_issues:
        for field in missing_fields:
            if not issue.get(field):
                missing_fields[field] += 1

    duplicate_numbers = (
        len(normalized_issues)
        - len({
            issue["issue_number"]
            for issue in normalized_issues
        })
    )

    bug_label_count = sum(
        1
        for issue in normalized_issues
        if any(
            label.lower() == "bug"
            for label in issue["labels"]
        )
    )

    spam_count = sum(
        1
        for issue in normalized_issues
        if any(
            label.lower() == "~spam"
            for label in issue["labels"]
        )
    )

    DUPLICATE_LABELS = {
    "duplicate",
    "*duplicate",
    }

    duplicate_label_count = sum(
        1
        for issue in normalized_issues
        if any(
            label.lower().strip() in DUPLICATE_LABELS
            for label in issue["labels"]
        )
    )

    report = {
        "phase": "Phase 1B.2 - Issue Sampling",
        "repository": f"{client.owner}/{client.repo}",
        "query": query,
        "sample_requested": SAMPLE_SIZE,
        "sample_returned": len(normalized_issues),
        "github_total_count": result.get("total_count"),
        "incomplete_results": result.get("incomplete_results"),
        "sort": "created",
        "order": "desc",
        "sampled_at": datetime.now(timezone.utc).isoformat(),
        "label_frequency": dict(label_counter.most_common()),
        "basic_checks": {
            "issues_with_bug_label": bug_label_count,
            "issues_with_spam_label": spam_count,
            "issues_with_duplicate_label": duplicate_label_count,
            "duplicate_issue_numbers": duplicate_numbers,
            "missing_metadata_counts": missing_fields,
        },
        "output_file": str(SAMPLE_FILE.relative_to(ROOT_DIR)),
    }

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print("\nSAMPLING RESULTS")
    print("-" * 65)
    print(f"GitHub matching issues: {result.get('total_count')}")
    print(f"Issues collected:       {len(normalized_issues)}")
    print(f"Bug label verified:     {bug_label_count}")
    print(f"Spam-labelled issues:   {spam_count}")
    print(f"Duplicate-labelled:     {duplicate_label_count}")
    print(f"Duplicate issue IDs:    {duplicate_numbers}")

    print("\nLABEL FREQUENCY")
    print("-" * 65)

    for label, count in label_counter.most_common():
        print(f"{label:<40} {count}")

    print("\nMISSING METADATA")
    print("-" * 65)

    for field, count in missing_fields.items():
        print(f"{field:<25} {count}")

    print("\nOUTPUT FILES")
    print("-" * 65)
    print(SAMPLE_FILE)
    print(REPORT_FILE)

    print("\nPhase 1B.2 sampling completed.")


if __name__ == "__main__":
    main()
