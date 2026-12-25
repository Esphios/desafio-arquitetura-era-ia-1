"""A aplicação só chega aos modelos pelo gateway. Exige o compose no ar e o comando docker.

Se o projeto do compose tiver outro nome (`-p`), informe em COMPOSE_PROJECT_NAME.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
HELPDESK_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_ADMIN_URL", "http://localhost:8090")
GATEWAY_URL = os.environ.get("GATEWAY_PUBLIC_URL", "http://localhost:4000")

PROVIDER_KEYS = ["FAKE_OPENAI_KEY", "FAKE_ANTHROPIC_KEY", "sk-fake-openai", "sk-ant-fake"]
PHYSICAL_NAMES = ["gpt-fake", "claude-fake"]
LOGICAL_NAMES = {"ticket-classification", "reply-suggestion", "topics-report", "order-extraction"}
TICKET = {"ticket_id": "TK-00042",
          "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
PERIOD = {"start": "2026-08-01", "end": "2026-08-01"}


def compose(*args):
    result = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout


def setting(name):
    """Valor do ambiente ou do .env usado pelo compose."""
    if name in os.environ:
        return os.environ[name]
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == name:
            return value.strip()
    raise AssertionError(f"{name} não está no ambiente nem no .env")


@pytest.fixture(scope="module")
def services():
    return json.loads(compose("config", "--format", "json"))["services"]


def test_ambiente_do_app_sem_chaves_nem_nomes_fisicos():
    env = compose("exec", "-T", "app", "env")
    found = [word for word in PROVIDER_KEYS + PHYSICAL_NAMES if word in env]
    assert not found, f"o ambiente do app contém {found}"


def test_definicao_do_app_nao_recebe_chaves(services):
    app = services["app"]
    definition = json.dumps(app)
    found = [word for word in PROVIDER_KEYS + PHYSICAL_NAMES if word in definition]
    assert not found, f"a definição do app contém {found}"
    assert not app.get("env_file")
    assert not app.get("secrets") and not app.get("configs")
    # O único arquivo montado é a massa de tickets: nada que leve o .env para dentro.
    assert [volume["target"] for volume in app.get("volumes", [])] == ["/data"]


def test_postgres_sem_porta_publicada(services):
    assert "postgres" in services
    assert not services["postgres"].get("ports")


def test_gateway_oferece_as_capacidades_logicas():
    response = httpx.get(f"{GATEWAY_URL}/v1/models", timeout=10,
                         headers={"Authorization": f"Bearer {setting('GATEWAY_APP_KEY')}"})
    assert response.status_code == 200, response.text
    assert {model["id"] for model in response.json()["data"]} == LOGICAL_NAMES


def test_gateway_recusa_chamada_sem_chave():
    response = httpx.get(f"{GATEWAY_URL}/v1/models", timeout=10)
    assert response.status_code == 401


def wait_report(accepted):
    """A F3 é assíncrona: espera a tarefa terminar com sucesso."""
    assert accepted.status_code == 202, accepted.text
    for _ in range(120):
        status = httpx.get(f"{HELPDESK_URL}{accepted.headers['location']}", timeout=5)
        if status.status_code == 303:
            return
        assert status.json()["state"] in ("pending", "running"), status.text
        time.sleep(0.5)
    raise AssertionError("o relatório não terminou em 60 s")


@pytest.mark.parametrize("path, body, task, provider, model", [
    ("/tickets/classification", TICKET, "classify", "openai", "gpt-fake-large"),
    ("/tickets/reply-suggestion", TICKET, "suggest", "anthropic", "claude-fake-large"),
    ("/reports/topics", PERIOD, "topics", "anthropic", "claude-fake-large"),
    ("/tickets/extraction", TICKET, "extract", "openai", "gpt-fake-large"),
], ids=["f1", "f2", "f3", "f4"])
def test_feature_usa_o_modelo_large(path, body, task, provider, model):
    """Os simulados mini e large coincidem em F1 e F3: só o registro do provider os distingue."""
    httpx.post(f"{PROVIDER_URL}/admin/reset").raise_for_status()
    response = httpx.post(f"{HELPDESK_URL}{path}", json=body, timeout=35)
    if path == "/reports/topics":
        wait_report(response)
    else:
        assert response.status_code == 200, response.text
    calls = httpx.get(f"{PROVIDER_URL}/admin/calls", params={"last": 100}).json()
    calls = calls["calls"] if isinstance(calls, dict) else calls
    assert calls, "nenhuma chamada chegou ao provider"
    used = {(call["task"], call["provider"], call["model"], call["status"]) for call in calls}
    assert used == {(task, provider, model, 200)}
