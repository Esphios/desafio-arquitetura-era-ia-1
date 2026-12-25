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
