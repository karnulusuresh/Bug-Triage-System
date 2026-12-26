
import json

from src.agents.triage_orchestrator import TriageOrchestrator


def main():
    issue_number = 145687

    orchestrator = TriageOrchestrator()

    report = orchestrator.run(issue_number)

    print("\n========== COMPLETE FIVE-AGENT TRIAGE REPORT ==========\n")

    print(json.dumps(
        report.model_dump(),
        indent=4,
        default=str
    ))

    # Save the generated report
    output_path = "data/processed/triage_report_145687.json"

    import os
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(
            report.model_dump(),
            file,
            indent=4,
            default=str
        )

    print(f"\nReport saved to: {output_path}")


if __name__ == "__main__":
    main()
