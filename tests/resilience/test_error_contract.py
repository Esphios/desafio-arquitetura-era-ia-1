"""Contrato de erro da aplicação: 502 para resposta fora do contrato, 503 para gateway em falha.

Roda dentro do contêiner `app`, com um modelo de mentira no lugar do adaptador: o provider
simulado não sabe devolver JSON inválido.
"""
import json

from stack import UNAVAILABLE, compose

PROBE = '''
import asyncio
import json
from helpdesk import main, ports

class Fake:
    def __init__(self, answer):
        self.answer = answer
    def generate(self, task, content):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

class FakeStream(Fake):
    async def stream(self, task, content):
        answer = Fake.generate(self, task, content)
        if answer is not None:
            yield answer

class FakeBatch(Fake):
    async def generate(self, task, content):
        return Fake.generate(self, task, content)

FAKES = {"suggestion_model": FakeStream, "report_model": FakeBatch}


async def request(method, path, body=None):
    """Chama a aplicação por ASGI, sem cliente HTTP (a imagem não traz o httpx)."""
    sent = []
    payload = json.dumps(body).encode()

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
             "root_path": "", "headers": [(b"content-type", b"application/json")],
             "client": ("teste", 1), "server": ("teste", 80)}
    try:
        await main.app(scope, receive, send)
    except Exception:
        pass  # erro não tratado: o 500 já foi enviado antes de a exceção subir
    content = b"".join(m.get("body", b"") for m in sent[1:])
    headers = {key.decode(): value.decode() for key, value in sent[0]["headers"]}
    return sent[0]["status"], headers, content

ticket = {"ticket_id": "TK-1", "text": "meu pedido"}
day = {"start": "2026-08-01", "end": "2026-08-01"}

async def exchange(path, body):
    status, headers, content = await request("POST", path, body)
    if status == 202:  # F3: a falha aparece no status da tarefa
        for _ in range(100):
            status, _headers, content = await request("GET", headers["location"])
            if b"pending" not in content and b"running" not in content:
                break
            await asyncio.sleep(0.1)
    return [status, json.loads(content) if content.startswith(b"{") else None]

def probe(model, path, body, answer):
    setattr(main, model, FAKES.get(model, Fake)(answer))
    return asyncio.run(exchange(path, body))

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
        if name.startswith("f3"):
            # A F3 é assíncrona: a falha da tarefa vira `failed`, com motivo em português.
            assert status == 200 and body["state"] == "failed", f"{name}: {status} {body}"
            assert body["reason"] and "detalhe interno" not in body["reason"], name
        elif name.endswith("_indisponivel"):
            assert (status, body) == (503, UNAVAILABLE), name
        else:
            assert status == 502, f"{name}: {status}"
            assert set(body) == {"detail"} and isinstance(body["detail"], str), name
