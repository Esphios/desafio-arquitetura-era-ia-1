"""Cria a chave virtual da aplicação, sem passo manual, e marca o gateway como pronto."""
import json
import os
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
MASTER = os.environ["LITELLM_MASTER_KEY"]
KEYS = [{"key": os.environ["GATEWAY_APP_KEY"], "key_alias": "application"}]


def post(path, body):
    request = urllib.request.Request(BASE + path, json.dumps(body).encode(), {
        "Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10):
        pass


def wait_until_ready():
    for _ in range(600):
        try:
            with urllib.request.urlopen(BASE + "/health/readiness", timeout=2):
                return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("bootstrap: o gateway não ficou pronto")


wait_until_ready()
for spec in KEYS:
    try:
        post("/key/generate", spec)
        print("bootstrap: chave criada:", spec["key_alias"], flush=True)
    except urllib.error.HTTPError as error:
        # A chave já existe no banco (volume mantido): volta à especificação.
        print("bootstrap: criação recusada:", spec["key_alias"], error.code, flush=True)
        post("/key/update", spec)
        print("bootstrap: chave atualizada:", spec["key_alias"], flush=True)

with open("/tmp/keys-ready", "w"):
    pass
