"""Rotas pass-through do gateway: fechadas para as chaves virtuais e sem base externa."""
import httpx

from stack import GATEWAY_URL, calls, compose, setting

VIRTUAL_KEYS = ["GATEWAY_APP_KEY", "GATEWAY_BUDGET_KEY", "GATEWAY_RPM_KEY"]
ROUTES = ["/anthropic/v1/messages", "/openai/v1/chat/completions", "/openai_passthrough/v1/chat/completions",
          "/gemini/v1beta/models/x:generateContent", "/cohere/v1/chat", "/mistral/v1/chat/completions",
          "/bedrock/model/x/invoke", "/vertex_ai/v1/x"]


def bases():
    env = compose("exec", "-T", "gateway", "env")
    return dict(line.partition("=")[::2] for line in env.splitlines() if "_API_BASE=" in line)


def test_bases_dos_providers_nao_apontam_para_fora():
    env = bases()
    assert env.get("OPENAI_API_BASE", "").startswith("http://provider-fake:8090/")
    assert env.get("ANTHROPIC_API_BASE", "").startswith("http://provider-fake:8090/")
    outside = {name: url for name, url in env.items()
               if not url.startswith(("http://provider-fake:8090/", "http://127.0.0.1:9"))}
    assert not outside


def test_chaves_virtuais_nao_alcancam_passthrough():
    # Trava: sem base interna, nenhuma chamada é feita, para nunca chegar ao endereço externo.
    test_bases_dos_providers_nao_apontam_para_fora()
    before = len(calls())
    reached = []
    for key in VIRTUAL_KEYS:
        for route in ROUTES:
            response = httpx.post(f"{GATEWAY_URL}{route}", timeout=30,
                                  headers={"Authorization": f"Bearer {setting(key)}"},
                                  # Modelo permitido à chave: a recusa tem de ser pela rota.
                                  json={"model": "ticket-classification", "max_tokens": 5,
                                        "messages": [{"role": "user", "content": "oi"}]})
            if response.status_code not in (401, 403):
                reached.append(f"{key} {route} {response.status_code}")
    assert not reached
    assert len(calls()) == before
