import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]

# Phase 2F.2: use only the 740-issue chronological training partition.
INPUT_FILE = ROOT / "data/processed/validation_training_bugs.jsonl"
TAXONOMY_FILE = ROOT / "config/label_taxonomy.json"

OUTPUT_FILE = ROOT / "data/processed/validation_retrieval_corpus.jsonl"
REPORT_FILE = ROOT / "data/reports/phase2f2_corpus_preparation_report.json"

EXPECTED_REPOSITORY = "microsoft/vscode"


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_jsonl(path):
    records = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            if not line.strip():
                continue

            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at line {line_number}: {exc}"
                ) from exc

    return records


def normalize_text(value):
    if not isinstance(value, str):
        return ""

    # Remove HTML comments.
    value = re.sub(r"<!--.*?-->", " ", value, flags=re.DOTALL)

    # Remove URLs from searchable text.
    value = re.sub(r"https?://\S+", " ", value)

    # Normalize whitespace.
    value = value.replace("\r\n", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)

    return value.strip()


def get_pr_repository(pr):
    url = pr.get("html_url", "")

    try:
        parsed = urlparse(url)
        parts = parsed.path.strip("/").split("/")

        if (
            parsed.scheme in {"http", "https"}
            and parsed.netloc.lower() == "github.com"
            and len(parts) >= 4
            and parts[2].lower() == "pull"
            and parts[3].isdigit()
        ):
            return f"{parts[0]}/{parts[1]}"

    except (ValueError, AttributeError):
        pass

    return None


def categorize_labels(labels, taxonomy):
    category_lookup = {}

    for category, category_labels in taxonomy.items():
        for label in category_labels:
            category_lookup[label] = category

    result = {
        category: []
        for category in taxonomy
    }

    unknown = []

    for label in labels:
        category = category_lookup.get(label)

        if category is None:
            unknown.append(label)
        else:
            result[category].append(label)

    result["unknown"] = unknown

    return result


def prepare_pr_metadata(pr):
    repository = get_pr_repository(pr)

    changed_files = []

    for item in pr.get("changed_files", []):
        if not isinstance(item, dict):
            continue

        changed_files.append({
            "filename": item.get("filename"),
            "status": item.get("status"),
            "additions": item.get("additions"),
            "deletions": item.get("deletions"),
            "changes": item.get("changes"),
        })

    return {
        "number": pr.get("number"),
        "repository": repository,
        "title": pr.get("title"),
        "html_url": pr.get("html_url"),
        "merged_at": pr.get("merged_at"),
        "changed_files_count": pr.get("changed_files_count"),
        "changed_files": changed_files,
    }


def main():
    print("=" * 70)
    print("PHASE 2F.2 - VALIDATION RETRIEVAL CORPUS PREPARATION")
    print("=" * 70)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Training input not found: {INPUT_FILE}"
        )

    if not TAXONOMY_FILE.exists():
        raise FileNotFoundError(
            f"Label taxonomy not found: {TAXONOMY_FILE}"
        )

    historical = load_jsonl(INPUT_FILE)
    taxonomy = load_json(TAXONOMY_FILE)["categories"]

    corpus = []

    seen_ids = set()
    duplicate_ids = []
    missing_titles = []
    missing_documents = []
    missing_pr_evidence = []
    invalid_repositories = []

    category_counts = Counter()
    unknown_label_counts = Counter()
    pr_repository_counts = Counter()

    total_document_characters = 0

    for record in historical:
        issue_number = record.get("issue_number")

        if issue_number in seen_ids:
            duplicate_ids.append(issue_number)
            continue

        seen_ids.add(issue_number)

        if record.get("repository") != EXPECTED_REPOSITORY:
            invalid_repositories.append(issue_number)

        title = normalize_text(record.get("title"))
        body = normalize_text(record.get("body"))

        if not title:
            missing_titles.append(issue_number)

        document_text = "\n\n".join(
            part for part in [
                f"Issue title: {title}" if title else "",
                f"Issue description:\n{body}" if body else "",
            ]
            if part
        ).strip()

        if not document_text:
            missing_documents.append(issue_number)
            continue

        labels = record.get("labels", [])
        if not isinstance(labels, list):
            labels = []

        labels = [
            label for label in labels
            if isinstance(label, str)
        ]

        categorized = categorize_labels(labels, taxonomy)

        for category, category_labels in categorized.items():
            if category == "unknown":
                unknown_label_counts.update(category_labels)
            else:
                category_counts.update(category_labels)

        prs = record.get("verified_prs", [])

        if not isinstance(prs, list) or not prs:
            missing_pr_evidence.append(issue_number)
            prs = []

        prepared_prs = []

        for pr in prs:
            if not isinstance(pr, dict):
                continue

            prepared_pr = prepare_pr_metadata(pr)
            prepared_prs.append(prepared_pr)

            if prepared_pr["repository"]:
                pr_repository_counts[
                    prepared_pr["repository"]
                ] += 1

        corpus_record = {
            "document_id": f"vscode-issue-{issue_number}",
            "document_type": "historical_bug",
            "repository": record.get("repository"),
            "issue_number": issue_number,
            "title": title,
            "document_text": document_text,
            "created_at": record.get("created_at"),
            "closed_at": record.get("closed_at"),
            "labels": categorized,
            "verified_pr_count": len(prepared_prs),
            "verified_prs": prepared_prs,
            "source_url": record.get("html_url"),
        }

        corpus.append(corpus_record)
        total_document_characters += len(document_text)

    # ---------------------------------------------------------
    # Validation
    # ---------------------------------------------------------

    output_ids = [
        record["issue_number"]
        for record in corpus
    ]

    output_duplicate_ids = (
        len(output_ids) != len(set(output_ids))
    )

    empty_documents = [
        record["issue_number"]
        for record in corpus
        if not record["document_text"].strip()
    ]

    all_pr_repositories_known = all(
        pr.get("repository")
        for record in corpus
        for pr in record["verified_prs"]
    )

    checks = {
        "corpus_not_empty": len(corpus) > 0,
        "no_duplicate_issue_ids": not duplicate_ids,
        "no_duplicate_output_ids": not output_duplicate_ids,
        "all_documents_nonempty": not empty_documents,
        "all_titles_present": not missing_titles,
        "all_repositories_valid": not invalid_repositories,
        "all_historical_issues_have_pr_evidence":
            not missing_pr_evidence,
        "all_pr_repositories_identified":
            all_pr_repositories_known,
        "all_input_records_accounted_for":
            len(corpus) == len(historical),
    }

    failed_checks = [
        name for name, passed in checks.items()
        if not passed
    ]

    report = {
        "phase": "2F.2",
        "status": "PASS" if not failed_checks else "FAIL",
        "source_file": str(INPUT_FILE),
        "output_file": str(OUTPUT_FILE),
        "input_records": len(historical),
        "output_documents": len(corpus),
        "total_document_characters": total_document_characters,
        "average_document_characters": (
            round(total_document_characters / len(corpus), 2)
            if corpus else 0
        ),
        "checks": checks,
        "failed_checks": failed_checks,
        "issues": {
            "duplicate_ids": duplicate_ids,
            "missing_titles": missing_titles,
            "missing_documents": missing_documents,
            "missing_pr_evidence": missing_pr_evidence,
            "invalid_repositories": invalid_repositories,
        },
        "label_distribution": dict(category_counts.most_common()),
        "unknown_label_distribution": dict(
            unknown_label_counts.most_common()
        ),
        "pr_repository_distribution": dict(
            pr_repository_counts.most_common()
        ),
        "retrieval_design": {
            "embedding_text": [
                "title",
                "issue_description",
            ],
            "metadata_only": [
                "labels",
                "verified_prs",
                "changed_files",
                "repository",
                "timestamps",
            ],
            "evaluation_ground_truth_loaded": False,
            "validation_queries_loaded": False,
            "source_partition": "validation_training_bugs.jsonl",
        },
    }

    if failed_checks:
        print("\nValidation failed. Output was not written.")

        for name in failed_checks:
            print("FAIL:", name)

        REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

        with REPORT_FILE.open("w", encoding="utf-8") as file:
            json.dump(report, file, indent=2, ensure_ascii=False)

        raise SystemExit(1)

    # Write corpus only after successful validation.
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_FILE.open("w", encoding="utf-8") as file:
        for record in corpus:
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with REPORT_FILE.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print("\nCORPUS SUMMARY")
    print("-" * 70)
    print("Training issues:", len(historical))
    print("Prepared documents:", len(corpus))
    print("Total document characters:", total_document_characters)
    print(
        "Average document characters:",
        report["average_document_characters"],
    )

    print("\nPR REPOSITORY DISTRIBUTION")
    for repository, count in pr_repository_counts.most_common():
        print(f"  {repository}: {count}")

    print("\nVALIDATION")
    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'} | {name}")

    print("\nFINAL STATUS:", report["status"])
    print("Corpus:", OUTPUT_FILE)
    print("Report:", REPORT_FILE)


if __name__ == "__main__":
    main()
