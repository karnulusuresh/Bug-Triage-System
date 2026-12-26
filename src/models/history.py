from pydantic import BaseModel, Field


class HistoricalBugMatch(BaseModel):
    rank: int
    issue_number: int | None = None
    title: str = ""
    repository: str = ""
    similarity_score: float

    created_at: str | None = None
    source_url: str = ""

    labels: dict = Field(default_factory=dict)
    verified_prs: list[dict] = Field(default_factory=list)


class HistoryRetrievalResult(BaseModel):
    issue_number: int
    search_query: str

    matches: list[HistoricalBugMatch] = Field(
        default_factory=list
    )

    confidence: float = Field(ge=0.0, le=1.0)
    review_required: bool = True
    review_reason: str = ""