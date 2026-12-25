"""Das rotas de modelo, a chave virtual alcança o chat e a listagem, e nada mais."""
import httpx
import pytest

from stack import GATEWAY_URL, calls, setting

ROUTES = [f"{prefix}/ticket-classification:{method}"
          for prefix in ("/models", "/v1beta/models")
          for method in ("generateContent", "streamGenerateContent", "countTokens")]


@pytest.mark.parametrize("key", ["GATEWAY_APP_KEY", "GATEWAY_BUDGET_KEY", "GATEWAY_RPM_KEY"])
def test_chave_virtual_nao_gera_nem_conta_tokens_pelas_rotas_de_modelos(key):
    before = len(calls())
    reached = []
    for route in ROUTES:
        response = httpx.post(f"{GATEWAY_URL}{route}", timeout=30,
                              headers={"Authorization": f"Bearer {setting(key)}"},
                              json={"contents": [{"role": "user", "parts": [{"text": "oi"}]}]})
        if response.status_code not in (401, 403):
            reached.append(f"{route} {response.status_code}")
    assert not reached
    assert len(calls()) == before
