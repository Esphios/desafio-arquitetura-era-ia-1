"""Credencial ou base mandada pelo cliente é recusada e não vira destino no router."""
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from stack import GATEWAY_URL, TICKET, call_feature, calls, restart_gateway, setting

MESSAGES = [{"role": "user", "content": f"TASK: classify\n{TICKET['text']}"}]
BASE = "http://provider-fake:8090/openai/v1"
ATTEMPTS = {
    "api_key": {"api_key": "x0"},
    "api_base": {"api_base": BASE},
    "base_url": {"base_url": BASE},
    "fallbacks": {"fallbacks": [{"model": "ticket-classification", "api_key": "x0"}]},
    "extra_body": {"extra_body": {"api_key": "x0"}},
    "metadata": {"metadata": {"api_key": "x0"}},
    "lista_aninhada": {"opcoes": [{"destino": {"api_base": BASE}}]},
    "litellm_params": {"litellm_params": {"api_key": "x0"}},
    "extra_headers": {"extra_headers": {"Authorization": "Bearer x0"}},
    "headers": {"headers": {"x-api-key": "x0"}},
    "api_version": {"api_version": "x0"},
}


# Base na raiz do corpo é recusada pelo próprio LiteLLM, na autenticação, antes do hook.
NATIVE = {"api_base": 401, "base_url": 401}


def bearer(name):
    return {"Authorization": f"Bearer {setting(name)}"}


@pytest.fixture(autouse=True)
def router_limpo():
    """Um destino registrado por engano só sai do router com o reinício do gateway."""
    httpx.post(f"{GATEWAY_URL}/key/update", headers=bearer("LITELLM_MASTER_KEY"), timeout=10,
               json={"key": setting("GATEWAY_BUDGET_KEY"), "spend": 0}).raise_for_status()
    yield
    restart_gateway()


def chat(extra, key="GATEWAY_BUDGET_KEY"):
    body = {"model": "ticket-classification", "messages": MESSAGES, **extra}
    return httpx.post(f"{GATEWAY_URL}/chat/completions", json=body, headers=bearer(key), timeout=30)


def destinations():
    """Quantos destinos o router tem em cada grupo."""
    response = httpx.get(f"{GATEWAY_URL}/model/info", headers=bearer("LITELLM_MASTER_KEY"), timeout=10)
    response.raise_for_status()
    names = [model["model_name"] for model in response.json()["data"]]
    return {name: names.count(name) for name in names}


@pytest.mark.parametrize("name", ATTEMPTS)
def test_recusa_sem_chegar_ao_provider_nem_ao_router(name):
    before = len(calls())
    response = chat(ATTEMPTS[name])
    assert (response.status_code, len(calls()) - before, set(destinations().values())) \
        == (NATIVE.get(name, 400), 0, {1}), response.text


def test_depois_da_tentativa_a_aplicacao_segue_intacta():
    refused = chat({"api_key": "x0"}).status_code
    with ThreadPoolExecutor(5) as pool:
        statuses = list(pool.map(lambda _: call_feature("classify")[0].status_code, range(20)))
    unauthorized = sum(call["status"] == 401 for call in calls())
    assert (refused, statuses, unauthorized, set(destinations().values())) == (400, [200] * 20, 0, {1})


@pytest.mark.parametrize("key", ["GATEWAY_APP_KEY", "GATEWAY_BUDGET_KEY"])
def test_generate_content_com_credencial_do_cliente_e_recusado(key):
    before = len(calls())
    response = httpx.post(f"{GATEWAY_URL}/models/ticket-classification:generateContent", timeout=30,
                          headers=bearer(key),
                          json={"contents": [{"role": "user", "parts": [{"text": "oi"}]}],
                                "api_key": "x0"})
    assert response.status_code in (400, 401, 403), response.text
    assert len(calls()) == before
    assert set(destinations().values()) == {1}
