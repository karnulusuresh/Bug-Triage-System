
import json

from src.agents.ownership_agent import OwnershipAgent


def main():
    agent = OwnershipAgent()

    # Simulated Code Investigation Agent result
    investigation = {
        "suspected_files": [
            {
                "path": "src/vs/editor/browser/widget/codeEditorWidget.ts",
                "reason": "Editor behavior may be responsible."
            },
            {
                "path": "src/vs/editor/common/editorContextKeys.ts",
                "reason": "Related editor functionality."
            }
        ]
    }

    # Simulated History Retrieval Agent result
    history = {
        "matches": [
            {
                "repository": "microsoft/vscode",
                "verified_prs": [
                    {
                        "repository": "microsoft/vscode",
                        "changed_files": [
                            "src/vs/editor/browser/widget/codeEditorWidget.ts",
                            "src/vs/editor/common/editorContextKeys.ts"
                        ]
                    }
                ]
            }
        ]
    }

    result = agent.route(
        issue_number=123456,
        investigation=investigation,
        history=history
    )

    print("\n========== OWNERSHIP AGENT RESULT ==========\n")
    print(json.dumps(
        result.model_dump(),
        indent=4
    ))


if __name__ == "__main__":
    main()
