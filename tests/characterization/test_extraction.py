import pytest

ROUTE = "/tickets/extraction"

CASES = [
    # pedido com "#", sem produto
    ("TK-91001", "Meu pedido #481516 não chegou", "#481516", None),
    # pedido sem "#", com produto
    ("TK-91002", "O pedido 123456 do smartwatch veio quebrado", "#123456", "smartwatch"),
    # nota fiscal antes do pedido
    ("TK-91003", "Tenho aqui a nota fiscal 530720. A cafeteira elétrica veio quebrada, pedido #605065.",
     "#605065", "cafeteira elétrica"),
    # nota fiscal antes do pedido, pedido sem "#"
    ("TK-91004", "Nota fiscal 998877 em mãos, quero trocar o tênis de corrida do pedido 112233",
     "#112233", "tênis de corrida"),
    # sem pedido nem produto
    ("TK-91005", "Vocês têm loja física na minha cidade?", None, None),
    # produto sem pedido
    ("TK-91006", "Quero devolver o mouse sem fio que comprei", None, "mouse sem fio"),
]


@pytest.mark.parametrize("ticket_id,text,order_number,product", CASES, ids=[c[0] for c in CASES])
def test_extraction(client, ticket_id, text, order_number, product):
    response = client.post(ROUTE, json={"ticket_id": ticket_id, "text": text})

    assert response.status_code == 200
    assert response.json() == {"ticket_id": ticket_id, "order_number": order_number, "product": product}


def test_empty_ticket_id(client):
    response = client.post(ROUTE, json={"ticket_id": "", "text": "Meu pedido #605065"})

    assert response.status_code == 422
    assert response.json() == {"detail": [{
        "type": "string_too_short", "loc": ["body", "ticket_id"],
        "msg": "String should have at least 1 character", "input": "", "ctx": {"min_length": 1},
    }]}
