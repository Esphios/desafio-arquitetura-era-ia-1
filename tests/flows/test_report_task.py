"""A tarefa do relatório com portas falsas: sem Docker, em poucos segundos."""
import asyncio
import importlib
import json

import pytest

PERIOD = {"start": "2026-08-01", "end": "2026-08-31"}


def load(name):
    try:
        return importlib.import_module(f"helpdesk.{name}")
    except ModuleNotFoundError as error:
        pytest.fail(f"a tarefa assíncrona não existe: {error}")


class Reader:
    def __init__(self, tickets=5000, error=None):
        self.tickets, self.error = tickets, error

    def in_period(self, start, end):
        if self.error:
            raise self.error
        return [{"id": f"TK-{n:05d}", "text": "x"} for n in range(self.tickets)]


class Model:
    """Um tema comum a todos os lotes e um por lote; `behave(n)` atrasa ou quebra o lote n."""

    def __init__(self, behave=None):
        self.behave = behave
        self.started, self.running, self.peak = [], 0, 0

    async def generate(self, task, content):
        first = content.split("]")[0].lstrip("[")
        number = int(first.removeprefix("TK-")) // 150
        self.started.append(number)
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(0.01)
            if self.behave:
                await self.behave(number)
        finally:
            self.running -= 1
        size = len(content.splitlines())
        return json.dumps({"topics": [{"topic": "Comum", "count": size, "examples": [first]},
                                      {"topic": f"Lote {number:02d}", "count": 1, "examples": [first]}]})


def new_job(jobs):
    return jobs.create(load("schemas").PeriodInput(**PERIOD))


def run(model, reader=None, **limits):
    jobs, report = load("jobs").MemoryJobs(), load("report")
    job = new_job(jobs)

    async def execute():
        await report.generate(job, model, reader or Reader(), **limits)
        started = len(model.started)
        await asyncio.sleep(0.1)
        assert len(model.started) == started, "a tarefa continuou enviando lotes depois de terminar"

    asyncio.run(execute())
    assert jobs.get(job.id) is job
    return job


def unavailable_on(failing):
    async def behave(number):
        if number == failing:
            raise load("ports").ModelUnavailable("detalhe interno do gateway")
        await asyncio.sleep(0.05)
    return behave


def test_mes_inteiro_cabe_numa_leva_de_34_lotes():
    model = Model()
    job = run(model)
    assert (job.state, job.done, job.total) == ("done", 5000, 5000)
    assert len(model.started) == model.peak == 34
    assert job.result.total_tickets == 5000


def test_soma_na_ordem_dos_lotes_mesmo_que_terminem_fora_de_ordem():
    async def later_is_faster(number):
        await asyncio.sleep((33 - number) * 0.003)

    job = run(Model(later_is_faster))
    first, *others = job.result.topics
    assert (first.topic, first.count) == ("Comum", 5000)
    assert first.examples == ["TK-00000", "TK-00150", "TK-00300"]
    assert [topic.topic for topic in others] == [f"Lote {n:02d}" for n in range(34)]


def test_falha_num_lote_leva_a_failed_e_impede_novos_lotes():
    model = Model(unavailable_on(1))
    job = run(model, parallel=2)
    assert job.state == "failed" and job.result is None
    assert "indisponível" in job.reason and "gateway" not in job.reason
    assert len(model.started) <= 3


@pytest.mark.parametrize("model_error, reader_error", [
    (RuntimeError("segredo"), None), (None, OSError("segredo")),
], ids=["no_modelo", "fora_do_gateway"])
def test_excecao_inesperada_leva_a_failed(model_error, reader_error):
    async def behave(number):
        if model_error:
            raise model_error

    job = run(Model(behave), Reader(error=reader_error))
    assert job.state == "failed"
    assert job.reason and "segredo" not in job.reason


@pytest.mark.parametrize("answer", ["desculpe", "{}", None], ids=["nao_json", "sem_temas", "vazio"])
def test_resposta_fora_do_formato_leva_a_failed(answer):
    class Broken(Model):
        async def generate(self, task, content):
            self.started.append(0)
            return answer

    job = run(Broken())
    assert job.state == "failed" and "formato" in job.reason


def test_prazo_estourado_leva_a_failed_e_impede_novos_lotes():
    async def stuck(number):
        await asyncio.sleep(30)

    model = Model(stuck)
    job = run(model, parallel=3, deadline=0.2)
    assert job.state == "failed" and "prazo" in job.reason
    assert len(model.started) == 3 and model.running == 0


def test_periodo_sem_tickets():
    model = Model()
    job = run(model, Reader(0))
    assert (job.state, job.result.total_tickets, job.result.topics, model.started) == ("done", 0, [], [])


def test_dois_pedidos_simultaneos_nao_se_atrapalham():
    jobs, report = load("jobs").MemoryJobs(), load("report")
    good, bad = new_job(jobs), new_job(jobs)

    async def both():
        await asyncio.gather(report.generate(good, Model(), Reader(300)),
                             report.generate(bad, Model(unavailable_on(0)), Reader(300)))

    asyncio.run(both())
    assert good.id != bad.id
    assert (good.state, good.result.total_tickets, bad.state) == ("done", 300, "failed")
