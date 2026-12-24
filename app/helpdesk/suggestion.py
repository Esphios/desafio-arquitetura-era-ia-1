from .ports import TextModel
from .schemas import ReplySuggestion, TicketInput


def suggest(ticket: TicketInput, model: TextModel) -> ReplySuggestion:
    text = model.generate("suggest", ticket.text)
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
