
from src.ingestion.github_client import GitHubClient

from src.agents.bug_intake_agent import BugIntakeAgent
from src.agents.code_investigation_agent import CodeInvestigationAgent
from src.agents.history_retrieval_agent import HistoryRetrievalAgent
from src.agents.ownership_agent import OwnershipAgent
from src.agents.report_generation_agent import ReportGenerationAgent


class TriageOrchestrator:

    def __init__(self):
        self.github_client = GitHubClient()

        self.bug_intake_agent = BugIntakeAgent()
        self.code_investigation_agent = CodeInvestigationAgent(
            github_client=self.github_client
        )
        self.history_retrieval_agent = HistoryRetrievalAgent()
        self.ownership_agent = OwnershipAgent()
        self.report_generation_agent = ReportGenerationAgent()

    def run(self, issue_number):

        print(f"\nStarting triage for issue #{issue_number}")

        # 1. Fetch GitHub issue
        print("\n[1/5] Fetching GitHub issue...")

        issue = self.github_client.get_issue(issue_number)

        if not issue:
            raise ValueError(
            f"GitHub issue #{issue_number} not found."
            )

        # Normalize GitHub API response for Bug Intake Agent
        issue["issue_number"] = issue.get("number", issue_number)

        # 2. Bug Intake
        print("\n[2/5] Running Bug Intake Agent...")

        intake = self.bug_intake_agent.analyze_issue(issue)

        # 3. Code Investigation
        print("\n[3/5] Running Code Investigation Agent...")

        investigation = self.code_investigation_agent.run(
            issue_number
        )

        # 4. History Retrieval
        print("\n[4/5] Running History Retrieval Agent...")

        history = self.history_retrieval_agent.run(
            issue_number=issue_number,
            bug_intake=intake,
            investigation=investigation
        )

        # 5. Ownership
        print("\n[5/5] Running Ownership Agent...")

        ownership = self.ownership_agent.route(
            issue_number=issue_number,
            investigation=investigation,
            history=history
        )

        # Generate final report
        print("\nGenerating final triage report...")

        report = self.report_generation_agent.generate(
            intake=intake,
            investigation=investigation,
            history=history,
            ownership=ownership
        )

        print("\nTriage completed successfully.")

        return report
