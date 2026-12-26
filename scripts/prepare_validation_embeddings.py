
import json
import time
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer


# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

INPUT_FILE = (
    PROJECT_ROOT / "data/processed/validation_retrieval_corpus.jsonl"
)

OUTPUT_DIR = PROJECT_ROOT / "data/processed/embeddings"

REPORT_FILE = (
    PROJECT_ROOT / "data/reports/phase2f3_embedding_report.json"
)

MODEL_NAME = "BAAI/bge-small-en-v1.5"

BATCH_SIZE = 32
EXPECTED_DIMENSION = 384


# ============================================================
# LOAD AND VALIDATE CORPUS
# ============================================================

def load_corpus():

    records = []

    with INPUT_FILE.open("r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                records.append(json.loads(line))

            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at line {line_number}: {exc}"
                )

    if not records:
        raise ValueError("Validation retrieval corpus is empty.")

    document_ids = [
        record["document_id"]
        for record in records
    ]

    if len(document_ids) != len(set(document_ids)):
        raise ValueError("Duplicate document IDs found.")

    for record in records:

        required_fields = [
            "document_id",
            "document_type",
            "repository",
            "issue_number",
            "title",
            "document_text",
        ]

        for field in required_fields:

            if field not in record or record[field] is None:
                raise ValueError(
                    f"Missing {field} in {record.get('document_id')}"
                )

        if not str(record["document_text"]).strip():
            raise ValueError(
                f"Empty document text: {record['document_id']}"
            )

    return records


# ============================================================
# GENERATE EMBEDDINGS
# ============================================================

def generate_embeddings(records):

    print("\nLoading embedding model...")
    print(f"Model: {MODEL_NAME}")

    model = SentenceTransformer(MODEL_NAME)

    dimension = model.get_sentence_embedding_dimension()

    if dimension != EXPECTED_DIMENSION:
        raise ValueError(
            f"Expected dimension {EXPECTED_DIMENSION}, "
            f"received {dimension}"
        )

    texts = [
        record["document_text"]
        for record in records
    ]

    print(f"Documents: {len(texts)}")
    print(f"Batch size: {BATCH_SIZE}")

    start_time = time.time()

    embeddings = model.encode(
        texts,
        batch_size=BATCH_SIZE,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )

    elapsed = time.time() - start_time

    embeddings = np.asarray(
        embeddings,
        dtype=np.float32
    )

    return embeddings, elapsed, dimension


# ============================================================
# VALIDATION
# ============================================================

def validate_embeddings(records, embeddings):

    checks = {}

    checks["record_count_matches"] = (
        len(records) == embeddings.shape[0]
    )

    checks["embedding_dimension_valid"] = (
        embeddings.ndim == 2
        and embeddings.shape[1] == EXPECTED_DIMENSION
    )

    checks["all_values_finite"] = bool(
        np.isfinite(embeddings).all()
    )

    norms = np.linalg.norm(embeddings, axis=1)

    checks["embeddings_normalized"] = bool(
        np.allclose(norms, 1.0, atol=1e-4)
    )

    checks["no_zero_embeddings"] = bool(
        np.all(norms > 0)
    )

    checks["unique_document_ids"] = (
        len({
            record["document_id"]
            for record in records
        }) == len(records)
    )

    failed = [
        name
        for name, passed in checks.items()
        if not passed
    ]

    return checks, norms, failed


# ============================================================
# SAVE EMBEDDINGS AND METADATA
# ============================================================

def save_outputs(records, embeddings):

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    REPORT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    embedding_path = (
        OUTPUT_DIR / "validation_training_embeddings.npy"
    )

    metadata_path = (
        OUTPUT_DIR / "validation_training_embedding_metadata.jsonl"
    )

    np.save(
        embedding_path,
        embeddings
    )

    with metadata_path.open(
        "w",
        encoding="utf-8"
    ) as file:

        for record in records:

            metadata = {
                "document_id": record["document_id"],
                "document_type": record["document_type"],
                "repository": record["repository"],
                "issue_number": record["issue_number"],
                "title": record["title"],
                "created_at": record["created_at"],
                "labels": record["labels"],
                "verified_pr_count": record["verified_pr_count"],
                "verified_prs": record["verified_prs"],
                "source_url": record["source_url"],
            }

            file.write(
                json.dumps(
                    metadata,
                    ensure_ascii=False
                ) + "\n"
            )

    return embedding_path, metadata_path


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 70)
    print("PHASE 2F.3 - VALIDATION TRAINING EMBEDDING GENERATION")
    print("=" * 70)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Validation corpus not found: {INPUT_FILE}"
        )

    records = load_corpus()

    print(
        f"\nValidation training documents loaded: {len(records)}"
    )

    embeddings, elapsed, dimension = generate_embeddings(
        records
    )

    checks, norms, failed = validate_embeddings(
        records,
        embeddings
    )

    print("\nVALIDATION")
    print("-" * 70)

    for name, passed in checks.items():

        print(
            f"{'PASS' if passed else 'FAIL'} | {name}"
        )

    if failed:
        raise RuntimeError(
            f"Embedding validation failed: {failed}"
        )

    embedding_path, metadata_path = save_outputs(
        records,
        embeddings
    )

    report = {
        "phase": "2F.3",
        "status": "PASS",
        "model": MODEL_NAME,
        "document_count": len(records),
        "embedding_dimension": dimension,
        "embedding_shape": list(embeddings.shape),
        "batch_size": BATCH_SIZE,
        "normalized": True,
        "generation_time_seconds": round(elapsed, 2),
        "embedding_norm_min": float(norms.min()),
        "embedding_norm_max": float(norms.max()),
        "embedding_norm_mean": float(norms.mean()),
        "embedding_file": str(embedding_path),
        "metadata_file": str(metadata_path),
        "source_corpus": str(INPUT_FILE),
        "validation_queries_loaded": False,
        "validation_ground_truth_loaded": False,
        "checks": checks,
        "failed_checks": failed,
    }

    REPORT_FILE.write_text(
        json.dumps(report, indent=4),
        encoding="utf-8"
    )

    print("\nEMBEDDING SUMMARY")
    print("-" * 70)

    print(f"Documents: {len(records)}")
    print(f"Dimensions: {dimension}")
    print(f"Embedding shape: {embeddings.shape}")
    print(f"Generation time: {elapsed:.2f} seconds")
    print(f"Average vector norm: {norms.mean():.6f}")

    print("\nFINAL STATUS: PASS")

    print(f"Embeddings: {embedding_path}")
    print(f"Metadata: {metadata_path}")
    print(f"Report: {REPORT_FILE}")


if __name__ == "__main__":
    main()
