import asyncio
import json
import logging

from fastapi import HTTPException

from .ports import AsyncTextModel, ModelUnavailable, ReportJobs, TicketReader
from .schemas import PeriodInput, ReportJob, Topic, TopicsReport

TICKETS_PER_CALL = 150
# O mês inteiro são 34 lotes: cabem numa única leva.
PARALLEL_CALLS = 34
# Prazo da tarefa toda, contado do aceite: o cliente precisa ver `failed` em até 60 s.
DEADLINE = 55


def start(period: PeriodInput, jobs: ReportJobs, model: AsyncTextModel,
          reader: TicketReader) -> ReportJob:
    if period.start > period.end:
        raise HTTPException(status_code=422, detail="A data inicial é posterior à data final")
    job = jobs.create(period)
    jobs.spawn(generate(job, model, reader))
    return job


async def generate(job: ReportJob, model: AsyncTextModel, reader: TicketReader, *,
                   deadline: float = DEADLINE, parallel: int = PARALLEL_CALLS) -> None:
    """Leva a tarefa a `done` ou a `failed`: nenhuma exceção a deixa em `running`."""
    limit = asyncio.timeout(deadline)
    try:
        async with limit:
            job.result = await _build(job, model, reader, parallel)
        job.state = "done"
    except Exception as error:
        cause = error.exceptions[0] if isinstance(error, ExceptionGroup) else error
        if limit.expired():
            job.reason = f"O relatório não ficou pronto no prazo de {deadline} segundos"
        elif isinstance(cause, ModelUnavailable):
            job.reason = "O modelo de IA está indisponível no momento. Tente novamente em instantes."
        elif isinstance(cause, (ValueError, TypeError, KeyError)):
            job.reason = "Relatório de temas fora do formato esperado"
        else:
            job.reason = "Erro inesperado ao gerar o relatório"
        job.state = "failed"
        # A causa fica no log; o cliente não recebe mensagem interna.
        logging.getLogger("uvicorn.error").warning("relatório %s falhou: %r", job.id, cause)


async def _build(job: ReportJob, model: AsyncTextModel, reader: TicketReader,
                 parallel: int) -> TopicsReport:
    job.state = "running"
    # A leitura do arquivo sai do event loop para o status continuar respondendo.
    selected = await asyncio.to_thread(reader.in_period, job.period.start, job.period.end)
    job.total = len(selected)
    slots = asyncio.Semaphore(parallel)

    async def summarize(batch: list[dict]) -> list[Topic]:
        async with slots:
            content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
            answer = json.loads(await model.generate("topics", content))
            items = [Topic(topic=i["topic"], count=i["count"], examples=i["examples"])
                     for i in answer["topics"]]
        job.done += len(batch)
        return items

    # Se um lote falha, o TaskGroup cancela os outros: nenhum lote novo é enviado.
    async with asyncio.TaskGroup() as group:
        batches = [group.create_task(summarize(selected[first:first + TICKETS_PER_CALL]))
                   for first in range(0, len(selected), TICKETS_PER_CALL)]

    # Soma na ordem original dos lotes, não na ordem em que terminaram.
    totals: dict[str, Topic] = {}
    for batch in batches:
        for item in batch.result():
            current = totals.setdefault(item.topic, Topic(topic=item.topic, count=0, examples=[]))
            current.count += item.count
            current.examples = (current.examples + item.examples)[:3]
    return TopicsReport(start=job.period.start, end=job.period.end, total_tickets=len(selected),
                        topics=sorted(totals.values(), key=lambda t: (-t.count, t.topic)))
