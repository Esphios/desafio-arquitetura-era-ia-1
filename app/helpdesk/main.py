import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import classification, extraction, report, suggestion
from .adapters.gateway import Gateway
from .jobs import MemoryJobs
from .ports import ModelUnavailable
from .schemas import (Classification, OrderData, PeriodInput, ReportJob, ReportStatus,
                      TicketInput, TopicsReport)
from .tickets import JsonlTicketReader

# Saída máxima das capacidades de texto longo.
MAX_OUTPUT_TOKENS = 2000
# Prazos em segundos. A borda desiste depois de 30 s sem receber nada.
SHORT_DEADLINE = 13  # F1, F4 e o primeiro trecho da F2, com o cliente esperando
# Um lote da F3: cabe a cadeia inteira do gateway (3 destinos x 13 s).
BATCH_DEADLINE = 50

app = FastAPI(title="Helpdesk")

# Ponto de composição: lê o ambiente, monta os adaptadores e os entrega às features.
gateway = Gateway(os.environ["GATEWAY_URL"], os.environ["GATEWAY_APP_KEY"])
classification_model = gateway.model("ticket-classification", SHORT_DEADLINE)
suggestion_model = gateway.streaming_model("reply-suggestion", SHORT_DEADLINE,
                                           max_tokens=MAX_OUTPUT_TOKENS)
report_model = gateway.model("topics-report", BATCH_DEADLINE, max_tokens=MAX_OUTPUT_TOKENS)
extraction_model = gateway.model("order-extraction", SHORT_DEADLINE)
ticket_reader = JsonlTicketReader("/data/tickets.jsonl")
report_jobs = MemoryJobs()


@app.exception_handler(ModelUnavailable)
def model_unavailable(_request: Request, error: ModelUnavailable) -> JSONResponse:
    # A causa fica no log; o cliente não recebe mensagem interna.
    logging.getLogger("uvicorn.error").warning("modelo indisponível: %s", error)
    detail = "O modelo de IA está indisponível no momento. Tente novamente em instantes."
    return JSONResponse(status_code=503, content={"detail": detail})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
async def classify_ticket(ticket: TicketInput) -> Classification:
    return await classification.classify(ticket, classification_model)


@app.post("/tickets/reply-suggestion")
async def suggest_reply(ticket: TicketInput) -> StreamingResponse:
    return await suggestion.suggest(ticket, suggestion_model)


@app.post("/tickets/extraction")
async def extract_order_data(ticket: TicketInput) -> OrderData:
    return await extraction.extract(ticket, extraction_model)


@app.post("/reports/topics", status_code=202)
async def request_topics_report(period: PeriodInput) -> Response:
    job = report.start(period, report_jobs, report_model, ticket_reader)
    headers = {"Location": f"/reports/topics/status/{job.id}", "Retry-After": "5"}
    return Response(status_code=202, headers=headers)


def find_job(job_id: str) -> ReportJob:
    job = report_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    return job


@app.get("/reports/topics/status/{job_id}", response_model=ReportStatus,
         response_model_exclude_none=True)
async def topics_report_status(job_id: str):
    job = find_job(job_id)
    if job.state == "done":
        return Response(status_code=303, headers={"Location": f"/reports/topics/{job.id}"})
    return ReportStatus(state=job.state, progress=f"{job.done}/{job.total}", reason=job.reason)


@app.get("/reports/topics/{job_id}")
async def topics_report_result(job_id: str) -> TopicsReport:
    result = find_job(job_id).result
    if result is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    return result
