
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from src.ingestion.github_client import GitHubClient


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

INPUT_FILE = ROOT_DIR / "data/raw/historical_issue_candidates.jsonl"

ACCEPTED_FILE = (
    ROOT_DIR / "data/processed/historical_issues_with_verified_prs.jsonl"
)

REJECTED_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_rejections.jsonl"
)

ERROR_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_errors.jsonl"
)

CHECKPOINT_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_checkpoint.json"
)

REPORT_FILE = (
    ROOT_DIR / "data/reports/historical_pr_verification_report.json"
)

REQUEST_DELAY_SECONDS = 0.2
PROGRESS_INTERVAL = 25

# ---------------------------------------------------------
# UTILITIES
# ---------------------------------------------------------

def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.flush()

    temporary_path.replace(path)


def read_jsonl(path):
    records = []

    if not path.exists():
        return records

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSONL at {path}, line {line_number}: {error}"
                )

    return records


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
        file.flush()


def load_checkpoint():
    if CHECKPOINT_FILE.exists():
        return load_json(CHECKPOINT_FILE)

    return {
        "processed_issue_numbers": [],
        "started_at_utc": utc_now(),
        "last_updated_at_utc": utc_now(),
    }


# ---------------------------------------------------------
# PR VERIFICATION
# ---------------------------------------------------------


def verify_issue_prs(client, issue_number, pr_cache):
    """
    Verify closing PR relationships using GraphQL and REST.

    Supports linked PRs belonging to repositories other than
    the configured microsoft/vscode repository.

    Returns:
        verified_prs: list
        rejection_reason: str or None
        api_errors: list
    """

    verified_prs = []
    api_errors = []

    try:
        closing_prs = client.get_issue_closing_prs(issue_number)

    except Exception as error:
        return [], None, [{
            "stage": "closing_pr_lookup",
            "error_type": type(error).__name__,
            "error": str(error),
        }]

    if not closing_prs:
        return [], "no_verified_closing_pr", []

    seen_prs = set()

    for pr_reference in closing_prs:

        pr_number = pr_reference.get("number")
        pr_url = pr_reference.get("url")

        if not pr_number or not pr_url:
            continue

        # Extract owner and repository from the PR URL.
        parsed_url = urlparse(pr_url)
        path_parts = parsed_url.path.strip("/").split("/")

        if (
            parsed_url.hostname != "github.com"
            or len(path_parts) != 4
            or path_parts[2] != "pull"
        ):
            continue

        pr_owner = path_parts[0]
        pr_repo = path_parts[1]

        try:
            pr_number = int(pr_number)

            # Use the full repository identity for deduplication.
            cache_key = (pr_owner, pr_repo, pr_number)

            if cache_key in seen_prs:
                continue

            seen_prs.add(cache_key)

            # Reuse previously verified PR information.
            if cache_key in pr_cache:
                cached = pr_cache[cache_key]

                if cached.get("verified"):
                    verified_prs.append(cached["data"])

                continue

            # Fetch PR from its actual repository.
            pr = client.get_pull_request(
                pr_number,
                owner=pr_owner,
                repo=pr_repo,
            )

            merged = (
                pr.get("merged") is True
                or pr.get("merged_at") is not None
            )

            if pr.get("state") != "closed" or not merged:
                pr_cache[cache_key] = {
                    "verified": False,
                    "reason": "not_closed_and_merged",
                }
                continue

            # Fetch changed files from the same repository.
            files = client.get_pull_files(
                pr_number,
                owner=pr_owner,
                repo=pr_repo,
            )

            changed_files = []

            for file in files:
                filename = file.get("filename")

                if not filename:
                    continue

                changed_files.append({
                    "filename": filename,
                    "status": file.get("status"),
                    "additions": file.get("additions", 0),
                    "deletions": file.get("deletions", 0),
                    "changes": file.get("changes", 0),
                })

            if not changed_files:
                pr_cache[cache_key] = {
                    "verified": False,
                    "reason": "no_retrievable_changed_files",
                }
                continue

            verified_pr = {
                "number": pr_number,
                "owner": pr_owner,
                "repository": pr_repo,
                "title": pr.get("title"),
                "html_url": pr.get("html_url") or pr_url,
                "merged_at": pr.get("merged_at"),
                "base_branch": (
                    pr.get("base") or {}
                ).get("ref"),
                "head_branch": (
                    pr.get("head") or {}
                ).get("ref"),
                "changed_files_count": len(changed_files),
                "changed_files": changed_files,
            }

            pr_cache[cache_key] = {
                "verified": True,
                "data": verified_pr,
            }

            verified_prs.append(verified_pr)

        except Exception as error:
            api_errors.append({
                "stage": "pull_request_verification",
                "pr_number": pr_number,
                "pr_url": pr_url,
                "pr_repository": f"{pr_owner}/{pr_repo}",
                "error_type": type(error).__name__,
                "error": str(error),
            })

    if verified_prs:
        return verified_prs, None, api_errors

    # API failures must remain retryable, not become rejections.
    if api_errors:
        return [], None, api_errors

    return [], "no_usable_merged_pr_with_changed_files", []


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main():

    print("=" * 65)
    print("PHASE 1C.2 - VERIFIED LINKED MERGED PR COLLECTION")
    print("=" * 65)

    candidates = read_jsonl(INPUT_FILE)

    accepted = read_jsonl(ACCEPTED_FILE)
    rejected = read_jsonl(REJECTED_FILE)

    checkpoint = load_checkpoint()

    # Recover processed IDs from persisted output files.
    # This prevents duplicate records after interruption.
    processed = set(
        int(number)
        for number in checkpoint.get("processed_issue_numbers", [])
    )

    processed.update(
        int(record["issue_number"])
        for record in accepted + rejected
    )

    pr_cache = {}

    client = GitHubClient()

    total = len(candidates)

    accepted_count = len(accepted)
    rejected_count = len(rejected)
    error_count = 0

    print(f"Candidate issues: {total}")
    print(f"Previously accepted: {accepted_count}")
    print(f"Previously rejected: {rejected_count}")
    print(f"Already processed: {len(processed)}")

    for index, candidate in enumerate(candidates, start=1):

        issue_number = int(candidate["issue_number"])

        if issue_number in processed:
            continue

        try:

            verified_prs, rejection_reason, api_errors = (
                verify_issue_prs(
                    client,
                    issue_number,
                    pr_cache,
                )
            )

            if verified_prs:

                accepted_record = {
                    **candidate,
                    "verified_prs": verified_prs,
                    "verified_pr_count": len(verified_prs),
                    "verified_at": utc_now(),
                }

                append_jsonl(
                    ACCEPTED_FILE,
                    accepted_record,
                )

                accepted_count += 1

                # Partial PR errors are retained for audit.
                for error in api_errors:
                    append_jsonl(
                        ERROR_FILE,
                        {
                            "issue_number": issue_number,
                            **error,
                            "recorded_at_utc": utc_now(),
                            "retryable": True,
                        },
                    )
                    error_count += 1

                processed.add(issue_number)

            elif api_errors:

                # Do not mark API failures as processed.
                # They will be retried on the next execution.
                for error in api_errors:
                    append_jsonl(
                        ERROR_FILE,
                        {
                            "issue_number": issue_number,
                            **error,
                            "recorded_at_utc": utc_now(),
                            "retryable": True,
                        },
                    )
                    error_count += 1

            else:

                rejected_record = {
                    "issue_number": issue_number,
                    "repository": candidate["repository"],
                    "title": candidate["title"],
                    "html_url": candidate["html_url"],
                    "created_at": candidate["created_at"],
                    "labels": candidate["labels"],
                    "window_id": candidate["window_id"],
                    "rejection_reason": rejection_reason,
                    "checked_at_utc": utc_now(),
                }

                append_jsonl(
                    REJECTED_FILE,
                    rejected_record,
                )

                rejected_count += 1
                processed.add(issue_number)

            # Persist checkpoint after every issue.
            checkpoint["processed_issue_numbers"] = sorted(processed)
            checkpoint["last_updated_at_utc"] = utc_now()

            write_json_atomic(
                CHECKPOINT_FILE,
                checkpoint,
            )

        except Exception as error:

            append_jsonl(
                ERROR_FILE,
                {
                    "issue_number": issue_number,
                    "stage": "issue_processing",
                    "error_type": type(error).__name__,
                    "error": str(error),
                    "recorded_at_utc": utc_now(),
                    "retryable": True,
                },
            )

            error_count += 1

        if index % PROGRESS_INTERVAL == 0 or index == total:

            print(
                f"Progress: {index}/{total} | "
                f"Accepted: {accepted_count} | "
                f"Rejected: {rejected_count} | "
                f"Errors: {error_count}"
            )

        time.sleep(REQUEST_DELAY_SECONDS)

    # -----------------------------------------------------
    # FINAL REPORT
    # -----------------------------------------------------

    final_accepted = read_jsonl(ACCEPTED_FILE)
    final_rejected = read_jsonl(REJECTED_FILE)
    final_errors = read_jsonl(ERROR_FILE)

    accepted_ids = [
        int(record["issue_number"])
        for record in final_accepted
    ]

    rejected_ids = [
        int(record["issue_number"])
        for record in final_rejected
    ]

    all_candidate_ids = {
        int(record["issue_number"])
        for record in candidates
    }

    classified_ids = set(accepted_ids) | set(rejected_ids)

    unprocessed_ids = sorted(
        all_candidate_ids - classified_ids
    )

    total_verified_prs = sum(
        record["verified_pr_count"]
        for record in final_accepted
    )

    total_changed_files = sum(
        pr["changed_files_count"]
        for record in final_accepted
        for pr in record["verified_prs"]
    )

    report = {
        "phase": "1C.2",
        "repository": "microsoft/vscode",

        "candidate_count": total,

        "accepted_issue_count": len(final_accepted),
        "rejected_issue_count": len(final_rejected),

        "verified_pr_count": total_verified_prs,
        "changed_file_count": total_changed_files,

        "api_error_event_count": len(final_errors),

        "processed_issue_count": len(processed),
        "unprocessed_issue_count": len(unprocessed_ids),
        "unprocessed_issue_numbers": unprocessed_ids,

        "acceptance_rate": (
            round(len(final_accepted) / total * 100, 2)
            if total else 0
        ),

        "rejection_reasons": {},

        "completed_at_utc": utc_now(),
    }

    from collections import Counter

    report["rejection_reasons"] = dict(
        Counter(
            record["rejection_reason"]
            for record in final_rejected
        )
    )

    write_json_atomic(REPORT_FILE, report)

    print("\n" + "=" * 65)
    print("PHASE 1C.2 - FINAL SUMMARY")
    print("=" * 65)

    print(f"Candidate issues: {total}")
    print(f"Accepted issues: {len(final_accepted)}")
    print(f"Rejected issues: {len(final_rejected)}")
    print(f"Verified merged PRs: {total_verified_prs}")
    print(f"Changed files: {total_changed_files}")
    print(f"Retryable errors: {len(final_errors)}")
    print(f"Unprocessed issues: {len(unprocessed_ids)}")
    print(f"Acceptance rate: {report['acceptance_rate']}%")

    print("\nOutput files:")
    print(ACCEPTED_FILE)
    print(REJECTED_FILE)
    print(ERROR_FILE)
    print(CHECKPOINT_FILE)
    print(REPORT_FILE)

    
    if unprocessed_ids:
        print(
            f"\nCollection incomplete: {len(unprocessed_ids)} "
            "issues remain unprocessed. Run again to retry them."
        )
        sys.exit(1)

    print("\nPR verification completed successfully.")



if __name__ == "__main__":
    main()
