import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import classification, extraction, report, suggestion
from .adapters.gateway import Gateway
from .ports import ModelUnavailable
from .schemas import (Classification, OrderData, PeriodInput, ReplySuggestion, TicketInput,
                      TopicsReport)
from .tickets import JsonlTicketReader

# Saída máxima das capacidades de texto longo.
MAX_OUTPUT_TOKENS = 2000
# Prazo total de cada chamada, em segundos. A borda desiste aos 30 s.
SHORT_DEADLINE = 13  # F1 e F4, com o cliente esperando
# F2 e F3 ainda são síncronas: a sugestão no large leva cerca de 16 s.
LONG_DEADLINE = 25

app = FastAPI(title="Helpdesk")

# Ponto de composição: lê o ambiente, monta os adaptadores e os entrega às features.
gateway = Gateway(os.environ["GATEWAY_URL"], os.environ["GATEWAY_APP_KEY"])
classification_model = gateway.model("ticket-classification", SHORT_DEADLINE)
suggestion_model = gateway.model("reply-suggestion", LONG_DEADLINE, max_tokens=MAX_OUTPUT_TOKENS)
report_model = gateway.model("topics-report", LONG_DEADLINE, max_tokens=MAX_OUTPUT_TOKENS)
extraction_model = gateway.model("order-extraction", SHORT_DEADLINE)
ticket_reader = JsonlTicketReader("/data/tickets.jsonl")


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
def classify_ticket(ticket: TicketInput) -> Classification:
    return classification.classify(ticket, classification_model)


@app.post("/tickets/reply-suggestion")
def suggest_reply(ticket: TicketInput) -> ReplySuggestion:
    return suggestion.suggest(ticket, suggestion_model)


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extraction.extract(ticket, extraction_model)


@app.post("/reports/topics")
def topics_report(period: PeriodInput) -> TopicsReport:
    return report.topics(period, report_model, ticket_reader)
