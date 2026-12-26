import json

from src.agents.bug_intake_agent import BugIntakeAgent


def main():

    issue = {
        "issue_number": 123456,
        "title": "Terminal freezes when opening multiple sessions",
        "body": """
        When opening multiple terminal sessions in VS Code,
        the terminal UI occasionally freezes.

        The issue occurs after switching between terminal tabs.
        Restarting VS Code temporarily resolves the problem.
        """,
        "labels": ["bug", "terminal"]
    }

    agent = BugIntakeAgent()

    result = agent.analyze_issue(issue)

    print("\n========== BUG INTAKE RESULT ==========\n")

    print(
        json.dumps(
            result.model_dump(),
            indent=4
        )
    )


if __name__ == "__main__":
    main()