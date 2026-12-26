
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from src.ingestion.github_client import GitHubClient


SAMPLE_FILE = ROOT_DIR / "data" / "raw" / "phase1b_issue_sample.jsonl"

ACCEPTED_FILE = ROOT_DIR / "data" / "processed" / "phase1b_verified_issues.jsonl"
REJECTED_FILE = ROOT_DIR / "data" / "reports" / "phase1b_rejected_issues.jsonl"
REPORT_FILE = ROOT_DIR / "data" / "reports" / "phase1b_pr_verification_report.json"


def load_jsonl(path):
    records = []

    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))

    return records


def save_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def verify_issue(client, issue):
    """Verify an issue has at least one merged closing PR with changed files."""

    issue_number = issue["issue_number"]

    result = {
        "issue": issue,
        "verified_prs": [],
        "rejection_reason": None,
        "verification_errors": [],
    }

    try:
        closing_prs = client.get_issue_closing_prs(issue_number)
    except Exception as exc:
        result["rejection_reason"] = "closing_pr_lookup_failed"
        result["verification_errors"].append(str(exc))
        return result

    if not closing_prs:
        result["rejection_reason"] = "no_verified_closing_pr"
        return result

    seen_pr_numbers = set()

    for pr_reference in closing_prs:
        pr_number = pr_reference.get("number")

        if not pr_number or pr_number in seen_pr_numbers:
            continue

        seen_pr_numbers.add(pr_number)

        try:
            pr = client.get_pull_request(pr_number)

            # Independently verify the merged state using REST metadata.
            is_merged = (
                pr.get("merged") is True
                or pr.get("merged_at") is not None
            )

            if pr.get("state") != "closed" or not is_merged:
                continue

            files = client.get_pull_files(pr_number)

            if not files:
                continue

            changed_files = [
                {
                    "filename": item.get("filename"),
                    "status": item.get("status"),
                    "additions": item.get("additions", 0),
                    "deletions": item.get("deletions", 0),
                    "changes": item.get("changes", 0),
                }
                for item in files
                if item.get("filename")
            ]

            if not changed_files:
                continue

            result["verified_prs"].append({
                "number": pr_number,
                "title": pr.get("title"),
                "html_url": pr.get("html_url"),
                "merged_at": pr.get("merged_at"),
                "base_branch": pr.get("base", {}).get("ref"),
                "head_branch": pr.get("head", {}).get("ref"),
                "changed_files_count": len(changed_files),
                "changed_files": changed_files,
            })

        except Exception as exc:
            result["verification_errors"].append(
                f"PR {pr_number}: {str(exc)}"
            )

    if result["verified_prs"]:
        return result

    if result["verification_errors"]:
        result["rejection_reason"] = "pr_verification_failed"
    else:
        result["rejection_reason"] = "no_merged_pr_with_changed_files"

    return result


def main():
    client = GitHubClient()

    issues = load_jsonl(SAMPLE_FILE)

    accepted = []
    rejected = []

    rejection_counts = Counter()

    print("=" * 70)
    print("PHASE 1B.3 - LINKED MERGED PR VERIFICATION")
    print("=" * 70)

    print(f"Sampled issues: {len(issues)}")
    print(f"Repository: {client.owner}/{client.repo}")

    for index, issue in enumerate(issues, start=1):
        issue_number = issue["issue_number"]

        print(
            f"[{index}/{len(issues)}] "
            f"Checking issue #{issue_number}...",
            end=" ",
            flush=True,
        )

        result = verify_issue(client, issue)

        if result["verified_prs"]:
            accepted_record = {
                **issue,
                "verified_prs": result["verified_prs"],
                "verified_pr_count": len(result["verified_prs"]),
                "verified_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            accepted.append(accepted_record)

            print(
                f"ACCEPTED "
                f"({len(result['verified_prs'])} verified PRs)"
            )

        else:
            rejected_record = {
                "issue_number": issue_number,
                "title": issue.get("title"),
                "reason": result["rejection_reason"],
                "errors": result["verification_errors"],
            }

            rejected.append(rejected_record)
            rejection_counts[result["rejection_reason"]] += 1

            print(f"REJECTED ({result['rejection_reason']})")

    save_jsonl(ACCEPTED_FILE, accepted)
    save_jsonl(REJECTED_FILE, rejected)

    total = len(issues)

    report = {
        "phase": "Phase 1B.3 - Linked PR Verification",
        "repository": f"{client.owner}/{client.repo}",
        "sample_size": total,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "acceptance_rate": (
            round(len(accepted) / total, 4)
            if total else 0
        ),
        "rejection_rate": (
            round(len(rejected) / total, 4)
            if total else 0
        ),
        "rejection_reasons": dict(rejection_counts),
        "total_verified_prs": sum(
            record["verified_pr_count"]
            for record in accepted
        ),
        "total_changed_files": sum(
            pr["changed_files_count"]
            for record in accepted
            for pr in record["verified_prs"]
        ),
        "completed_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "outputs": {
            "accepted": str(ACCEPTED_FILE.relative_to(ROOT_DIR)),
            "rejected": str(REJECTED_FILE.relative_to(ROOT_DIR)),
        },
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print("\n" + "=" * 70)
    print("PHASE 1B.3 - FINAL SUMMARY")
    print("=" * 70)

    print(f"Total sampled issues:       {total}")
    print(f"Accepted issues:            {len(accepted)}")
    print(f"Rejected issues:            {len(rejected)}")
    print(f"Acceptance rate:             {report['acceptance_rate']:.2%}")
    print(f"Verified merged PRs:        {report['total_verified_prs']}")
    print(f"Changed files retrieved:    {report['total_changed_files']}")

    print("\nREJECTION REASONS")

    for reason, count in rejection_counts.items():
        print(f"{reason:<40} {count}")

    print("\nOUTPUT FILES")
    print(ACCEPTED_FILE)
    print(REJECTED_FILE)
    print(REPORT_FILE)

    print("\nPhase 1B.3 completed.")


if __name__ == "__main__":
    main()
