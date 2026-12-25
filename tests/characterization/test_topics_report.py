import json
import time
from pathlib import Path

ROUTE = "/reports/topics"

TWO_DAYS = json.loads((Path(__file__).parent / "expected" / "topics_report.json").read_text(encoding="utf-8"))


def report_of(client, start, end):
    """A F3 passou a ser assíncrona: pede, espera o 303 e busca o resultado."""
    accepted = client.post(ROUTE, json={"start": start, "end": end})
    assert accepted.status_code == 202
    for _ in range(120):
        status = client.get(accepted.headers["location"])
        if status.status_code == 303:
            return client.get(status.headers["location"])
        assert status.json()["state"] in ("pending", "running"), status.text
        time.sleep(0.5)
    raise AssertionError("o relatório não terminou em 60 s")


def test_report_of_two_days_in_two_batches(client):
    # 274 tickets, acima dos 150 de um lote.
    response = report_of(client, "2026-08-01", "2026-08-02")

    assert response.status_code == 200
    assert response.json() == TWO_DAYS


def test_report_of_period_without_tickets(client):
    response = report_of(client, "2026-07-01", "2026-07-31")

    assert response.status_code == 200
    assert response.json() == {"start": "2026-07-01", "end": "2026-07-31", "total_tickets": 0, "topics": []}


def test_start_after_end(client):
    response = client.post(ROUTE, json={"start": "2026-08-31", "end": "2026-08-01"})

    assert response.status_code == 422
    assert response.json() == {"detail": "A data inicial é posterior à data final"}


def test_invalid_date(client):
    response = client.post(ROUTE, json={"start": "agosto", "end": "2026-08-31"})

    assert response.status_code == 422
    assert response.json() == {"detail": [{
        "type": "date_from_datetime_parsing", "loc": ["body", "start"],
        "msg": "Input should be a valid date or datetime, input is too short",
        "input": "agosto", "ctx": {"error": "input is too short"},
    }]}
