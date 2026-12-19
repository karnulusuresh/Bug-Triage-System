
from src.ingestion.ticket_loader import load_tickets


def test_load_tickets():

    tickets = load_tickets("data/raw/tickets.json")

    assert len(tickets) == 3

    assert tickets[0].company == "HackerRank"

    assert tickets[1].company == "Claude"

    assert tickets[2].company == "Visa"

    assert tickets[0].ticket_id == "HR001"
