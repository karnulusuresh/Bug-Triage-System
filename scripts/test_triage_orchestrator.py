
from unittest.mock import MagicMock, patch

from src.agents.triage_orchestrator import TriageOrchestrator


def test_complete_triage_pipeline():
    execution_order = []

    fake_issue = {
        "number": 1001,
        "title": "Terminal freezes when switching tabs",
        "body": "Terminal becomes unresponsive."
    }

    intake = {"result": "intake"}
    investigation = {"result": "investigation"}
    history = {"result": "history"}
    ownership = {"result": "ownership"}
    expected_report = {"result": "final_report"}

    with (
        patch("src.agents.triage_orchestrator.GitHubClient") as github_cls,
        patch("src.agents.triage_orchestrator.BugIntakeAgent") as intake_cls,
        patch("src.agents.triage_orchestrator.CodeInvestigationAgent") as investigation_cls,
        patch("src.agents.triage_orchestrator.HistoryRetrievalAgent") as history_cls,
        patch("src.agents.triage_orchestrator.OwnershipAgent") as ownership_cls,
        patch("src.agents.triage_orchestrator.ReportGenerationAgent") as report_cls,
    ):
        github = github_cls.return_value
        bug_agent = intake_cls.return_value
        investigation_agent = investigation_cls.return_value
        history_agent = history_cls.return_value
        ownership_agent = ownership_cls.return_value
        report_agent = report_cls.return_value

        github.get_issue.side_effect = lambda number: (
            execution_order.append("github") or fake_issue
        )
        bug_agent.analyze_issue.side_effect = lambda issue: (
            execution_order.append("intake") or intake
        )
        investigation_agent.run.side_effect = lambda number: (
            execution_order.append("investigation") or investigation
        )
        history_agent.run.side_effect = lambda **kwargs: (
            execution_order.append("history") or history
        )
        ownership_agent.route.side_effect = lambda **kwargs: (
            execution_order.append("ownership") or ownership
        )
        report_agent.generate.side_effect = lambda **kwargs: (
            execution_order.append("report") or expected_report
        )

        orchestrator = TriageOrchestrator()
        result = orchestrator.run(1001)

        assert result is expected_report
        assert execution_order == [
            "github",
            "intake",
            "investigation",
            "history",
            "ownership",
            "report",
        ]

        assert fake_issue["issue_number"] == 1001

        github.get_issue.assert_called_once_with(1001)
        bug_agent.analyze_issue.assert_called_once_with(fake_issue)
        investigation_agent.run.assert_called_once_with(1001)

        history_agent.run.assert_called_once_with(
            issue_number=1001,
            bug_intake=intake,
            investigation=investigation,
        )

        ownership_agent.route.assert_called_once_with(
            issue_number=1001,
            investigation=investigation,
            history=history,
        )

        report_agent.generate.assert_called_once_with(
            intake=intake,
            investigation=investigation,
            history=history,
            ownership=ownership,
        )

    print("PASSED: All five agents executed in the correct order.")
    print("PASSED: Agent outputs were passed to the correct next agents.")
    print("PASSED: Final report was returned successfully.")


def test_missing_github_issue():
    with (
        patch("src.agents.triage_orchestrator.GitHubClient") as github_cls,
        patch("src.agents.triage_orchestrator.BugIntakeAgent") as intake_cls,
        patch("src.agents.triage_orchestrator.CodeInvestigationAgent") as investigation_cls,
        patch("src.agents.triage_orchestrator.HistoryRetrievalAgent") as history_cls,
        patch("src.agents.triage_orchestrator.OwnershipAgent") as ownership_cls,
        patch("src.agents.triage_orchestrator.ReportGenerationAgent") as report_cls,
    ):
        github_cls.return_value.get_issue.return_value = None

        orchestrator = TriageOrchestrator()

        try:
            orchestrator.run(999999)
            raise AssertionError("Expected ValueError was not raised.")
        except ValueError as exc:
            assert "999999" in str(exc)

        intake_cls.return_value.analyze_issue.assert_not_called()
        investigation_cls.return_value.run.assert_not_called()
        history_cls.return_value.run.assert_not_called()
        ownership_cls.return_value.route.assert_not_called()
        report_cls.return_value.generate.assert_not_called()

    print("PASSED: Missing GitHub issue stops the pipeline.")


def main():
    print("\n========== ORCHESTRATOR REGRESSION TESTS ==========")

    test_complete_triage_pipeline()
    test_missing_github_issue()

    print("\n==============================================")
    print("ALL ORCHESTRATOR REGRESSION TESTS PASSED")
    print("==============================================")


if __name__ == "__main__":
    main()
