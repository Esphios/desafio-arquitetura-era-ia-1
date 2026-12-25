"""Cria as chaves virtuais, sem passo manual, e marca o gateway como pronto.

A subida converge para os valores atuais do ambiente: chave igual mantém o gasto
acumulado (exceto nas de demonstração, que zeram); valor trocado revoga a chave antiga.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:4000"
MASTER = os.environ["LITELLM_MASTER_KEY"]

# Só o que a aplicação e o roteiro usam: nada de administração nem de rotas pass-through.
# A comparação é por prefixo: sem o "/v1", "/models" liberaria também generateContent e countTokens.
ROUTES = ["/chat/completions", "/v1/chat/completions", "/v1/models"]
# Só os nomes lógicos. Os destinos de fallback são escolhidos pelo router, depois da
# autorização, e por isso não podem ser pedidos diretamente.
CAPABILITIES = ["ticket-classification", "reply-suggestion", "topics-report", "order-extraction"]

# /key/update só mexe no que é enviado: o limite ausente vai como nulo, para que um que saiu daqui
# também saia da chave.
NO_LIMITS = dict.fromkeys(["max_budget", "budget_duration", "rpm_limit", "tpm_limit",
                           "max_parallel_requests"])
KEYS = [{**NO_LIMITS, "allowed_routes": ROUTES, **spec} for spec in [
    {"key": os.environ["GATEWAY_APP_KEY"], "key_alias": "application", "models": CAPABILITIES,
     "max_budget": 100, "budget_duration": "1mo"},
    {"key": os.environ["GATEWAY_BUDGET_KEY"], "key_alias": "demo-budget",
     "models": ["ticket-classification"], "max_budget": 0.0002},
    {"key": os.environ["GATEWAY_RPM_KEY"], "key_alias": "demo-rpm",
     "models": ["ticket-classification"], "rpm_limit": 3},
]]

def call(path, body=None):
    request = urllib.request.Request(BASE + path, body and json.dumps(body).encode(), {
        "Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def alias_of(key):
    try:
        return call("/key/info?" + urllib.parse.urlencode({"key": key}))["info"]["key_alias"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def delete(body):
    try:
        call("/key/delete", body)
    except urllib.error.HTTPError as error:
        if error.code != 404:  # nada a apagar
            raise


def wait_until_ready():
    for _ in range(600):
        try:
            with urllib.request.urlopen(BASE + "/health/readiness", timeout=2):
                return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("bootstrap: o gateway não ficou pronto")


wait_until_ready()
missing = []
for spec in KEYS:
    if alias_of(spec["key"]) != spec["key_alias"]:
        missing.append(spec)
        continue
    reset = {} if spec["key_alias"] == "application" else {"spend": 0}
    call("/key/update", {**spec, **reset})
    print("bootstrap: chave atualizada:", spec["key_alias"], flush=True)

# Primeiro apaga tudo o que ocupa o nome ou o valor, depois cria.
for spec in missing:
    delete({"key_aliases": [spec["key_alias"]]})
    delete({"keys": [spec["key"]]})
for spec in missing:
    call("/key/generate", spec)
    print("bootstrap: chave criada:", spec["key_alias"], flush=True)

with open("/tmp/keys-ready", "w"):
    pass
