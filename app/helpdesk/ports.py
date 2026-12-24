"""O que as features pedem ao mundo de fora. Só abstrações, sem dependências."""
from datetime import date
from typing import Protocol


class TextModel(Protocol):
    """Capacidade de modelo já escolhida: recebe a tarefa e o conteúdo, devolve o texto."""

    def generate(self, task: str, content: str) -> str: ...


class TicketReader(Protocol):
    def in_period(self, start: date, end: date) -> list[dict]:
        """Tickets criados entre as duas datas, inclusive, com `id` e `text`."""
        ...
