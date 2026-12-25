import json
import logging
from collections.abc import AsyncIterator

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from .ports import ModelUnavailable, StreamingTextModel
from .schemas import TicketInput

# `X-Accel-Buffering: no` impede a borda de juntar os trechos antes de repassar.
HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def suggest(ticket: TicketInput, model: StreamingTextModel) -> StreamingResponse:
    chunks = model.stream("suggest", ticket.text)
    # O primeiro trecho vem antes do 200: falha até aqui ainda tem status de erro.
    first = await anext(chunks, None)
    if first is None:
        raise HTTPException(status_code=502, detail="O modelo não devolveu texto de sugestão")
    return StreamingResponse(_events(ticket.ticket_id, first, chunks),
                             media_type="text/event-stream", headers=HEADERS)


async def _events(ticket_id: str, first: str, rest: AsyncIterator[str]) -> AsyncIterator[str]:
    yield _data({"chunk": first})
    try:
        async for chunk in rest:
            yield _data({"chunk": chunk})
    except ModelUnavailable as error:
        logging.getLogger("uvicorn.error").warning("sugestão interrompida: %s", error)
        yield "event: error\n" + _data({"ticket_id": ticket_id, "message": "A geração foi interrompida"})
        return
    yield "event: end\n" + _data({"ticket_id": ticket_id})


def _data(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
