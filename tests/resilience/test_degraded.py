"""Falhas mais largas: os dois large, timeout e os dois providers inteiros."""
from stack import (CLAUDE, CLAUDE_MINI, GPT, GPT_MINI, UNAVAILABLE, attempts, call_features,
                   calls, fail, restart_gateway)

ALL = ("classify", "suggest", "topics", "extract")


def test_dois_large_fora_usam_o_mini_e_a_extracao_recusa():
    fail(GPT[0], "error_500", GPT[1])
    fail(CLAUDE[0], "error_500", CLAUDE[1])
    results = call_features(*ALL)

    gpt, claude = [(*GPT, 500)] * 2, [(*CLAUDE, 500)] * 2
    assert attempts("classify") == gpt + claude + [(*GPT_MINI, 200)]
    assert attempts("suggest") == claude + gpt + [(*CLAUDE_MINI, 200)]
    assert attempts("topics") == claude + gpt + [(*CLAUDE_MINI, 200)]
    assert attempts("extract") == gpt + claude
    for task in ("classify", "suggest", "topics"):
        assert results[task][0].status_code == 200, f"{task}: {results[task][0].text}"
    response = results["extract"][0]
    assert (response.status_code, response.json()) == (503, UNAVAILABLE)


def test_primario_em_timeout_nas_features_sincronas():
    fail(GPT[0], "timeout", GPT[1])
    for task, (response, elapsed) in call_features("classify", "extract").items():
        assert response.status_code == 200, f"{task}: {response.status_code} {response.text}"
        assert elapsed <= 15, f"{task}: {elapsed:.1f} s"
        assert [(c["provider"], c["model"]) for c in calls() if c["task"] == task] == [GPT, CLAUDE]


def test_dois_providers_em_timeout_viram_503():
    fail("openai", "timeout")
    fail("anthropic", "timeout")
    for task, (response, elapsed) in call_features(*ALL).items():
        assert (response.status_code, response.json()) == (503, UNAVAILABLE), f"{task}: {response.text}"
        # F2 e F3 ainda são síncronas: basta responder antes dos 30 s da borda.
        limit = 15 if task in ("classify", "extract") else 29
        assert elapsed <= limit, f"{task}: {elapsed:.1f} s"
    # O gateway segue a cadeia de F2 e F3 depois de a aplicação desistir; reiniciar encerra
    # essas tentativas, que senão cairiam no /admin/calls do cenário seguinte.
    restart_gateway()


def test_dois_providers_em_erro_viram_503_com_tentativas_exatas():
    fail("openai", "error_500")
    fail("anthropic", "error_500")
    results = call_features(*ALL)

    for task, (response, _elapsed) in results.items():
        assert (response.status_code, response.json()) == (503, UNAVAILABLE), f"{task}: {response.text}"
    # 2 tentativas por destino; qualquer retry no SDK da aplicação multiplicaria estes números.
    counts = {task: len(attempts(task)) for task in ALL}
    assert counts == {"classify": 6, "suggest": 6, "topics": 6, "extract": 4}


def test_modelo_fora_nao_afeta_as_outras_capacidades():
    fail(CLAUDE[0], "error_500", CLAUDE[1])
    for task, (response, _elapsed) in call_features("classify", "extract").items():
        assert response.status_code == 200, f"{task}: {response.text}"
        assert attempts(task) == [(*GPT, 200)], task
