import json
import re

from fastapi import HTTPException

from .ports import TextModel
from .schemas import OrderData, TicketInput

ORDER_FORMAT = re.compile(r"^#\d{6}$")


async def extract(ticket: TicketInput, model: TextModel) -> OrderData:
    try:
        data = json.loads(await model.generate("extract", ticket.text))
        result = OrderData(ticket_id=ticket.ticket_id, order_number=data.get("order_number"),
                           product=data.get("product"))
    except (ValueError, TypeError, AttributeError) as error:
        raise HTTPException(status_code=502, detail="Extração fora do formato esperado") from error
    if result.order_number is not None and not ORDER_FORMAT.match(result.order_number):
        raise HTTPException(status_code=502, detail="Número de pedido em formato inválido")
    return result
