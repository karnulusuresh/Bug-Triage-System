
import json
import logging
from pathlib import Path
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from src.ingestion.github_client import GitHubClient

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)

ROOT_DIR = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT_DIR / "data" / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def main():
    client = GitHubClient()

    endpoint = (
        f"repos/{client.owner}/{client.repo}/labels"
    )

    print("=" * 65)
    print("PHASE 1B.1 - REPOSITORY LABEL AUDIT")
    print("=" * 65)

    labels = client.paginate(
        endpoint,
        params={"per_page": 100}
    )

    if not isinstance(labels, list):
        raise ValueError("Unexpected GitHub labels API response.")

    report = []

    for label in labels:
        report.append({
            "name": label.get("name", ""),
            "description": label.get("description") or "",
            "color": label.get("color", ""),
            "url": label.get("url", "")
        })

    report.sort(key=lambda item: item["name"].lower())

    output_file = REPORT_DIR / "repository_label_audit.json"

    with output_file.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print(f"\nRepository: {client.owner}/{client.repo}")
    print(f"Total labels discovered: {len(report)}")
    print(f"Report saved: {output_file}")

    print("\nLABEL INVENTORY")
    print("-" * 65)

    for item in report:
        description = item["description"] or "No description"
        print(f"\nLabel: {item['name']}")
        print(f"Description: {description}")

    print("\n" + "=" * 65)
    print("LABEL AUDIT COMPLETED")
    print("=" * 65)


if __name__ == "__main__":
    main()
