
import re
from collections import defaultdict
from pathlib import Path

from rank_bm25 import BM25Okapi

from src.retrieval.semantic_retriever import SemanticRetriever


PROJECT_ROOT = Path(__file__).resolve().parents[2]

CORPUS_PATH = (
    PROJECT_ROOT / "data/processed/retrieval_corpus.jsonl"
)


def tokenize(text):
    """Tokenize technical text while preserving identifiers."""
    return re.findall(r"[a-zA-Z0-9_]+", text.lower())


class HybridRetriever:
    """Combine dense and BM25 retrieval using RRF."""

    def __init__(
        self,
        dense_retriever=None,
        corpus_path=CORPUS_PATH,
        rrf_k=60,
        candidate_k=100,
    ):
        import json

        self.dense = dense_retriever or SemanticRetriever()
        self.rrf_k = rrf_k
        self.candidate_k = candidate_k

        self.corpus_path = Path(corpus_path)

        if not self.corpus_path.exists():
            raise FileNotFoundError(
                f"Retrieval corpus not found: {self.corpus_path}"
            )

        records = []

        with self.corpus_path.open(
            "r", encoding="utf-8"
        ) as file:
            for line_number, line in enumerate(file, start=1):
                if not line.strip():
                    continue

                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid corpus JSON at line {line_number}"
                    ) from exc

        corpus_by_id = {}

        for record in records:
            document_id = record.get("document_id")
            document_text = record.get("document_text", "")

            if not document_id or not document_text.strip():
                raise ValueError(
                    "Corpus contains a missing ID or empty document."
                )

            if document_id in corpus_by_id:
                raise ValueError(
                    f"Duplicate corpus document ID: {document_id}"
                )

            corpus_by_id[document_id] = document_text

        metadata_ids = [
            item["document_id"] for item in self.dense.metadata
        ]

        if len(metadata_ids) != len(corpus_by_id):
            raise ValueError(
                "Corpus and dense metadata document counts differ."
            )

        missing_ids = [
            document_id
            for document_id in metadata_ids
            if document_id not in corpus_by_id
        ]

        if missing_ids:
            raise ValueError(
                f"Corpus is missing {len(missing_ids)} indexed documents."
            )

        # Preserve exactly the same document ordering as FAISS metadata.
        self.document_ids = metadata_ids
        self.documents = [
            corpus_by_id[document_id]
            for document_id in self.document_ids
        ]

        tokenized_corpus = [
            tokenize(text) for text in self.documents
        ]

        self.bm25 = BM25Okapi(tokenized_corpus)

        self.metadata_by_id = {
            item["document_id"]: item
            for item in self.dense.metadata
        }

        print(
            f"BM25 initialized with {len(self.document_ids)} documents."
        )
        print(f"RRF constant: {self.rrf_k}")
        print(f"Candidate limit: {self.candidate_k}")

    def _format_result(self, document_id, score, rank, method):
        metadata = self.metadata_by_id[document_id]

        return {
            "rank": rank,
            "document_id": document_id,
            "title": metadata.get("title", ""),
            "repository": metadata.get("repository", ""),
            "issue_number": metadata.get("issue_number"),
            "created_at": metadata.get("created_at"),
            "source_url": metadata.get("source_url", ""),
            "score": float(score),
            "retrieval_method": method,
            "metadata": metadata,
        }

    def search_sparse(self, query, top_k=5):
        """Retrieve documents using BM25."""

        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must be a non-empty string.")

        if not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")

        tokens = tokenize(query)

        if not tokens:
            return []

        scores = self.bm25.get_scores(tokens)

        ranked_indices = sorted(
            range(len(scores)),
            key=lambda index: scores[index],
            reverse=True,
        )

        results = []

        for index in ranked_indices[:top_k]:
            document_id = self.document_ids[index]

            results.append(
                self._format_result(
                    document_id=document_id,
                    score=scores[index],
                    rank=len(results) + 1,
                    method="bm25",
                )
            )

        return results

    def search_dense(self, query, top_k=5):
        """Retrieve documents using existing FAISS search."""

        results = self.dense.search(query, top_k=top_k)

        formatted = []

        for item in results:
            formatted.append({
                "rank": item["rank"],
                "document_id": item["document_id"],
                "title": item["title"],
                "repository": item["repository"],
                "issue_number": item["issue_number"],
                "created_at": item["created_at"],
                "source_url": item["source_url"],
                "score": item["similarity_score"],
                "retrieval_method": "dense",
                "metadata": item["metadata"],
            })

        return formatted

    def search_hybrid(self, query, top_k=5):
        """Fuse dense and sparse rankings using RRF."""

        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must be a non-empty string.")

        if not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")

        candidate_k = min(
            self.candidate_k,
            len(self.document_ids),
        )

        dense_results = self.search_dense(
            query,
            top_k=candidate_k,
        )

        sparse_results = self.search_sparse(
            query,
            top_k=candidate_k,
        )

        fused_scores = defaultdict(float)

        for results in [dense_results, sparse_results]:
            for result in results:
                document_id = result["document_id"]
                rank = result["rank"]

                fused_scores[document_id] += (
                    1.0 / (self.rrf_k + rank)
                )

        ranked_ids = sorted(
            fused_scores,
            key=lambda document_id: fused_scores[document_id],
            reverse=True,
        )

        output = []

        for document_id in ranked_ids[:top_k]:
            output.append(
                self._format_result(
                    document_id=document_id,
                    score=fused_scores[document_id],
                    rank=len(output) + 1,
                    method="hybrid_rrf",
                )
            )

        return output
