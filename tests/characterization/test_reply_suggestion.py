import json
from pathlib import Path

import pytest

ROUTE = "/tickets/reply-suggestion"

# Cada sugestão leva cerca de 16 s: três tickets mantêm a suíte abaixo de 2 min.
CASES = json.loads((Path(__file__).parent / "expected" / "reply_suggestion.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["request"]["ticket_id"] for c in CASES])
def test_reply_suggestion(client, case):
    response = client.post(ROUTE, json=case["request"])

    # A F2 passou a ser streaming: os trechos concatenados são o mesmo texto de antes.
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [block.split("\n") for block in response.text.strip().split("\n\n")]
    assert events[-1][0] == "event: end"
    end = json.loads(events[-1][1].removeprefix("data: "))
    chunks = [json.loads(block[0].removeprefix("data: "))["chunk"] for block in events[:-1]]
    assert {**end, "suggestion": "".join(chunks)} == case["response"]


def test_empty_text(client):
    response = client.post(ROUTE, json={"ticket_id": "TK-92001", "text": ""})

    assert response.status_code == 422
    assert response.json() == {"detail": [{
        "type": "string_too_short", "loc": ["body", "text"],
        "msg": "String should have at least 1 character", "input": "", "ctx": {"min_length": 1},
    }]}
