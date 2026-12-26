import json

from src.agents.history_retrieval_agent import (
    HistoryRetrievalAgent,
)


def main():

    bug_intake = {
        "summary": "All of the Explorer is selected",
        "category": "UI",
        "component": "tree_view",
        "symptoms": [
            "Entire Explorer appears selected",
            "Unexpected selection state",
        ],
        "keywords": [
            "explorer",
            "selection",
            "tree view",
            "drag and drop",
        ],
    }

    investigation = {
        "summary": (
            "Explorer appears fully selected; "
            "likely related to tree view drag handling."
        ),
        "likely_affected_area": "Tree view drag-and-drop handling",
        "findings": [
            "A DRAG_LEAVE event receives special handling.",
            "The patch modifies tree view event handling.",
        ],
    }

    agent = HistoryRetrievalAgent()

    print("\n========== HISTORY RETRIEVAL ==========\n")

    result = agent.run(
        issue_number=2367,
        bug_intake=bug_intake,
        investigation=investigation,
        top_k=5,
    )

    print(
        json.dumps(
            result.model_dump(),
            indent=4,
        )
    )

    print("\n========== RETRIEVAL SUMMARY ==========")

    print(f"Current issue: #{result.issue_number}")
    print(f"Matches: {len(result.matches)}")

    for match in result.matches:
        print(
            f"\nRank: {match.rank}"
            f"\nIssue: #{match.issue_number}"
            f"\nTitle: {match.title}"
            f"\nSimilarity: {match.similarity_score:.4f}"
            f"\nVerified PRs: {len(match.verified_prs)}"
        )

    print(f"\nReview required: {result.review_required}")


if __name__ == "__main__":
    main()