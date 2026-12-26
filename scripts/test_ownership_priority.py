
from types import SimpleNamespace

from src.agents.ownership_agent import OwnershipAgent


def make_investigation(paths):
    return {
        "suspected_files": [
            {"path": path}
            for path in paths
        ]
    }


def make_history(paths):
    return {
        "matches": [
            {
                "issue_number": 10001,
                "verified_prs": [
                    {
                        "repository": "microsoft/vscode",
                        "changed_files": [
                            {"filename": path}
                            for path in paths
                        ]
                    }
                ]
            }
        ]
    }


def test_direct_investigation_priority(agent):
    print("\nTEST 1: Direct investigation priority")

    investigation = make_investigation([
        "src/vs/base/parts/tree/browser/treeView.ts"
    ])

    # Historical evidence points to a different team.
    history = make_history([
        "src/vs/workbench/browser/parts/views/treeView.ts"
    ])

    result = agent.route(1001, investigation, history)

    assert result.team_key == "platform", (
        f"Expected platform, got {result.team_key}"
    )
    assert result.confidence == 1.0
    assert result.review_required is True

    print("PASSED: Platform Team selected using investigation evidence.")


def test_conflicting_investigation(agent):
    print("\nTEST 2: Conflicting investigation evidence")

    investigation = make_investigation([
        "src/vs/base/parts/tree/browser/treeView.ts",
        "src/vs/workbench/browser/parts/views/treeView.ts"
    ])

    history = make_history([])

    result = agent.route(1002, investigation, history)

    assert result.team_key == "unknown", (
        f"Expected unknown, got {result.team_key}"
    )
    assert result.confidence == 0.0
    assert result.review_required is True

    print("PASSED: Conflicting evidence correctly returned unknown.")


def test_historical_fallback(agent):
    print("\nTEST 3: Historical evidence fallback")

    # This path does not match any configured team.
    investigation = make_investigation([
        "docs/triage-notes.md"
    ])

    history = make_history([
        "src/vs/editor/browser/widget/codeEditorWidget.ts"
    ])

    result = agent.route(1003, investigation, history)

    assert result.team_key == "editor", (
        f"Expected editor, got {result.team_key}"
    )
    assert result.confidence == 1.0
    assert result.review_required is True

    print("PASSED: Editor Team selected using historical fallback.")


def main():
    agent = OwnershipAgent()

    test_direct_investigation_priority(agent)
    test_conflicting_investigation(agent)
    test_historical_fallback(agent)

    print("\n====================================")
    print("ALL OWNERSHIP REGRESSION TESTS PASSED")
    print("====================================")


if __name__ == "__main__":
    main()
