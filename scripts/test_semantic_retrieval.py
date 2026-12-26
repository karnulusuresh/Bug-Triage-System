
import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.semantic_retriever import SemanticRetriever


def main():
    parser = argparse.ArgumentParser(
        description="Test semantic retrieval over historical bugs."
    )

    parser.add_argument(
        "--query",
        type=str,
        required=True,
        help="Natural-language bug description.",
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Number of historical bugs to retrieve.",
    )

    args = parser.parse_args()

    print("=" * 70)
    print("PHASE 2D - SEMANTIC SIMILARITY RETRIEVAL")
    print("=" * 70)

    retriever = SemanticRetriever()

    print("\nSEARCH QUERY")
    print("-" * 70)
    print(args.query)

    results = retriever.search(
        query=args.query,
        top_k=args.top_k,
    )

    print("\nRETRIEVAL RESULTS")
    print("=" * 70)

    if not results:
        print("No results returned.")
        return

    for result in results:
        print(f"\nRank: {result['rank']}")
        print(f"Similarity: {result['similarity_score']:.4f}")
        print(f"Document ID: {result['document_id']}")
        print(f"Title: {result['title']}")
        print(f"Repository: {result['repository']}")
        print(f"Issue number: {result['issue_number']}")
        print(f"Created at: {result['created_at']}")
        print(f"Source: {result['source_url']}")

        labels = result["metadata"].get("labels", {})
        if labels:
            print(f"Labels: {labels}")

        prs = result["metadata"].get("verified_prs", [])
        if prs:
            print("Verified historical PRs:")
            for pr in prs[:3]:
                print(
                    f"  - PR #{pr.get('number')}: "
                    f"{pr.get('title', '')}"
                )

        print("-" * 70)

    print("\nPHASE 2D RETRIEVAL TEST COMPLETED.")


if __name__ == "__main__":
    main()
