
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np


# ============================================================
# PATH CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

EMBEDDINGS_DIR = (
    PROJECT_ROOT / "data" / "processed" / "embeddings"
)

EMBEDDINGS_PATH = (
    EMBEDDINGS_DIR / "validation_training_embeddings.npy"
)

METADATA_PATH = (
    EMBEDDINGS_DIR / "validation_training_embedding_metadata.jsonl"
)

INDEX_PATH = (
    EMBEDDINGS_DIR / "validation_training_faiss.index"
)

INDEX_METADATA_PATH = (
    EMBEDDINGS_DIR / "validation_training_faiss_metadata.json"
)

REPORT_PATH = (
    PROJECT_ROOT / "data" / "reports" /
    "phase2f4_faiss_index_report.json"
)


# ============================================================
# CONFIGURATION
# ============================================================

EXPECTED_DIMENSION = 384
EXPECTED_DOCUMENT_COUNT = 740

NORMALIZATION_TOLERANCE = 1e-4


# ============================================================
# LOAD AND VALIDATE EMBEDDINGS
# ============================================================

def load_embeddings():

    print("\n[1/6] Loading validation embeddings...")

    if not EMBEDDINGS_PATH.exists():
        raise FileNotFoundError(
            f"Embeddings file not found: {EMBEDDINGS_PATH}"
        )

    embeddings = np.load(EMBEDDINGS_PATH)

    if embeddings.ndim != 2:
        raise ValueError(
            f"Expected 2D embedding matrix, got {embeddings.shape}"
        )

    if embeddings.shape[1] != EXPECTED_DIMENSION:
        raise ValueError(
            f"Expected dimension {EXPECTED_DIMENSION}, "
            f"got {embeddings.shape[1]}"
        )

    if embeddings.shape[0] != EXPECTED_DOCUMENT_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_DOCUMENT_COUNT} embeddings, "
            f"got {embeddings.shape[0]}"
        )

    embeddings = np.ascontiguousarray(
        embeddings,
        dtype=np.float32
    )

    if not np.isfinite(embeddings).all():
        raise ValueError(
            "Embeddings contain NaN or infinite values."
        )

    norms = np.linalg.norm(embeddings, axis=1)

    if np.any(norms == 0):
        raise ValueError("Zero-vector embeddings detected.")

    if not np.allclose(
        norms,
        1.0,
        atol=NORMALIZATION_TOLERANCE
    ):
        raise ValueError(
            "Embeddings are not L2-normalized."
        )

    print(f"Documents: {embeddings.shape[0]}")
    print(f"Dimensions: {embeddings.shape[1]}")
    print(f"Data type: {embeddings.dtype}")
    print(f"Average vector norm: {norms.mean():.6f}")

    return embeddings, norms


# ============================================================
# LOAD DOCUMENT METADATA
# ============================================================

def load_document_metadata():

    print("\n[2/6] Loading validation metadata...")

    if not METADATA_PATH.exists():
        raise FileNotFoundError(
            f"Metadata file not found: {METADATA_PATH}"
        )

    metadata = []

    with METADATA_PATH.open(
        "r",
        encoding="utf-8"
    ) as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                record = json.loads(line)

            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at metadata line {line_number}"
                ) from exc

            document_id = record.get("document_id")

            if not document_id:
                raise ValueError(
                    f"Missing document_id at line {line_number}"
                )

            metadata.append(record)

    if len(metadata) != EXPECTED_DOCUMENT_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_DOCUMENT_COUNT} metadata records, "
            f"got {len(metadata)}"
        )

    document_ids = [
        record["document_id"] for record in metadata
    ]

    if len(document_ids) != len(set(document_ids)):
        raise ValueError("Duplicate document IDs found.")

    print(f"Metadata records: {len(metadata)}")
    print(f"Unique document IDs: {len(set(document_ids))}")

    return metadata


# ============================================================
# BUILD FAISS INDEX
# ============================================================

def build_index(embeddings):

    print("\n[3/6] Building validation FAISS index...")

    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(dimension)

    index.add(embeddings)

    if index.ntotal != embeddings.shape[0]:
        raise RuntimeError(
            "FAISS index vector count does not match embeddings."
        )

    print(f"Index type: {type(index).__name__}")
    print(f"Indexed vectors: {index.ntotal}")
    print(f"Dimension: {index.d}")

    return index


# ============================================================
# SAVE INDEX AND METADATA
# ============================================================

def save_index(index, metadata):

    print("\n[4/6] Saving validation FAISS index...")

    EMBEDDINGS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    REPORT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    faiss.write_index(
        index,
        str(INDEX_PATH)
    )

    index_metadata = {
        "phase": "2F.4",
        "dataset": "validation_training",
        "index_type": "IndexFlatIP",
        "similarity_metric": "inner_product",
        "equivalent_similarity": "cosine_similarity",
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "embedding_dimension": EXPECTED_DIMENSION,
        "document_count": index.ntotal,
        "vector_dtype": "float32",
        "vectors_normalized": True,
        "source_embeddings": str(
            EMBEDDINGS_PATH.relative_to(PROJECT_ROOT)
        ),
        "source_metadata": str(
            METADATA_PATH.relative_to(PROJECT_ROOT)
        ),
        "document_ids": [
            record["document_id"] for record in metadata
        ],
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    with INDEX_METADATA_PATH.open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            index_metadata,
            file,
            indent=4,
            ensure_ascii=False
        )

    print(f"FAISS index: {INDEX_PATH}")
    print(f"Index metadata: {INDEX_METADATA_PATH}")


# ============================================================
# VALIDATE SAVED INDEX
# ============================================================

def validate_saved_index(embeddings, metadata):

    print("\n[5/6] Validating saved validation index...")

    if not INDEX_PATH.exists():
        raise FileNotFoundError(
            "Saved FAISS index is missing."
        )

    if not INDEX_METADATA_PATH.exists():
        raise FileNotFoundError(
            "Index metadata is missing."
        )

    loaded_index = faiss.read_index(
        str(INDEX_PATH)
    )

    if loaded_index.ntotal != len(metadata):
        raise ValueError(
            "Saved index count mismatch."
        )

    if loaded_index.d != EXPECTED_DIMENSION:
        raise ValueError(
            "Saved index dimension mismatch."
        )

    if not isinstance(loaded_index, faiss.IndexFlatIP):
        raise TypeError(
            "Unexpected FAISS index type."
        )

    with INDEX_METADATA_PATH.open(
        "r",
        encoding="utf-8"
    ) as file:

        saved_metadata = json.load(file)

    if saved_metadata["document_count"] != loaded_index.ntotal:
        raise ValueError(
            "Index metadata count mismatch."
        )

    if saved_metadata["document_ids"] != [
        record["document_id"] for record in metadata
    ]:
        raise ValueError(
            "Document ID ordering mismatch."
        )

    # Self-retrieval validation
    query_vector = embeddings[0:1]

    scores, indices = loaded_index.search(
        query_vector,
        1
    )

    if indices[0][0] != 0:
        raise ValueError(
            "Self-retrieval validation failed."
        )

    if not np.isclose(
        scores[0][0],
        1.0,
        atol=1e-4
    ):
        raise ValueError(
            f"Unexpected self-similarity score: {scores[0][0]}"
        )

    print("Index reload: PASS")
    print("Vector count: PASS")
    print("Dimension: PASS")
    print("Metadata alignment: PASS")
    print("Self-retrieval: PASS")
    print(f"Self-similarity: {scores[0][0]:.6f}")

    return loaded_index, float(scores[0][0])


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 70)
    print("PHASE 2F.4 - VALIDATION FAISS INDEX CONSTRUCTION")
    print("=" * 70)

    try:

        embeddings, norms = load_embeddings()

        metadata = load_document_metadata()

        index = build_index(embeddings)

        save_index(index, metadata)

        loaded_index, self_similarity = validate_saved_index(
            embeddings,
            metadata
        )

        report = {
            "phase": "2F.4",
            "status": "PASS",
            "index_type": "IndexFlatIP",
            "similarity_metric": "cosine_similarity",
            "embedding_model": "BAAI/bge-small-en-v1.5",
            "document_count": loaded_index.ntotal,
            "embedding_dimension": loaded_index.d,
            "embedding_norm_mean": float(norms.mean()),
            "self_similarity": self_similarity,
            "index_file": str(INDEX_PATH),
            "index_metadata_file": str(INDEX_METADATA_PATH),
            "source_embeddings": str(EMBEDDINGS_PATH),
            "source_metadata": str(METADATA_PATH),
            "validation_queries_loaded": False,
            "validation_ground_truth_loaded": False,
            "checks": {
                "embedding_shape_valid": True,
                "embedding_values_finite": True,
                "embeddings_normalized": True,
                "metadata_count_matches": True,
                "unique_document_ids": True,
                "index_reload": True,
                "index_vector_count": True,
                "index_dimension": True,
                "metadata_alignment": True,
                "self_retrieval": True
            }
        }

        REPORT_PATH.write_text(
            json.dumps(report, indent=4),
            encoding="utf-8"
        )

        print("\n[6/6] FINAL SUMMARY")
        print("=" * 70)

        print(f"Total indexed documents: {loaded_index.ntotal}")
        print(f"Embedding dimension: {loaded_index.d}")
        print("Index type: IndexFlatIP")
        print("Similarity: Cosine similarity")
        print(f"Self-similarity: {self_similarity:.6f}")
        print("Validation status: PASS")

        print(f"\nIndex: {INDEX_PATH}")
        print(f"Metadata: {INDEX_METADATA_PATH}")
        print(f"Report: {REPORT_PATH}")

        print("\nPHASE 2F.4 COMPLETED SUCCESSFULLY.")

    except Exception as exc:

        print("\nPHASE 2F.4 FAILED")
        print(f"Reason: {exc}")

        sys.exit(1)


if __name__ == "__main__":
    main()
