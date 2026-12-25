"""Cada feature em cada modo de falha, com os dois providers: nenhum 504, tudo dentro do limite."""
import pytest

import stack

pytestmark = pytest.mark.usefixtures("clean_provider")

ALL = ("classify", "suggest", "topics", "extract")
# Até a resposta (F1 e F4), até o primeiro trecho ou a recusa (F2) e até o estado final (F3).
LIMITS = {"classify": 15, "suggest": 15, "topics": 60, "extract": 15}
# Desfechos aceitos. Em `slow`, o mini de F1, F2 ou F3 pode responder dentro do prazo.
EXPECTED = {
    "error_500": {"classify": {503}, "suggest": {503}, "topics": {"failed"}, "extract": {503}},
    "error_429": {"classify": {503}, "suggest": {503}, "topics": {"failed"}, "extract": {503}},
    "timeout": {"classify": {503}, "suggest": {503}, "topics": {"failed"}, "extract": {503}},
    "slow": {"classify": {200, 503}, "suggest": {200, 503}, "topics": {200, "failed"},
             "extract": {503}},
    "midstream_error": {"classify": {503}, "suggest": {"error"}, "topics": {"failed"},
                        "extract": {503}},
}


@pytest.mark.parametrize("mode", EXPECTED)
def test_modo_de_falha_nos_dois_providers(mode):
    stack.fail("openai", mode)
    stack.fail("anthropic", mode)
    results = stack.call_features(*ALL)

    print(mode, {task: (r.status_code, round(elapsed, 1)) for task, (r, elapsed) in results.items()})
    for task, (response, elapsed) in results.items():
        assert response.status_code in EXPECTED[mode][task], f"{task}: {response.status_code} {response.text}"
        assert elapsed <= LIMITS[task], f"{task}: {elapsed:.1f} s"
        if response.status_code == 503:
            assert response.json() == stack.UNAVAILABLE
    if mode in ("timeout", "slow"):
        stack.restart_gateway()  # encerra as cadeias que o gateway ainda segue


def test_modo_normal_dentro_dos_limites():
    results = stack.call_features("classify", "extract")
    for task, limit in (("classify", 3), ("extract", 15)):
        response, elapsed = results[task]
        assert response.status_code == 200, response.text
        assert elapsed <= limit, f"{task}: {elapsed:.2f} s"
        print(f"{task} {elapsed:.2f} s")
