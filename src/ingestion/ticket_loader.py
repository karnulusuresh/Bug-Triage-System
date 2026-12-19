
import json
from pathlib import Path

from src.models.ticket import Ticket


def load_tickets(file_path: str) -> list[Ticket]:

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(
            f"Ticket file not found: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError("Expected a JSON list of tickets.")

    tickets = []
    seen_ids = set()

    for index, item in enumerate(data):

        ticket = Ticket.model_validate(item)

        if ticket.ticket_id in seen_ids:
            raise ValueError(
                f"Duplicate ticket ID: {ticket.ticket_id}"
            )

        seen_ids.add(ticket.ticket_id)
        tickets.append(ticket)

    return tickets
