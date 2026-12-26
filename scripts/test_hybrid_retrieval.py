
import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.hybrid_retriever import HybridRetriever


def print_results(title, results):
    print(f"\n{title}")
    print("=" * 70)

    for item in results:
        print(
            f"\nRank: {item['rank']} | "
            f"Score: {item['score']:.5f}"
        )
        print(f"Document ID: {item['document_id']}")
        print(f"Title: {item['title']}")
        print(f"Repository: {item['repository']}")
        print(f"Issue: #{item['issue_number']}")
        print(f"Source: {item['source_url']}")


def main():
    parser = argparse.ArgumentParser(
        description="Compare dense, BM25, and hybrid retrieval."
    )

    parser.add_argument(
        "--query",
        required=True,
        help="Natural-language bug description.",
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
    )

    args = parser.parse_args()

    print("=" * 70)
    print("PHASE 2E.1 - HYBRID RETRIEVAL TEST")
    print("=" * 70)

    retriever = HybridRetriever()

    print("\nSEARCH QUERY")
    print(args.query)

    dense_results = retriever.search_dense(
        args.query,
        top_k=args.top_k,
    )

    sparse_results = retriever.search_sparse(
        args.query,
        top_k=args.top_k,
    )

    hybrid_results = retriever.search_hybrid(
        args.query,
        top_k=args.top_k,
    )

    print_results("DENSE RETRIEVAL", dense_results)
    print_results("BM25 SPARSE RETRIEVAL", sparse_results)
    print_results("HYBRID RETRIEVAL - RRF", hybrid_results)

    print("\nPHASE 2E.1 TEST COMPLETED.")


if __name__ == "__main__":
    main()
