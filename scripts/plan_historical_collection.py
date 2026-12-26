
import json
import os
import sys
import time

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

load_dotenv(ROOT_DIR / ".env")

from src.ingestion.github_client import GitHubClient


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

OWNER = os.getenv("GITHUB_OWNER", "microsoft")
REPO = os.getenv("GITHUB_REPO", "vscode")

INITIAL_CANDIDATE_TARGET = 4000

# Keep below GitHub Search API's 1,000-result ceiling.
MAX_RESULTS_PER_WINDOW = 900

# Authenticated GitHub Search API has a separate rate limit.
REQUEST_DELAY_SECONDS = 2.1

OUTPUT_FILE = (
    ROOT_DIR
    / "data"
    / "reports"
    / "phase1c_collection_window_plan.json"
)


# ---------------------------------------------------------
# GITHUB API HELPERS
# ---------------------------------------------------------

client = GitHubClient()


def github_get(endpoint, params=None):
    response = client._request(
        "GET",
        client._build_rest_url(endpoint),
        params=params
    )

    return response.json()


def get_repository_metadata():
    endpoint = f"repos/{OWNER}/{REPO}"
    return github_get(endpoint)


def count_matching_issues(start_date, end_date):
    query = (
        f"repo:{OWNER}/{REPO} "
        f"is:issue "
        f"is:closed "
        f"label:bug "
        f"created:{start_date.isoformat()}..{end_date.isoformat()}"
    )

    params = {
        "q": query,
        "per_page": 1,
        "page": 1
    }

    time.sleep(REQUEST_DELAY_SECONDS)

    result = github_get("search/issues", params)

    return {
        "query": query,
        "total_count": result.get("total_count", 0),
        "incomplete_results": result.get(
            "incomplete_results", False
        )
    }


# ---------------------------------------------------------
# ADAPTIVE DATE PARTITIONING
# ---------------------------------------------------------

def split_date_window(start_date, end_date):
    midpoint = start_date + (
        end_date - start_date
    ) // 2

    left_end = midpoint
    right_start = midpoint + timedelta(days=1)

    return (
        (start_date, left_end),
        (right_start, end_date)
    )


def build_date_windows(start_date, end_date):
    pending = [(start_date, end_date)]
    final_windows = []
    request_count = 0

    while pending:

        current_start, current_end = pending.pop()

        print(
            f"Checking {current_start} to {current_end}",
            flush=True
        )

        result = count_matching_issues(
            current_start,
            current_end
        )

        request_count += 1

        total = result["total_count"]
        incomplete = result["incomplete_results"]

        # Split large or potentially incomplete windows.
        needs_split = (
            total >= MAX_RESULTS_PER_WINDOW
            or incomplete
        )

        if needs_split and current_start < current_end:

            left, right = split_date_window(
                current_start,
                current_end
            )

            pending.append(right)
            pending.append(left)

            continue

        final_windows.append({
            "start_date": current_start.isoformat(),
            "end_date": current_end.isoformat(),
            "matching_issues": total,
            "incomplete_results": incomplete,
            "requires_secondary_partition": (
                total >= MAX_RESULTS_PER_WINDOW
                or incomplete
            ),
            "candidate_quota": 0
        })

    final_windows.sort(
        key=lambda item: item["start_date"]
    )

    return final_windows, request_count


# ---------------------------------------------------------
# PROPORTIONAL CANDIDATE ALLOCATION
# ---------------------------------------------------------

def allocate_candidate_quotas(windows, target):
    total_issues = sum(
        window["matching_issues"]
        for window in windows
    )

    if total_issues == 0:
        raise ValueError(
            "No matching issues found in repository history."
        )

    actual_target = min(target, total_issues)

    allocations = []

    for index, window in enumerate(windows):

        count = window["matching_issues"]

        exact_quota = (
            actual_target * count / total_issues
        )

        base_quota = int(exact_quota)

        allocations.append({
            "index": index,
            "quota": min(base_quota, count),
            "remainder": exact_quota - base_quota
        })

    allocated = sum(
        item["quota"]
        for item in allocations
    )

    # Distribute remaining candidates using largest remainders.
    allocations.sort(
        key=lambda item: item["remainder"],
        reverse=True
    )

    while allocated < actual_target:

        allocation_progress = False

        for item in allocations:

            window = windows[item["index"]]

            if item["quota"] >= window["matching_issues"]:
                continue

            item["quota"] += 1
            allocated += 1
            allocation_progress = True

            if allocated == actual_target:
                break

        if not allocation_progress:
            break

    for item in allocations:
        windows[item["index"]]["candidate_quota"] = (
            item["quota"]
        )

    return {
        "matching_issue_count": total_issues,
        "requested_candidate_target": target,
        "allocated_candidate_target": allocated
    }


# ---------------------------------------------------------
# MAIN
# ---------------------------------------------------------

def main():

    print("=" * 70)
    print("PHASE 1C - HISTORICAL COLLECTION WINDOW PLANNING")
    print("=" * 70)

    print(f"\nRepository: {OWNER}/{REPO}")

    repository = get_repository_metadata()

    created_at = datetime.fromisoformat(
        repository["created_at"].replace("Z", "+00:00")
    )

    start_date = created_at.date()
    end_date = datetime.now(timezone.utc).date()

    print(f"Repository created: {start_date}")
    print(f"Collection through: {end_date}")

    print("\nBuilding adaptive date windows...")

    windows, request_count = build_date_windows(
        start_date,
        end_date
    )

    allocation = allocate_candidate_quotas(
        windows,
        INITIAL_CANDIDATE_TARGET
    )

    unresolved_windows = [
        window
        for window in windows
        if window["requires_secondary_partition"]
    ]

    report = {
        "phase": "1C",
        "repository": f"{OWNER}/{REPO}",
        "planning_date_utc": end_date.isoformat(),
        "repository_created_at": repository["created_at"],
        "search_criteria": (
            f"repo:{OWNER}/{REPO} "
            "is:issue is:closed label:bug"
        ),
        "sampling_strategy": (
            "Proportional allocation across adaptive "
            "created-date windows"
        ),
        "initial_candidate_target": INITIAL_CANDIDATE_TARGET,
        "max_results_per_window": MAX_RESULTS_PER_WINDOW,
        "search_requests": request_count,
        "allocation": allocation,
        "window_count": len(windows),
        "unresolved_window_count": len(unresolved_windows),
        "windows": windows
    }

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\n" + "=" * 70)
    print("PHASE 1C - PLANNING SUMMARY")
    print("=" * 70)

    print(f"Total matching issues: {allocation['matching_issue_count']}")
    print(f"Date windows: {len(windows)}")
    print(f"Search API requests: {request_count}")

    print(
        "Candidate target allocated: "
        f"{allocation['allocated_candidate_target']}"
    )

    print(
        f"Unresolved windows: {len(unresolved_windows)}"
    )

    print("\nDATE WINDOW ALLOCATION")
    print("-" * 70)

    for window in windows:

        print(
            f"{window['start_date']} to "
            f"{window['end_date']} | "
            f"Issues: {window['matching_issues']:>5} | "
            f"Quota: {window['candidate_quota']:>4}"
        )

    print("\nREPORT SAVED")
    print(OUTPUT_FILE)

    print("\nPhase 1C planning completed.")


if __name__ == "__main__":
    main()
