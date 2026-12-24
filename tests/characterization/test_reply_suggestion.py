import json
from pathlib import Path

import pytest

ROUTE = "/tickets/reply-suggestion"

# Cada sugestão leva cerca de 16 s: três tickets mantêm a suíte abaixo de 2 min.
CASES = json.loads((Path(__file__).parent / "expected" / "reply_suggestion.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["request"]["ticket_id"] for c in CASES])
def test_reply_suggestion(client, case):
    response = client.post(ROUTE, json=case["request"])

    assert response.status_code == 200
    assert response.json() == case["response"]


def test_empty_text(client):
    response = client.post(ROUTE, json={"ticket_id": "TK-92001", "text": ""})

    assert response.status_code == 422
    assert response.json() == {"detail": [{
        "type": "string_too_short", "loc": ["body", "text"],
        "msg": "String should have at least 1 character", "input": "", "ctx": {"min_length": 1},
    }]}
