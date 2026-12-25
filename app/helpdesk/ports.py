"""O que as features pedem ao mundo de fora. Só abstrações."""
from collections.abc import AsyncIterator, Coroutine
from datetime import date
from typing import Protocol

from .schemas import PeriodInput, ReportJob


class ModelUnavailable(Exception):
    """Nenhum modelo respondeu pela capacidade pedida."""


class TextModel(Protocol):
    """Capacidade de modelo já escolhida: recebe a tarefa e o conteúdo, devolve o texto."""

    def generate(self, task: str, content: str) -> str | None:
        """Levanta ModelUnavailable quando não há resposta de modelo."""
        ...


class AsyncTextModel(Protocol):
    """Como TextModel, para quem faz várias chamadas ao mesmo tempo."""

    async def generate(self, task: str, content: str) -> str | None:
        """Levanta ModelUnavailable quando não há resposta de modelo."""
        ...


class StreamingTextModel(Protocol):
    def stream(self, task: str, content: str) -> AsyncIterator[str]:
        """Trechos não vazios, à medida que o modelo os gera.

        Levanta ModelUnavailable, antes do primeiro trecho ou no meio, se a geração não terminar.
        """
        ...


class TicketReader(Protocol):
    def in_period(self, start: date, end: date) -> list[dict]:
        """Tickets criados entre as duas datas, inclusive, com `id` e `text`."""
        ...


class ReportJobs(Protocol):
    """Onde ficam as tarefas de relatório."""

    def create(self, period: PeriodInput) -> ReportJob:
        ...

    def get(self, job_id: str) -> ReportJob | None:
        ...

    def spawn(self, work: Coroutine) -> None:
        """Executa em segundo plano, sem prender quem pediu."""
        ...
