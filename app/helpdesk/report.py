import json

from fastapi import HTTPException

from .ports import TextModel, TicketReader
from .schemas import PeriodInput, Topic, TopicsReport

TICKETS_PER_CALL = 150


def topics(period: PeriodInput, model: TextModel, reader: TicketReader) -> TopicsReport:
    if period.start > period.end:
        raise HTTPException(status_code=422, detail="A data inicial é posterior à data final")

    selected = reader.in_period(period.start, period.end)

    # O mês inteiro não cabe numa chamada: processa em lotes, um depois do outro.
    totals: dict[str, dict] = {}
    try:
        for first in range(0, len(selected), TICKETS_PER_CALL):
            batch = selected[first:first + TICKETS_PER_CALL]
            content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
            answer = json.loads(model.generate("topics", content))
            for item in answer["topics"]:
                current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
                current["count"] += item["count"]
                current["examples"] = (current["examples"] + item["examples"])[:3]
        items = [Topic(topic=name, **data) for name, data in totals.items()]
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(status_code=502, detail="Relatório de temas fora do formato esperado") from error

    items.sort(key=lambda t: (-t.count, t.topic))
    return TopicsReport(start=period.start, end=period.end, total_tickets=len(selected), topics=items)
