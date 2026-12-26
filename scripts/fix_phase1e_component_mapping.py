
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MAPPING_FILE = ROOT / "config/component_mapping.json"
TAXONOMY_FILE = ROOT / "config/label_taxonomy.json"
BACKUP_FILE = ROOT / "config/component_mapping.pre_phase1e_fix.json"

with MAPPING_FILE.open("r", encoding="utf-8") as file:
    mapping = json.load(file)

with TAXONOMY_FILE.open("r", encoding="utf-8") as file:
    taxonomy = json.load(file)

component_labels = set(
    taxonomy["categories"]["component"]
)

invalid_labels = {
    label
    for component in mapping["components"].values()
    for label in component.get("labels", [])
    if label not in component_labels
}

print("Invalid mapped labels:", sorted(invalid_labels))

if invalid_labels != {"accessibility"}:
    raise ValueError(
        "Unexpected mapping inconsistency. "
        "Review manually before modifying configuration."
    )

if BACKUP_FILE.exists():
    raise FileExistsError(
        f"Backup already exists: {BACKUP_FILE}"
    )

shutil.copy2(MAPPING_FILE, BACKUP_FILE)

# Accessibility remains in symptom_or_quality.
# It is removed only from component-to-path mappings.
del mapping["components"]["accessibility"]

with MAPPING_FILE.open("w", encoding="utf-8") as file:
    json.dump(mapping, file, indent=2, ensure_ascii=False)
    file.write("\n")

print("\nComponent mapping corrected.")
print("Remaining mapped components:", len(mapping["components"]))
print("Backup saved:", BACKUP_FILE)
print("Original dataset files were not modified.")
