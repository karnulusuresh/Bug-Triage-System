
import json
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]

FILES = {
    "historical": ROOT / "data/processed/historical_bugs.jsonl",
    "evaluation": ROOT / "data/evaluation/heldout_bugs.jsonl",
    "ground_truth": ROOT / "data/evaluation/heldout_ground_truth.jsonl",
    "component_mapping": ROOT / "config/component_mapping.json",
    "label_taxonomy": ROOT / "config/label_taxonomy.json",
}


def inspect_jsonl(name, path):
    print(f"\n{'=' * 70}")
    print(f"{name.upper()} STRUCTURE")
    print("=" * 70)

    if not path.exists():
        print(f"MISSING: {path}")
        return

    records = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                print(f"Malformed JSON at line {line_number}: {exc}")

    print("Records:", len(records))

    if not records:
        return

    print("Top-level fields:", sorted(records[0].keys()))

    for field in records[0]:
        value = records[0][field]

        if isinstance(value, dict):
            print(f"  {field}: dict keys = {sorted(value.keys())}")
        elif isinstance(value, list):
            print(f"  {field}: list length = {len(value)}")
            if value and isinstance(value[0], dict):
                print(f"      first item keys = {sorted(value[0].keys())}")
            elif value:
                print(f"      first item = {str(value[0])[:150]}")
        else:
            print(f"  {field}: {type(value).__name__}")

    if name == "historical":
        label_counts = Counter()
        repository_counts = Counter()
        pr_counts = []

        for record in records:
            labels = record.get("labels", [])
            for label in labels:
                if isinstance(label, dict):
                    label_counts[label.get("name", "UNKNOWN")] += 1
                else:
                    label_counts[str(label)] += 1

            prs = record.get("verified_prs", [])
            pr_counts.append(len(prs) if isinstance(prs, list) else 0)

            for pr in prs if isinstance(prs, list) else []:
                repository = pr.get("repository") or pr.get("owner")
                if isinstance(repository, dict):
                    repository = repository.get("full_name")
                if repository:
                    repository_counts[str(repository)] += 1

        print("\nMost common labels:")
        for label, count in label_counts.most_common(15):
            print(f"  {label}: {count}")

        print("\nPR count per issue:")
        print("  Issues with no PR:", sum(n == 0 for n in pr_counts))
        print("  Maximum PRs per issue:", max(pr_counts, default=0))

        print("\nPR repository distribution:")
        for repository, count in repository_counts.most_common(15):
            print(f"  {repository}: {count}")


def inspect_json(name, path):
    print(f"\n{'=' * 70}")
    print(f"{name.upper()} STRUCTURE")
    print("=" * 70)

    if not path.exists():
        print(f"MISSING: {path}")
        return

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if isinstance(data, dict):
        print("Top-level keys:", sorted(data.keys()))

        for key, value in data.items():
            if isinstance(value, dict):
                print(f"  {key}: dict keys = {sorted(value.keys())}")
            elif isinstance(value, list):
                print(f"  {key}: list length = {len(value)}")
                if value:
                    print(f"      first item = {str(value[0])[:300]}")
            else:
                print(f"  {key}: {str(value)[:200]}")
    else:
        print("Root type:", type(data).__name__)


if __name__ == "__main__":
    for name in ("historical", "evaluation", "ground_truth"):
        inspect_jsonl(name, FILES[name])

    for name in ("component_mapping", "label_taxonomy"):
        inspect_json(name, FILES[name])
