import json

from fastapi import HTTPException

from .ports import TextModel
from .schemas import Classification, TicketInput

CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


async def classify(ticket: TicketInput, model: TextModel) -> Classification:
    try:
        data = json.loads(await model.generate("classify", ticket.text))
        result = Classification(ticket_id=ticket.ticket_id, category=data["category"],
                                priority=data["priority"])
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(status_code=502, detail="Classificação fora do formato esperado") from error
    if result.category not in CATEGORIES or result.priority not in PRIORITIES:
        raise HTTPException(status_code=502, detail="Classificação fora dos valores permitidos")
    return result
