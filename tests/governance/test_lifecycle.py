"""As chaves sobrevivem ao reinício e a subida converge para o valor atual do ambiente."""
import httpx

from stack import GATEWAY_URL, call_feature, compose, restart_gateway, setting, wait_gateway

KEYS = ["GATEWAY_APP_KEY", "GATEWAY_BUDGET_KEY", "GATEWAY_RPM_KEY"]


def accepted(value):
    response = httpx.get(f"{GATEWAY_URL}/v1/models", timeout=10,
                         headers={"Authorization": f"Bearer {value}"})
    assert response.status_code in (200, 401), response.text
    return response.status_code == 200


def test_chaves_sobrevivem_ao_reinicio_do_gateway():
    restart_gateway()
    assert all(accepted(setting(name)) for name in KEYS)
    response, _ = call_feature("classify")
    assert response.status_code == 200, response.text


def test_trocar_o_valor_das_chaves_mantendo_o_volume():
    current = {name: setting(name) for name in KEYS}
    rotated = {name: f"{value}-novo" for name, value in current.items()}
    try:
        compose("up", "-d", "--wait", "gateway", env=rotated)
        assert all(accepted(value) for value in rotated.values())
        assert not any(accepted(value) for value in current.values())
    finally:
        compose("up", "-d", "gateway")
        wait_gateway()
    assert all(accepted(value) for value in current.values())
    assert not any(accepted(value) for value in rotated.values())


# (orçamento, período do orçamento, requisições, tokens e paralelismo) que cada chave deve ter.
LIMITS = ("max_budget", "budget_duration", "rpm_limit", "tpm_limit", "max_parallel_requests")
EXPECTED = {"GATEWAY_APP_KEY": (100, "1mo", None, None, None),
            "GATEWAY_BUDGET_KEY": (0.0002, None, None, None, None),
            "GATEWAY_RPM_KEY": (None, None, 3, None, None)}


def update(name, values):
    httpx.post(f"{GATEWAY_URL}/key/update", json={"key": setting(name), **values}, timeout=10,
               headers={"Authorization": f"Bearer {setting('LITELLM_MASTER_KEY')}"}).raise_for_status()


def limits(name):
    response = httpx.get(f"{GATEWAY_URL}/key/info", params={"key": setting(name)}, timeout=10,
                         headers={"Authorization": f"Bearer {setting('LITELLM_MASTER_KEY')}"})
    response.raise_for_status()
    return tuple(response.json()["info"][field] for field in LIMITS)


def test_subida_remove_limites_que_sairam_da_especificacao():
    stray = dict(zip(LIMITS, (7, "1d", 9, 9, 9)))
    try:
        for name in KEYS:
            update(name, stray)
        restart_gateway()
        assert {name: limits(name) for name in KEYS} == EXPECTED
    finally:
        for name, values in EXPECTED.items():
            update(name, dict(zip(LIMITS, values)))
