"""Único componente que chama o AI Gateway, pelo formato Chat Completions."""
import asyncio
from collections.abc import AsyncIterator

from openai import APIError, AsyncOpenAI, OpenAI

from ..ports import AsyncTextModel, ModelUnavailable, StreamingTextModel, TextModel


def _request(capability: str, task: str, content: str, max_tokens: int | None) -> dict:
    limits = {} if max_tokens is None else {"max_tokens": max_tokens}
    return {"model": capability, "messages": [{"role": "user", "content": f"TASK: {task}\n{content}"}],
            **limits}


def _text(response) -> str | None:
    return response.choices[0].message.content if response.choices else None


class GatewayModel(TextModel):
    def __init__(self, client: OpenAI, capability: str, max_tokens: int | None):
        self._client, self._capability, self._max_tokens = client, capability, max_tokens

    def generate(self, task: str, content: str) -> str | None:
        try:
            response = self._client.chat.completions.create(
                **_request(self._capability, task, content, self._max_tokens))
        except APIError as error:
            # Timeout, conexão, erro do provider e recusa por orçamento: tudo vira o mesmo erro.
            raise ModelUnavailable(f"{self._capability}: {error}") from error
        return _text(response)


class GatewayAsyncModel(AsyncTextModel):
    def __init__(self, client: AsyncOpenAI, capability: str, max_tokens: int | None):
        self._client, self._capability, self._max_tokens = client, capability, max_tokens

    async def generate(self, task: str, content: str) -> str | None:
        try:
            response = await self._client.chat.completions.create(
                **_request(self._capability, task, content, self._max_tokens))
        except APIError as error:
            raise ModelUnavailable(f"{self._capability}: {error}") from error
        return _text(response)


class GatewayStreamingModel(StreamingTextModel):
    def __init__(self, client: AsyncOpenAI, capability: str, deadline: float, max_tokens: int | None):
        self._client, self._capability = client, capability
        self._deadline, self._max_tokens = deadline, max_tokens

    async def stream(self, task: str, content: str) -> AsyncIterator[str]:
        chunks = self._chunks(task, content)
        try:
            # O prazo total vale até o primeiro trecho; depois, o timeout do cliente limita
            # cada pausa entre leituras.
            first = await asyncio.wait_for(anext(chunks, None), self._deadline)
            if first is None:
                return
            yield first
            async for text in chunks:
                yield text
        except Exception as error:
            # No meio do stream o SDK também deixa subir erros do transporte, fora de APIError.
            raise ModelUnavailable(f"{self._capability}: {error!r}") from error

    async def _chunks(self, task: str, content: str) -> AsyncIterator[str]:
        response = await self._client.chat.completions.create(
            **_request(self._capability, task, content, self._max_tokens), stream=True)
        finished = False
        async with response:
            async for chunk in response:
                for choice in chunk.choices:
                    finished = finished or choice.finish_reason is not None
                    if choice.delta.content:
                        yield choice.delta.content
        if not finished:
            raise ModelUnavailable("o stream terminou antes do fim da geração")


class Gateway:
    def __init__(self, url: str, api_key: str):
        # Retry é assunto do gateway: repetir também no SDK multiplicaria as tentativas.
        self._client = OpenAI(api_key=api_key, base_url=url, max_retries=0)
        self._async_client = AsyncOpenAI(api_key=api_key, base_url=url, max_retries=0)

    # `deadline`: segundos de espera pela resposta, incluídos retry e fallback do gateway.
    def model(self, capability: str, deadline: float, max_tokens: int | None = None) -> TextModel:
        client = self._client.with_options(timeout=deadline)
        return GatewayModel(client, capability, max_tokens)

    def async_model(self, capability: str, deadline: float,
                    max_tokens: int | None = None) -> AsyncTextModel:
        client = self._async_client.with_options(timeout=deadline)
        return GatewayAsyncModel(client, capability, max_tokens)

    def streaming_model(self, capability: str, deadline: float,
                        max_tokens: int | None = None) -> StreamingTextModel:
        client = self._async_client.with_options(timeout=deadline)
        return GatewayStreamingModel(client, capability, deadline, max_tokens)
