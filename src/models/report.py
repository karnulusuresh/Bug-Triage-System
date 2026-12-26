
from pydantic import BaseModel, Field

from src.models.triage import BugIntakeResult
from src.models.investigation import CodeInvestigationResult
from src.models.history import HistoryRetrievalResult
from src.models.ownership import OwnershipResult


class TriageReport(BaseModel):
    issue_number: int

    # Outputs from the four previous agents
    intake: BugIntakeResult
    investigation: CodeInvestigationResult
    history: HistoryRetrievalResult
    ownership: OwnershipResult

    # Overall triage assessment
    overall_confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0
    )

    review_required: bool = True

    review_reasons: list[str] = Field(
        default_factory=list
    )

    recommended_next_steps: list[str] = Field(
        default_factory=list
    )
