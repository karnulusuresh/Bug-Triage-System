
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR))

from src.ingestion.github_client import GitHubClient


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

PLAN_FILE = ROOT_DIR / "data/reports/phase1c_collection_window_plan.json"

OUTPUT_FILE = ROOT_DIR / "data/raw/historical_issue_candidates.jsonl"

REPORT_FILE = (
    ROOT_DIR / "data/reports/historical_candidate_collection_report.json"
)

CHECKPOINT_FILE = (
    ROOT_DIR / "data/reports/historical_collection_checkpoint.json"
)

SAMPLING_SEED = "vscode-bug-triage-phase1c-v1"

PER_PAGE = 100
MAX_SEARCH_RESULTS = 1000

# GitHub Search API has a separate, relatively restrictive
# rate limit. This delay helps avoid exhausting it.
REQUEST_DELAY_SECONDS = 2.1


# ---------------------------------------------------------
# FILE UTILITIES
# ---------------------------------------------------------

def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = path.with_suffix(path.suffix + ".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.flush()

    temporary_path.replace(path)


def load_existing_candidates() -> dict[int, dict]:
    """
    Load existing JSONL records.

    This also makes recovery possible if the program stops
    after writing records but before updating its checkpoint.
    """
    existing = {}

    if not OUTPUT_FILE.exists():
        return existing

    with OUTPUT_FILE.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
                issue_number = int(record["issue_number"])
                existing[issue_number] = record

            except (json.JSONDecodeError, KeyError, ValueError):
                print(
                    f"Warning: ignoring invalid JSONL record "
                    f"at line {line_number}"
                )

    return existing


def append_jsonl(records: list[dict]) -> None:
    if not records:
        return

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_FILE.open("a", encoding="utf-8") as file:
        for record in records:
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

        file.flush()


# ---------------------------------------------------------
# SAMPLING
# ---------------------------------------------------------

def stable_sampling_hash(issue_number: int) -> str:
    """
    Produce a reproducible hash for an issue.

    Smaller hashes receive priority during sampling.
    """
    value = f"{SAMPLING_SEED}:{issue_number}"

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


# ---------------------------------------------------------
# ISSUE VALIDATION AND NORMALIZATION
# ---------------------------------------------------------

def get_label_names(issue: dict) -> list[str]:
    labels = issue.get("labels", [])

    names = []

    for label in labels:
        if isinstance(label, dict):
            name = label.get("name")
        else:
            name = label

        if name:
            names.append(str(name))

    return sorted(set(names), key=str.lower)


def is_valid_candidate(issue: dict) -> bool:
    """
    Apply basic candidate filters.

    Linked merged PR verification and component validation
    are deliberately deferred to later phases.
    """
    if issue.get("pull_request"):
        return False

    if issue.get("state") != "closed":
        return False

    labels = {
        label.lower().strip()
        for label in get_label_names(issue)
    }

    if "bug" not in labels:
        return False

    if not issue.get("number"):
        return False

    if not issue.get("created_at"):
        return False

    return True


def normalize_issue(
    issue: dict,
    window_id: str,
    query: str,
) -> dict:

    user = issue.get("user") or {}
    milestone = issue.get("milestone") or {}

    return {
        "schema_version": "1.0",

        "source": "github_search_api",
        "repository": "microsoft/vscode",

        "window_id": window_id,
        "search_query": query,

        "issue_number": int(issue["number"]),
        "title": issue.get("title"),
        "body": issue.get("body"),

        "state": issue.get("state"),
        "state_reason": issue.get("state_reason"),

        "created_at": issue.get("created_at"),
        "updated_at": issue.get("updated_at"),
        "closed_at": issue.get("closed_at"),

        "author": user.get("login"),
        "author_association": issue.get("author_association"),

        "labels": get_label_names(issue),

        "html_url": issue.get("html_url"),

        "comments_count": issue.get("comments", 0),

        "milestone": {
            "number": milestone.get("number"),
            "title": milestone.get("title"),
        } if milestone else None,

        "assignees": sorted(
            assignee.get("login")
            for assignee in issue.get("assignees", [])
            if assignee.get("login")
        ),

        "locked": issue.get("locked", False),

        "sampling_hash": stable_sampling_hash(
            int(issue["number"])
        ),

        "collected_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# ---------------------------------------------------------
# GITHUB SEARCH
# ---------------------------------------------------------

def fetch_window_candidates(
    client: GitHubClient,
    base_query: str,
    window: dict,
) -> tuple[list[dict], dict]:

    start_date = window["start_date"]
    end_date = window["end_date"]

    query = (
        f"{base_query} "
        f"created:{start_date}..{end_date}"
    )

    all_issues = []
    total_count = None
    incomplete_results = False

    page = 1

    while True:

        params = {
            "q": query,
            "per_page": PER_PAGE,
            "page": page,
            "sort": "created",
            "order": "asc",
        }

        response = client._request(
            "GET",
            client._build_rest_url("search/issues"),
            params=params,
        )

        result = response.json()

        if total_count is None:
            total_count = result.get("total_count", 0)
            incomplete_results = result.get(
                "incomplete_results", False
            )

            if incomplete_results:
                raise RuntimeError(
                    f"GitHub returned incomplete search results "
                    f"for {start_date} to {end_date}"
                )

            if total_count > MAX_SEARCH_RESULTS:
                raise RuntimeError(
                    f"Window contains {total_count} results, "
                    f"exceeding the Search API limit. "
                    f"Secondary partitioning is required."
                )

        issues = result.get("items", [])

        all_issues.extend(issues)

        print(
            f"    Page {page}: "
            f"{len(issues)} issues retrieved"
        )

        if len(all_issues) >= total_count:
            break

        if not issues:
            break

        page += 1

        time.sleep(REQUEST_DELAY_SECONDS)

    # Deduplicate results within this window.
    unique_issues = {}

    for issue in all_issues:
        if issue.get("number") is not None:
            unique_issues[int(issue["number"])] = issue

    metadata = {
        "query": query,
        "reported_total": total_count,
        "retrieved_count": len(all_issues),
        "unique_count": len(unique_issues),
        "incomplete_results": incomplete_results,
        "reported_count_matches_plan": (
            total_count == window["matching_issues"]
        ),
    }

    return list(unique_issues.values()), metadata


# ---------------------------------------------------------
# CHECKPOINT MANAGEMENT
# ---------------------------------------------------------

def initialize_checkpoint(plan_hash: str) -> dict:

    if CHECKPOINT_FILE.exists():
        checkpoint = read_json(CHECKPOINT_FILE)

        if checkpoint.get("plan_sha256") != plan_hash:
            raise RuntimeError(
                "The collection plan has changed since the "
                "checkpoint was created. Do not resume with "
                "a different plan."
            )

        return checkpoint

    if OUTPUT_FILE.exists():
        raise RuntimeError(
            "Candidate output already exists but no checkpoint "
            "was found. Back up or rename the existing output "
            "before starting a new collection."
        )

    return {
        "plan_sha256": plan_hash,
        "sampling_seed": SAMPLING_SEED,
        "completed_windows": [],
        "window_stats": {},
        "errors": [],
        "started_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# ---------------------------------------------------------
# MAIN COLLECTION PROCESS
# ---------------------------------------------------------

def main():

    print("=" * 65)
    print("PHASE 1C.1 - HISTORICAL CANDIDATE COLLECTION")
    print("=" * 65)

    plan = read_json(PLAN_FILE)

    base_query = plan["search_criteria"]
    windows = plan["windows"]

    candidate_target = plan["initial_candidate_target"]

    quota_sum = sum(
        int(window["candidate_quota"])
        for window in windows
    )

    print(f"Repository: microsoft/vscode")
    print(f"Date windows: {len(windows)}")
    print(f"Candidate target: {candidate_target}")
    print(f"Total allocated quota: {quota_sum}")

    # -----------------------------------------------------
    # Validate collection plan
    # -----------------------------------------------------

    if quota_sum != candidate_target:
        raise ValueError(
            f"Quota mismatch: expected {candidate_target}, "
            f"but window quotas sum to {quota_sum}"
        )

    for index, window in enumerate(windows):

        if window.get("incomplete_results"):
            raise ValueError(
                f"Window {index + 1} has incomplete planning results"
            )

        if window.get("requires_secondary_partition"):
            raise ValueError(
                f"Window {index + 1} requires secondary partitioning"
            )

        if window["matching_issues"] > MAX_SEARCH_RESULTS:
            raise ValueError(
                f"Window {index + 1} exceeds Search API limit"
            )

    # Fingerprint the exact plan to prevent accidental
    # resumption against a changed plan.
    plan_content = json.dumps(
        plan,
        sort_keys=True,
        ensure_ascii=False,
    )

    plan_hash = hashlib.sha256(
        plan_content.encode("utf-8")
    ).hexdigest()

    checkpoint = initialize_checkpoint(plan_hash)

    completed_windows = set(
        checkpoint["completed_windows"]
    )

    existing_candidates = load_existing_candidates()

    print(
        f"\nExisting candidate records: "
        f"{len(existing_candidates)}"
    )

    print(
        f"Completed windows: "
        f"{len(completed_windows)}/{len(windows)}"
    )

    client = GitHubClient()

    # -----------------------------------------------------
    # Process each date window
    # -----------------------------------------------------

    for index, window in enumerate(windows):

        window_id = f"WINDOW_{index + 1:03d}"

        if window_id in completed_windows:
            print(f"\nSkipping completed {window_id}")
            continue

        print("\n" + "-" * 65)
        print(
            f"{window_id} "
            f"({window['start_date']} to {window['end_date']})"
        )
        print(
            f"Matching issues: {window['matching_issues']} | "
            f"Quota: {window['candidate_quota']}"
        )

        try:

            issues, search_metadata = fetch_window_candidates(
                client,
                base_query,
                window,
            )

            eligible = [
                issue
                for issue in issues
                if is_valid_candidate(issue)
            ]

            # Stable hash ranking, independent of API page order.
            eligible.sort(
                key=lambda issue: stable_sampling_hash(
                    int(issue["number"])
                )
            )

            quota = int(window["candidate_quota"])

            selected_count = 0
            new_records = []

            for issue in eligible:

                issue_number = int(issue["number"])

                # A previously saved record from this window
                # already counts toward its quota.
                if issue_number in existing_candidates:

                    previous = existing_candidates[issue_number]

                    if previous.get("window_id") == window_id:
                        selected_count += 1

                    # Never select an issue twice across windows.
                    continue

                if selected_count >= quota:
                    break

                record = normalize_issue(
                    issue,
                    window_id,
                    search_metadata["query"],
                )

                new_records.append(record)

                existing_candidates[issue_number] = record

                selected_count += 1

            # Persist selected records before marking the
            # window completed. This supports recovery after
            # interruption.
            append_jsonl(new_records)

            shortfall = max(0, quota - selected_count)

            window_stats = {
                "window_id": window_id,
                "start_date": window["start_date"],
                "end_date": window["end_date"],

                "planned_matching_issues": window["matching_issues"],
                "reported_matching_issues": search_metadata["reported_total"],

                "retrieved_issues": search_metadata["retrieved_count"],
                "unique_issues": search_metadata["unique_count"],

                "eligible_issues": len(eligible),

                "candidate_quota": quota,
                "selected_candidates": selected_count,
                "new_records_written": len(new_records),

                "quota_shortfall": shortfall,

                "reported_count_matches_plan": (
                    search_metadata["reported_count_matches_plan"]
                ),

                "completed_at_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            checkpoint["window_stats"][window_id] = window_stats

            checkpoint["completed_windows"].append(window_id)

            # Save checkpoint atomically after every window.
            write_json_atomic(CHECKPOINT_FILE, checkpoint)

            print(
                f"Eligible: {len(eligible)} | "
                f"Selected: {selected_count}/{quota} | "
                f"New records: {len(new_records)}"
            )

            if shortfall:
                print(
                    f"Warning: quota shortfall of {shortfall}"
                )

        except Exception as error:

            error_record = {
                "window_id": window_id,
                "start_date": window["start_date"],
                "end_date": window["end_date"],
                "error_type": type(error).__name__,
                "error": str(error),
                "failed_at_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            checkpoint["errors"].append(error_record)

            # Do not mark failed windows as completed.
            # A subsequent run will retry them.
            write_json_atomic(CHECKPOINT_FILE, checkpoint)

            print(f"ERROR in {window_id}: {error}")
            print("This window will be retried on the next run.")

    # -----------------------------------------------------
    # Final report
    # -----------------------------------------------------

    final_candidates = load_existing_candidates()

    completed_count = len(checkpoint["completed_windows"])
    failed_count = len(windows) - completed_count

    selected_total = sum(
        stats["selected_candidates"]
        for stats in checkpoint["window_stats"].values()
    )

    shortfall_total = sum(
        stats["quota_shortfall"]
        for stats in checkpoint["window_stats"].values()
    )

    report = {
        "phase": "1C.1",
        "repository": "microsoft/vscode",

        "base_search_query": base_query,

        "sampling_strategy": (
            "Proportional allocation across adaptive "
            "created-date windows, followed by deterministic "
            "SHA-256 hash ranking within each window."
        ),

        "sampling_seed": SAMPLING_SEED,
        "plan_sha256": plan_hash,

        "planned_candidate_target": candidate_target,
        "total_window_count": len(windows),

        "completed_windows": completed_count,
        "incomplete_windows": failed_count,

        "selected_candidates_by_window": selected_total,
        "candidate_records_in_output": len(final_candidates),

        "total_quota_shortfall": shortfall_total,

        "window_statistics": checkpoint["window_stats"],
        "errors": checkpoint["errors"],

        "completed_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
    }

    write_json_atomic(REPORT_FILE, report)

    print("\n" + "=" * 65)
    print("PHASE 1C.1 - COLLECTION SUMMARY")
    print("=" * 65)

    print(f"Planned target: {candidate_target}")
    print(f"Candidate records: {len(final_candidates)}")
    print(f"Selected across completed windows: {selected_total}")
    print(f"Completed windows: {completed_count}/{len(windows)}")
    print(f"Incomplete windows: {failed_count}")
    print(f"Quota shortfall: {shortfall_total}")

    print("\nOutput files:")
    print(f"Candidates: {OUTPUT_FILE}")
    print(f"Report: {REPORT_FILE}")
    print(f"Checkpoint: {CHECKPOINT_FILE}")

    if failed_count:
        print(
            "\nCollection is incomplete. "
            "Run the script again to retry failed windows."
        )
        sys.exit(1)

    print("\nCandidate collection completed successfully.")


if __name__ == "__main__":
    main()
