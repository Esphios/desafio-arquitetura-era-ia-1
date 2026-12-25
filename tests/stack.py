"""Apoio dos testes que rodam contra o compose no ar (resiliência e governança).

Se o projeto do compose tiver outro nome (`-p`), informe em COMPOSE_PROJECT_NAME.
"""
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
HELPDESK_URL = os.environ.get("HELPDESK_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_ADMIN_URL", "http://localhost:8090")
GATEWAY_URL = os.environ.get("GATEWAY_PUBLIC_URL", "http://localhost:4000")

TICKET = {"ticket_id": "TK-00042",
          "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
# Um dia com menos de 150 tickets: um único lote.
ONE_BATCH = {"start": "2026-08-01", "end": "2026-08-01"}
FEATURES = {
    "classify": ("/tickets/classification", TICKET),
    "suggest": ("/tickets/reply-suggestion", TICKET),
    "topics": ("/reports/topics", ONE_BATCH),
    "extract": ("/tickets/extraction", TICKET),
}
UNAVAILABLE = {"detail": "O modelo de IA está indisponível no momento. Tente novamente em instantes."}

GPT = ("openai", "gpt-fake-large")
CLAUDE = ("anthropic", "claude-fake-large")
GPT_MINI = ("openai", "gpt-fake-mini")
CLAUDE_MINI = ("anthropic", "claude-fake-mini")


def compose(*args, env=None, timeout=180):
    result = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", timeout=timeout,
                            env={**os.environ, **(env or {})})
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


def wait_gateway():
    compose("up", "-d", "--wait", "--no-recreate", "gateway")


def restart_gateway():
    compose("restart", "gateway")
    wait_gateway()


def reset():
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()


def fail(provider, mode, model=None):
    body = {"provider": provider, "mode": mode, **({"model": model} if model else {})}
    httpx.post(f"{PROVIDER_URL}/admin/failures", json=body, timeout=10).raise_for_status()


def calls():
    """Chamadas registradas no provider, da mais antiga para a mais nova."""
    response = httpx.get(f"{PROVIDER_URL}/admin/calls", params={"last": 1000}, timeout=10).json()
    items = response["calls"] if isinstance(response, dict) else response
    return sorted(items, key=lambda call: (call["ts"], call["id"]))


def attempts(task):
    """[(provider, modelo, status)] de uma tarefa, na ordem em que chegaram."""
    return [(c["provider"], c["model"], c["status"]) for c in calls() if c["task"] == task]


def seconds_between(first, second):
    return (datetime.fromisoformat(second["ts"].replace("Z", "+00:00"))
            - datetime.fromisoformat(first["ts"].replace("Z", "+00:00"))).total_seconds()


def call_feature(task):
    path, body = FEATURES[task]
    started = time.monotonic()
    response = httpx.post(f"{HELPDESK_URL}{path}", json=body, timeout=40)
    return response, time.monotonic() - started


def call_features(*tasks):
    """Uma requisição por feature, em paralelo: {tarefa: (resposta, segundos)}."""
    with ThreadPoolExecutor(len(tasks)) as pool:
        return dict(zip(tasks, pool.map(call_feature, tasks)))
