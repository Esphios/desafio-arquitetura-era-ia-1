"""Trocar o modelo físico: editar só a configuração e reiniciar só o gateway."""
import subprocess

from stack import ROOT, attempts, call_feature, compose, reset, restart_gateway

CONFIG = ROOT / "gateway" / "config.yaml"


def app_started_at():
    container = compose("ps", "-q", "app").strip()
    return subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", container],
                          capture_output=True, text=True, check=True, timeout=30).stdout


def test_troca_de_modelo_sem_reiniciar_a_aplicacao():
    original = CONFIG.read_bytes()
    head, marker, tail = original.partition(b"- model_name: ticket-classification\n")
    assert marker and b"openai/gpt-fake-large" in tail
    started = app_started_at()
    try:
        CONFIG.write_bytes(head + marker + tail.replace(b"openai/gpt-fake-large", b"openai/gpt-fake-mini", 1))
        restart_gateway()
        response, _ = call_feature("classify")
        assert response.status_code == 200, response.text
        assert attempts("classify") == [("openai", "gpt-fake-mini", 200)]
        assert app_started_at() == started
    finally:
        CONFIG.write_bytes(original)
        restart_gateway()
    reset()
    call_feature("classify")
    assert attempts("classify") == [("openai", "gpt-fake-large", 200)]
