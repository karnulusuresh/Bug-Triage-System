
from pydantic import BaseModel, Field


class OwnershipResult(BaseModel):
    issue_number: int

    suggested_team: str = "unknown"
    team_key: str = "unknown"

    matched_files: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)

    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    review_required: bool = True
    review_reason: str = (
        "Ownership suggestions require human review."
    )
