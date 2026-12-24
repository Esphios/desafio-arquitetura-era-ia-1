"""O que as features pedem ao mundo de fora. Só abstrações, sem dependências."""
from typing import Protocol


class TextModel(Protocol):
    """Capacidade de modelo já escolhida: recebe a tarefa e o conteúdo, devolve o texto."""

    def generate(self, task: str, content: str) -> str: ...
