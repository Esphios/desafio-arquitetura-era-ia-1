"""Único componente que chama o AI Gateway, pelo formato Chat Completions."""
from openai import OpenAI

from ..ports import TextModel


class GatewayModel(TextModel):
    def __init__(self, client: OpenAI, capability: str, max_tokens: int | None):
        self._client = client
        self._capability = capability
        self._limits = {} if max_tokens is None else {"max_tokens": max_tokens}

    def generate(self, task: str, content: str) -> str:
        response = self._client.chat.completions.create(
            model=self._capability,
            messages=[{"role": "user", "content": f"TASK: {task}\n{content}"}],
            **self._limits,
        )
        return response.choices[0].message.content


class Gateway:
    def __init__(self, url: str, api_key: str):
        # Retry é assunto do gateway: repetir também no SDK multiplicaria as tentativas.
        self._client = OpenAI(api_key=api_key, base_url=url, max_retries=0)

    def model(self, capability: str, max_tokens: int | None = None) -> TextModel:
        return GatewayModel(self._client, capability, max_tokens)
