"""Chaves virtuais: o que cada uma pode, e recusas que não chegam ao provider."""
import time

import httpx
import pytest

from stack import GATEWAY_URL, TICKET, calls, compose, restart_gateway, setting

CHAT = f"{GATEWAY_URL}/chat/completions"
# O gasto chega ao banco cerca de 2 s depois da resposta, e a reserva feita antes da chamada também
# só é conciliada depois dela. Sem esperar, a chamada seguinte é recusada antes da hora e um gasto
# zerado volta.
SPEND_SETTLES = 3


def bearer(name):
    return {"Authorization": f"Bearer {setting(name)}"}


def info(name):
    response = httpx.get(f"{GATEWAY_URL}/key/info", params={"key": setting(name)},
                         headers=bearer("LITELLM_MASTER_KEY"), timeout=10)
    assert response.status_code == 200, response.text
    return response.json()["info"]


def chat(key, model="ticket-classification"):
    body = {"model": model, "messages": [{"role": "user", "content": f"TASK: classify\n{TICKET['text']}"}]}
    return httpx.post(CHAT, json=body, headers=bearer(key), timeout=30)


def until_refused(key, limit, pause=0):
    """Chama até a recusa; devolve (aceitas, resposta recusada). Confere o /admin/calls."""
    before, accepted = len(calls()), 0
    for _ in range(limit):
        response = chat(key)
        if response.status_code != 200:
            break
        accepted += 1
        time.sleep(pause)
    assert response.status_code == 429, f"sem recusa em {limit} chamadas: {response.text}"
    assert len(calls()) == before + accepted
    for _ in range(2):
        assert chat(key).status_code == 429
    assert len(calls()) == before + accepted, "a recusa chegou ao provider"
    return accepted, response


def test_aplicacao_nao_usa_a_chave_mestra():
    env = dict(line.partition("=")[::2] for line in compose("exec", "-T", "app", "env").splitlines())
    assert env["GATEWAY_APP_KEY"] != setting("LITELLM_MASTER_KEY")
    assert setting("LITELLM_MASTER_KEY") not in env.values()


def test_chave_da_aplicacao():
    key = info("GATEWAY_APP_KEY")
    assert (key["key_alias"], key["max_budget"], key["rpm_limit"]) == ("application", 100, None)
    assert key["budget_duration"] == "1mo"
    assert key["allowed_routes"]


def test_chaves_de_demonstracao():
    budget, rpm = info("GATEWAY_BUDGET_KEY"), info("GATEWAY_RPM_KEY")
    assert (budget["key_alias"], budget["max_budget"]) == ("demo-budget", 0.0002)
    assert (rpm["key_alias"], rpm["rpm_limit"]) == ("demo-rpm", 3)


@pytest.mark.parametrize("model", ["ticket-classification-equivalent", "ticket-classification-mini"])
def test_aplicacao_nao_pede_destino_de_fallback_direto(model):
    before = len(calls())
    response = chat("GATEWAY_APP_KEY", model)
    assert response.status_code in (401, 403), response.text
    assert len(calls()) == before


def test_aplicacao_nao_administra_o_gateway():
    response = httpx.post(f"{GATEWAY_URL}/key/generate", json={}, headers=bearer("GATEWAY_APP_KEY"),
                          timeout=10)
    assert response.status_code in (401, 403), response.text


def test_orcamento_recusa_antes_do_provider():
    time.sleep(SPEND_SETTLES)  # gasto de um teste anterior ainda por gravar
    for _ in range(2):
        httpx.post(f"{GATEWAY_URL}/key/update", headers=bearer("LITELLM_MASTER_KEY"), timeout=10,
                   json={"key": setting("GATEWAY_BUDGET_KEY"), "spend": 0}).raise_for_status()
        accepted, response = until_refused("GATEWAY_BUDGET_KEY", 5, SPEND_SETTLES)
        assert accepted == 2
        error = response.json()["error"]
        assert error["type"] == "budget_exceeded" and "Budget has been exceeded" in error["message"]


def test_limite_de_requisicoes_recusa_antes_do_provider():
    restart_gateway()  # janela de um minuto zerada
    for expected in (3, 0):  # a segunda volta, em seguida, já começa recusada
        accepted, response = until_refused("GATEWAY_RPM_KEY", 4)
        assert accepted == expected
        error = response.json()["error"]
        assert error["type"] == "throttling_error" and "Rate limit exceeded" in error["message"]
