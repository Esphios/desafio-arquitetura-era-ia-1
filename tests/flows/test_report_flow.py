"""F3 pela borda, contra o compose no ar."""
import importlib.util
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

import stack

pytestmark = pytest.mark.usefixtures("clean_provider")

MONTH = {"start": "2026-08-01", "end": "2026-08-31"}
TWO_DAYS = json.loads((stack.ROOT / "tests" / "characterization" / "expected"
                       / "topics_report.json").read_text(encoding="utf-8"))


def reference():
    """Temas dos 5.000 tickets de uma vez, pela mesma regra do provider simulado (só leitura)."""
    spec = importlib.util.spec_from_file_location("tasks", stack.ROOT / "provider-fake/app/tasks.py")
    tasks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tasks)
    lines = (stack.ROOT / "data" / "tickets.jsonl").read_text(encoding="utf-8").splitlines()
    content = "\n".join(f"[{t['id']}] {t['text']}" for t in map(json.loads, lines))
    return json.loads(tasks.topics(content, "large"))["topics"]


def get(path):
    return httpx.get(f"{stack.HELPDESK_URL}{path}", timeout=5)


def test_mes_inteiro_202_progresso_303_e_soma_de_referencia():
    result = stack.report(MONTH)

    assert result.accepted.status_code == 202, result.text
    assert result.accepted_after <= 1, f"202 em {result.accepted_after:.2f} s"
    assert result.accepted.headers["retry-after"] == "5"
    task_id = result.accepted.headers["location"].removeprefix("/reports/topics/status/")
    assert result.result_location == f"/reports/topics/{task_id}"
    assert result.status_code == 200
    assert result.data == {**MONTH, "total_tickets": 5000, "topics": reference()}
    done = [int(p.split("/")[0]) for p in result.progress]
    assert done == sorted(done) and len(set(done)) > 2, result.progress
    assert stack.attempts("topics") == [(*stack.CLAUDE, 200)] * 34
    print(f"F3 202 em {result.accepted_after:.2f} s, pronto em {result.elapsed:.1f} s")


@pytest.mark.parametrize("path", ["/reports/topics/status/nao-existe", "/reports/topics/nao-existe"])
def test_identificador_desconhecido(path):
    assert get(path).status_code == 404


def test_resultado_que_ainda_nao_existe_e_status_que_nao_bloqueia():
    accepted = httpx.post(f"{stack.HELPDESK_URL}/reports/topics", json=MONTH, timeout=5)
    assert accepted.status_code == 202, accepted.text
    location = accepted.headers["location"]

    assert get(location.replace("/status", "")).status_code == 404
    for _ in range(3):
        started = time.monotonic()
        status = get(location)
        assert time.monotonic() - started <= 1
        assert status.json()["state"] in ("pending", "running")
    for _ in range(60):  # espera terminar para não invadir o cenário seguinte
        if get(location).status_code == 303:
            return
        time.sleep(1)
    pytest.fail("o relatório não terminou em 60 s")


def test_dois_pedidos_simultaneos():
    periods = [{"start": "2026-08-01", "end": "2026-08-02"}, stack.ONE_BATCH]
    with ThreadPoolExecutor(2) as pool:
        two_days, one_day = pool.map(stack.report, periods)

    assert two_days.data == TWO_DAYS
    assert one_day.status_code == 200 and one_day.data["end"] == "2026-08-01"
    assert two_days.accepted.headers["location"] != one_day.accepted.headers["location"]


def test_periodo_sem_tickets():
    result = stack.report({"start": "2026-07-01", "end": "2026-07-31"})
    assert result.data == {"start": "2026-07-01", "end": "2026-07-31", "total_tickets": 0, "topics": []}


def test_so_o_primario_em_timeout_termina_com_sucesso():
    stack.fail(stack.CLAUDE[0], "timeout", stack.CLAUDE[1])
    result = stack.report(MONTH)

    assert result.status_code == 200, result.text
    assert result.data["total_tickets"] == 5000 and result.elapsed <= 60
    print(f"F3 primário em timeout: pronto em {result.elapsed:.1f} s")
    stack.restart_gateway()


def test_provider_caindo_no_meio_da_execucao():
    accepted = httpx.post(f"{stack.HELPDESK_URL}/reports/topics", json=MONTH, timeout=5)
    assert accepted.status_code == 202, accepted.text
    time.sleep(2)  # as 34 chamadas já estão no provider, gerando
    assert len(stack.calls()) == 34
    started = time.monotonic()
    stack.compose("stop", "-t", "0", "provider-fake")
    try:
        while (status := get(accepted.headers["location"]).json())["state"] == "running":
            assert time.monotonic() - started <= 60
            time.sleep(0.5)
        print(f"F3 provider derrubado: failed em {time.monotonic() - started + 2:.1f} s")
        assert status["state"] == "failed" and status["reason"], status
        # O gateway pode seguir a cadeia dos lotes que já recebeu e chegar ao mini depois de o
        # provider voltar. Reiniciá-lo, com o provider ainda parado, descarta essas cadeias: o que
        # chegar depois só pode ter sido enviado pela aplicação. (`restart` não sobe dependências.)
        stack.compose("restart", "gateway")
    finally:
        stack.compose("start", "provider-fake")
        stack.compose("up", "-d", "--wait", "--no-recreate", "provider-fake")
        stack.wait_gateway()
    time.sleep(10)
    assert stack.calls() == [], "chegaram chamadas novas depois da falha"
