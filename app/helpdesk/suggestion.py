from fastapi import HTTPException

from .ports import TextModel
from .schemas import ReplySuggestion, TicketInput


def suggest(ticket: TicketInput, model: TextModel) -> ReplySuggestion:
    text = model.generate("suggest", ticket.text)
    if not text:
        raise HTTPException(status_code=502, detail="O modelo não devolveu texto de sugestão")
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
