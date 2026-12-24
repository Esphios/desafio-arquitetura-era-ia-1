import os

from fastapi import FastAPI

from . import classification, extraction, report, suggestion
from .adapters.gateway import Gateway
from .schemas import (Classification, OrderData, PeriodInput, ReplySuggestion, TicketInput,
                      TopicsReport)
from .tickets import JsonlTicketReader

# Saída máxima das capacidades de texto longo.
MAX_OUTPUT_TOKENS = 2000

app = FastAPI(title="Helpdesk")

# Ponto de composição: lê o ambiente, monta os adaptadores e os entrega às features.
gateway = Gateway(os.environ["GATEWAY_URL"], os.environ["GATEWAY_APP_KEY"])
classification_model = gateway.model("ticket-classification")
suggestion_model = gateway.model("reply-suggestion", max_tokens=MAX_OUTPUT_TOKENS)
report_model = gateway.model("topics-report", max_tokens=MAX_OUTPUT_TOKENS)
extraction_model = gateway.model("order-extraction")
ticket_reader = JsonlTicketReader("/data/tickets.jsonl")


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
