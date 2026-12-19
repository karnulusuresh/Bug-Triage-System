
from pydantic import BaseModel, Field
from typing import Optional


class Ticket(BaseModel):
    ticket_id: str
    company: str
    title: str
    description: str

    customer: Optional[str] = None
    created_at: Optional[str] = None
    status: Optional[str] = "Open"

    metadata: dict = Field(default_factory=dict)
