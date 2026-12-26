from src.retrieval.semantic_retriever import SemanticRetriever
from src.models.history import (
    HistoryRetrievalResult,
    HistoricalBugMatch,
)


class HistoryRetrievalAgent:

    def __init__(self, retriever=None):
        self.retriever = retriever or SemanticRetriever()

    @staticmethod
    def _get(data, key, default=None):
        if isinstance(data, dict):
            return data.get(key, default)

        return getattr(data, key, default)

    def build_query(self, bug_intake, investigation):

        parts = [
            self._get(bug_intake, "summary", ""),
            self._get(bug_intake, "category", ""),
            self._get(bug_intake, "component", ""),
            self._get(investigation, "summary", ""),
            self._get(
                investigation,
                "likely_affected_area",
                "",
            ),
        ]

        parts.extend(
            self._get(bug_intake, "symptoms", []) or []
        )

        parts.extend(
            self._get(bug_intake, "keywords", []) or []
        )

        parts.extend(
            self._get(investigation, "findings", []) or []
        )

        return " ".join(
            str(part).strip()
            for part in parts
            if part and str(part).strip()
        )

    def run(
        self,
        issue_number,
        bug_intake,
        investigation,
        top_k=5,
    ):

        query = self.build_query(
            bug_intake,
            investigation,
        )

        if not query.strip():
            raise ValueError(
                "Unable to build a historical retrieval query."
            )

        results = self.retriever.search(
        query=query,
        top_k=min(top_k + 1, self.retriever.index.ntotal),
        )

        results = [
            result
            for result in results
            if result.get("issue_number") != issue_number
            ][:top_k]

        for rank, result in enumerate(results, start=1):
            result["rank"] = rank

        matches = []

        for result in results:

            metadata = result.get("metadata", {})

            matches.append(
                HistoricalBugMatch(
                    rank=result["rank"],
                    issue_number=result.get("issue_number"),
                    title=result.get("title", ""),
                    repository=result.get("repository", ""),
                    similarity_score=result["similarity_score"],
                    created_at=result.get("created_at"),
                    source_url=result.get("source_url", ""),
                    labels=(
                        metadata.get("labels", {})
                        if isinstance(metadata.get("labels", {}), dict)
                        else {}
                    ),
                    verified_prs=metadata.get("verified_prs", []),
                )
            )

        if not matches:
            confidence = 0.0
            review_required = True
            review_reason = "No historical matches were retrieved."

        else:
            confidence = round(
                matches[0].similarity_score,
                4,
            )

            review_required = True
            review_reason = (
                "Historical similarity is supporting evidence, "
                "not confirmation of the current bug's root cause."
            )

        return HistoryRetrievalResult(
            issue_number=issue_number,
            search_query=query,
            matches=matches,
            confidence=confidence,
            review_required=review_required,
            review_reason=review_reason,
        )