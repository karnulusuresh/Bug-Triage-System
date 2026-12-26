
from pydantic import BaseModel, Field


class SuspectedFile(BaseModel):
    path: str
    reason: str
    evidence: str = ""


class CodeInvestigationResult(BaseModel):
    issue_number: int
    summary: str
    likely_affected_area: str = "unknown"

    suspected_files: list[SuspectedFile] = Field(
        default_factory=list
    )

    findings: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)

    confidence: float = Field(ge=0.0, le=1.0)
    review_required: bool = True
    review_reason: str = ""
