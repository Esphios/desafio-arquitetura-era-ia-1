"""Primário fora do ar: retry no primário e resposta pelo equivalente do outro provider.

Cada cenário roda duas vezes seguidas: sem cooldown, o primário é tentado de novo.
"""
import pytest

from stack import CLAUDE, GPT, attempts, call_features, calls, fail, seconds_between

# Espera mínima entre as duas tentativas no primário; o 429 do simulado pede 2 s (Retry-After).
MINIMUM_WAIT = {"error_500": 0.5, "error_429": 2.0}
STATUS = {"error_500": 500, "error_429": 429}


@pytest.mark.parametrize("mode", ["error_500", "error_429"])
@pytest.mark.parametrize("primary, equivalent, tasks", [
    (GPT, CLAUDE, ("classify", "extract")),
    (CLAUDE, GPT, ("suggest", "topics")),
], ids=["f1_f4", "f2_f3"])
def test_primario_fora_usa_o_equivalente(mode, primary, equivalent, tasks):
    fail(primary[0], mode, primary[1])
    for _ in range(2):
        for task, (response, _elapsed) in call_features(*tasks).items():
            assert response.status_code == 200, f"{task}: {response.status_code} {response.text}"

    failed = (*primary, STATUS[mode])
    for task in tasks:
        assert attempts(task) == [failed, failed, (*equivalent, 200)] * 2, task
        of_task = [call for call in calls() if call["task"] == task]
        for first in (0, 3):
            wait = seconds_between(of_task[first], of_task[first + 1])
            assert wait >= MINIMUM_WAIT[mode], f"{task}: {wait:.2f} s entre as tentativas"
