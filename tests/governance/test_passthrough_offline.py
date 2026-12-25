"""Rotas pass-through sem base local (bedrock, vertex, langfuse), só em rede sem internet.

Sobe uma segunda cópia do gateway, numa rede interna, e a derruba no fim. Se a restrição de
rotas regredir, a chamada não tem como sair da máquina.
"""
import json
import os
import subprocess

from stack import ROOT, compose, setting

PROJECT = f"{os.environ.get('COMPOSE_PROJECT_NAME', ROOT.name)}-offline"
OFFLINE = ["-p", PROJECT, "-f", "compose.yaml", "-f", "tests/compose.offline.yaml"]
VIRTUAL_KEYS = ["GATEWAY_APP_KEY", "GATEWAY_BUDGET_KEY", "GATEWAY_RPM_KEY"]
ROUTES = ["/bedrock/model/ticket-classification/invoke", "/vertex_ai/v1/x", "/vertex-ai/v1/x",
          "/langfuse/api/public/ingestion"]

PROBE = '''
import base64, json, sys, urllib.error, urllib.request as u
keys, routes = json.loads(sys.argv[1]), json.loads(sys.argv[2])
body = json.dumps({"model": "ticket-classification", "max_tokens": 5,
                   "messages": [{"role": "user", "content": "oi"}]}).encode()
result = []
for name, key in keys.items():
    for route in routes:
        scheme = "Bearer " + key
        if route.startswith("/langfuse"):  # o cliente do Langfuse autentica por Basic
            scheme = "Basic " + base64.b64encode(("pk:" + key).encode()).decode()
        request = u.Request("http://127.0.0.1:4000" + route, body,
                            {"Authorization": scheme, "Content-Type": "application/json"})
        refused = False
        try:
            with u.urlopen(request, timeout=30) as response:
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
            refused = b"not allowed to call this route" in error.read()
        except Exception as error:
            status = type(error).__name__
        result.append([name, route, status, refused])
print(json.dumps(result))
'''


def internal_network():
    return subprocess.run(["docker", "network", "inspect", "-f", "{{.Internal}}", f"{PROJECT}_default"],
                          capture_output=True, text=True, check=True, timeout=30).stdout.strip()


def test_chaves_virtuais_nao_alcancam_passthrough_sem_base_local():
    try:
        compose(*OFFLINE, "up", "-d", "--build", "--wait", "gateway", timeout=400)
        assert internal_network() == "true", "sem rede interna, nenhuma chamada é feita"
        keys = {name: setting(name) for name in VIRTUAL_KEYS}
        output = compose(*OFFLINE, "exec", "-T", "gateway", "python", "-c", PROBE,
                         json.dumps(keys), json.dumps(ROUTES))
    finally:
        compose(*OFFLINE, "down", "-v")
    result = json.loads(output.strip().splitlines()[-1])
    assert len(result) == len(keys) * len(ROUTES)
    # Um 401 por credencial ausente não serviria: a recusa tem de ser pela rota.
    assert not [entry for entry in result if entry[2:] != [403, True]]
