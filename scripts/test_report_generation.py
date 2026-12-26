
import json

from src.agents.report_generation_agent import ReportGenerationAgent
from src.models.triage import BugIntakeResult
from src.models.investigation import CodeInvestigationResult
from src.models.history import HistoryRetrievalResult
from src.models.ownership import OwnershipResult


def main():

    # 1. Bug Intake output
    intake = BugIntakeResult(
        issue_number=123456,
        summary="Terminal freezes when switching sessions.",
        category="UI/Performance",
        component="unknown",
        severity="high",
        symptoms=["Terminal UI freezes"],
        error_messages=[],
        keywords=["terminal", "freeze", "sessions"],
        missing_information=[],
        confidence=0.85,
        review_required=True,
        review_reason="Unmapped component candidate: terminal"
    )

    # 2. Code Investigation output
    investigation = CodeInvestigationResult(
        issue_number=123456,
        summary="Possible terminal session switching issue.",
        likely_affected_area="Terminal",
        suspected_files=[
            {
                "path": "src/vs/workbench/contrib/terminal/browser/terminalTabs.ts",
                "reason": "Possible tab switching issue."
            }
        ],
        findings=["Terminal tab handling may be involved."],
        hypotheses=["Session state may not update correctly."],
        confidence=0.65,
        review_required=True,
        review_reason="Limited source evidence."
    )

    # 3. History Retrieval output
    history = HistoryRetrievalResult(
        issue_number=123456,
        search_query="terminal freezes when switching sessions",
        matches=[],
        confidence=0.0,
        review_required=True,
        review_reason="No sufficiently relevant historical matches."
    )

    # 4. Ownership output
    ownership = OwnershipResult(
        issue_number=123456,
        suggested_team="Terminal Team",
        team_key="terminal",
        matched_files=[
            "src/vs/workbench/contrib/terminal/browser/terminalTabs.ts"
        ],
        evidence=[
            "File matched the Terminal Team ownership path."
        ],
        confidence=1.0,
        review_required=True,
        review_reason="Provisional ownership mapping."
    )

    # Generate final report
    agent = ReportGenerationAgent()

    report = agent.generate(
        intake=intake,
        investigation=investigation,
        history=history,
        ownership=ownership
    )

    print("\n========== FINAL TRIAGE REPORT ==========\n")

    print(json.dumps(
        report.model_dump(),
        indent=4
    ))


if __name__ == "__main__":
    main()
