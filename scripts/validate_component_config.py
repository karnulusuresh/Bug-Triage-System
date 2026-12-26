
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT_DIR / "config"


def load_json(filename):
    path = CONFIG_DIR / filename

    if not path.exists():
        raise FileNotFoundError(path)

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def main():
    taxonomy = load_json("label_taxonomy.json")
    mapping = load_json("component_mapping.json")

    categories = taxonomy["categories"]

    # Ensure no label is classified in multiple categories.
    all_labels = []

    for labels in categories.values():
        all_labels.extend(labels)

    if len(all_labels) != len(set(all_labels)):
        raise ValueError("Duplicate label classifications found.")

    # Validate mapping structure.
    for component, details in mapping["components"].items():
        if not details.get("labels"):
            raise ValueError(f"{component}: missing labels")

        if not details.get("paths"):
            raise ValueError(f"{component}: missing paths")

        for path in details["paths"]:
            if not path.get("prefix"):
                raise ValueError(f"{component}: missing path prefix")

            if not 0 <= path["support_percentage"] <= 100:
                raise ValueError(
                    f"{component}: invalid support percentage"
                )

    print("=" * 60)
    print("COMPONENT CONFIGURATION VALIDATION")
    print("=" * 60)
    print(f"Taxonomy categories: {len(categories)}")
    print(f"Classified labels: {len(all_labels)}")
    print(f"Mapped components: {len(mapping['components'])}")
    print("Duplicate labels: 0")
    print("Invalid mappings: 0")
    print("\nConfiguration validation successful.")


if __name__ == "__main__":
    main()
