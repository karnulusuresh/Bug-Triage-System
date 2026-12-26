
import json
from pathlib import Path

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer


PROJECT_ROOT = Path(__file__).resolve().parents[2]

MODEL_NAME = "BAAI/bge-small-en-v1.5"

INDEX_PATH = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "embeddings"
    / "historical_faiss.index"
)

METADATA_PATH = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "embeddings"
    / "historical_embedding_metadata.jsonl"
)

# Recommended query instruction for BGE retrieval.
QUERY_INSTRUCTION = (
    "Represent this sentence for searching relevant passages: "
)


class SemanticRetriever:
    """Read-only semantic retrieval over historical bug reports."""

    def __init__(
        self,
        index_path=INDEX_PATH,
        metadata_path=METADATA_PATH,
        model_name=MODEL_NAME,
    ):
        self.index_path = Path(index_path)
        self.metadata_path = Path(metadata_path)

        self._validate_files()

        print("Loading embedding model...")
        self.model = SentenceTransformer(model_name)

        print("Loading FAISS index...")
        self.index = faiss.read_index(str(self.index_path))

        print("Loading document metadata...")
        self.metadata = self._load_metadata()

        self._validate_alignment()

        print("Semantic retriever initialized successfully.")

    def _validate_files(self):
        if not self.index_path.exists():
            raise FileNotFoundError(
                f"FAISS index not found: {self.index_path}"
            )

        if not self.metadata_path.exists():
            raise FileNotFoundError(
                f"Metadata file not found: {self.metadata_path}"
            )

    def _load_metadata(self):
        records = []

        with self.metadata_path.open(
            "r", encoding="utf-8"
        ) as file:
            for line_number, line in enumerate(file, start=1):
                if not line.strip():
                    continue

                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid metadata JSON at line {line_number}"
                    ) from exc

                if not record.get("document_id"):
                    raise ValueError(
                        f"Missing document_id at line {line_number}"
                    )

                records.append(record)

        return records

    def _validate_alignment(self):
        if self.index.ntotal != len(self.metadata):
            raise ValueError(
                "FAISS index and metadata count mismatch: "
                f"{self.index.ntotal} vectors vs "
                f"{len(self.metadata)} metadata records."
            )

        if self.index.d != self.model.get_embedding_dimension():
            raise ValueError(
                "Embedding dimension mismatch between "
                "FAISS index and model."
            )

        document_ids = [
            record["document_id"] for record in self.metadata
        ]

        if len(document_ids) != len(set(document_ids)):
            raise ValueError("Duplicate document IDs in metadata.")

    def search(self, query, top_k=5):
        """
        Retrieve the top-k historical bugs for a natural-language query.

        Returns a list of dictionaries containing similarity scores
        and the corresponding historical bug metadata.
        """

        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must be a non-empty string.")

        if not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")

        top_k = min(top_k, self.index.ntotal)

        query_text = QUERY_INSTRUCTION + query.strip()

        query_embedding = self.model.encode(
            [query_text],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        query_embedding = np.asarray(
            query_embedding,
            dtype=np.float32,
        )

        if query_embedding.shape != (1, self.index.d):
            raise ValueError(
                f"Unexpected query embedding shape: "
                f"{query_embedding.shape}"
            )

        if not np.isfinite(query_embedding).all():
            raise ValueError("Query embedding contains invalid values.")

        scores, indices = self.index.search(
            query_embedding,
            top_k,
        )

        results = []

        for score, index_position in zip(
            scores[0], indices[0]
        ):
            if index_position < 0:
                continue

            metadata = self.metadata[int(index_position)]

            results.append({
                "rank": len(results) + 1,
                "similarity_score": float(score),
                "document_id": metadata["document_id"],
                "title": metadata.get("title", ""),
                "repository": metadata.get("repository", ""),
                "issue_number": metadata.get("issue_number"),
                "created_at": metadata.get("created_at"),
                "source_url": metadata.get("source_url", ""),
                "metadata": metadata,
            })

        return results
