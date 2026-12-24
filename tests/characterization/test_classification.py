import pytest

ROUTE = "/tickets/classification"

CASES = [
    ("TK-90001", "Meu pedido #481516 não chegou e já passou do prazo, urgente",
     "delivery", "high"),
    ("TK-90002", "Fui cobrado duas vezes no cartão pela mesma compra",
     "payment", "high"),
    ("TK-90003", "Gostaria de saber como faço para trocar a jaqueta corta-vento por outro tamanho",
     "exchange_return", "low"),
    ("TK-90004", "O liquidificador parou de funcionar depois de uma semana de uso",
     "product_defect", "medium"),
    ("TK-90005", "Vocês têm loja física na minha cidade? Tenho essa dúvida",
     "other", "low"),
    ("TK-90006", "O boleto venceu e preciso de outro",
     "payment", "medium"),
]


@pytest.mark.parametrize("ticket_id,text,category,priority", CASES, ids=[c[0] for c in CASES])
def test_classification(client, ticket_id, text, category, priority):
    response = client.post(ROUTE, json={"ticket_id": ticket_id, "text": text})

    assert response.status_code == 200
    assert response.json() == {"ticket_id": ticket_id, "category": category, "priority": priority}


def test_missing_text(client):
    response = client.post(ROUTE, json={"ticket_id": "TK-90001"})

    assert response.status_code == 422
    assert response.json() == {"detail": [{
        "type": "missing", "loc": ["body", "text"], "msg": "Field required",
        "input": {"ticket_id": "TK-90001"},
    }]}
