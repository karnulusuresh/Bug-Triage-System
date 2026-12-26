from typing import Literal
from pydantic import BaseModel, Field


class BugIntakeResult(BaseModel):
    issue_number: int

    summary: str
    category: str

    component: str = "unknown"

    severity: Literal[
        "critical", "high", "medium", "low", "unknown"
    ]

    symptoms: list[str] = Field(default_factory=list)
    error_messages: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)

    confidence: float = Field(ge=0.0, le=1.0)

    review_required: bool = True
    review_reason: str = ""