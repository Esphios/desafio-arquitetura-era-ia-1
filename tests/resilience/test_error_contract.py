"""Contrato de erro da aplicação: 502 para resposta fora do contrato, 503 para gateway em falha.

Roda dentro do contêiner `app`, com um modelo de mentira no lugar do adaptador: o provider
simulado não sabe devolver JSON inválido.
"""
import json

from stack import UNAVAILABLE, compose

PROBE = '''
import json
from fastapi.testclient import TestClient
from helpdesk import main, ports

class Fake:
    def __init__(self, answer):
        self.answer = answer
    def generate(self, task, content):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

client = TestClient(main.app, raise_server_exceptions=False)
ticket = {"ticket_id": "TK-1", "text": "meu pedido"}
day = {"start": "2026-08-01", "end": "2026-08-01"}

def probe(model, path, body, answer):
    setattr(main, model, Fake(answer))
    response = client.post(path, json=body)
    return [response.status_code, response.json() if response.status_code >= 500 and
            response.headers["content-type"].startswith("application/json") else None]

f1 = ("classification_model", "/tickets/classification", ticket)
f2 = ("suggestion_model", "/tickets/reply-suggestion", ticket)
f3 = ("report_model", "/reports/topics", day)
f4 = ("extraction_model", "/tickets/extraction", ticket)
invalid = {
    "f1_nao_json": (*f1, "desculpe"),
    "f1_lista": (*f1, "[]"),
    "f2_vazio": (*f2, None),
    "f3_nao_json": (*f3, "desculpe"),
    "f3_sem_temas": (*f3, "{}"),
    "f4_nao_json": (*f4, "{"),
    "f4_pedido_numero": (*f4, '{"order_number": 481516, "product": null}'),
    "f4_produto_lista": (*f4, '{"order_number": null, "product": []}'),
}
result = {name: probe(*case) for name, case in invalid.items()}
error = getattr(ports, "ModelUnavailable", RuntimeError)("detalhe interno do gateway")
for name, feature in {"f1": f1, "f2": f2, "f3": f3, "f4": f4}.items():
    result[name + "_indisponivel"] = probe(*feature, error)
print(json.dumps(result, ensure_ascii=False))
'''


def test_erros_da_aplicacao():
    output = compose("exec", "-T", "app", "python", "-c", PROBE)
    result = json.loads(output.strip().splitlines()[-1])
    for name, (status, body) in result.items():
        if name.endswith("_indisponivel"):
            assert (status, body) == (503, UNAVAILABLE), name
        else:
            assert status == 502, f"{name}: {status}"
            assert set(body) == {"detail"} and isinstance(body["detail"], str), name
