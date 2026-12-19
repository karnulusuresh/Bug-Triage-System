
from rich.console import Console
from rich.table import Table

from src.ingestion.ticket_loader import load_tickets


console = Console()


def main():

    try:
        tickets = load_tickets("data/raw/tickets.json")

        table = Table(
            title="SUPPORT TRIAGE AGENT - TICKET INTAKE"
        )

        table.add_column("Ticket ID", style="cyan")
        table.add_column("Company", style="magenta")
        table.add_column("Title")
        table.add_column("Status", style="green")

        for ticket in tickets:
            table.add_row(
                ticket.ticket_id,
                ticket.company,
                ticket.title,
                ticket.status or "Open"
            )

        console.print(table)

        console.print(
            f"\nSuccessfully loaded {len(tickets)} tickets.",
            style="bold green"
        )

    except Exception as error:
        console.print(
            f"Error: {error}",
            style="bold red"
        )


if __name__ == "__main__":
    main()
