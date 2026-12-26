
import json

from src.agents.code_investigation_agent import (
    CodeInvestigationAgent
)


def main():

    issue_number = 2367
    agent = CodeInvestigationAgent()

    print("\n========== SOURCE EVIDENCE COLLECTION ==========\n")

    issue, evidence = agent.collect_evidence(issue_number)

    print(f"Issue: #{issue['number']}")
    print(f"Title: {issue['title']}")
    print(f"Evidence files collected: {len(evidence)}")

    for item in evidence:

        print(f"\nPR: #{item['pr_number']}")
        print(f"File: {item['path']}")
        print(f"Status: {item['status']}")
        print(f"Patch available: {bool(item['patch'])}")
        print(f"Source content length: {len(item['content'])}")

        if item["content"]:
            print("\nSource preview:")
            print(item["content"][:500])
        else:
            print("WARNING: Source content was not retrieved.")

    print("\n========== LLM INVESTIGATION ==========\n")

    result = agent.analyze_with_llm(issue, evidence)

    print(json.dumps(result.model_dump(), indent=4))

    print("\n========== INVESTIGATION SUMMARY ==========")

    print(f"Issue: #{result.issue_number}")
    print(f"Area: {result.likely_affected_area}")
    print(f"Suspected files: {len(result.suspected_files)}")
    print(f"Findings: {len(result.findings)}")
    print(f"Hypotheses: {len(result.hypotheses)}")
    print(f"Confidence: {result.confidence}")
    print(f"Review required: {result.review_required}")


if __name__ == "__main__":
    main()
