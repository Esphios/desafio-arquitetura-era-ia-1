"""O stream do adaptador com um cliente falso: sem Docker."""
import asyncio
from types import SimpleNamespace as Obj

from helpdesk import ports
from helpdesk.adapters.gateway import GatewayStreamingModel


def chunk(text=None, finish=None):
    return Obj(choices=[Obj(delta=Obj(content=text), finish_reason=finish)])


class Response:
    def __init__(self, chunks, pause):
        self.chunks, self.pause = chunks, pause

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def __aiter__(self):
        for item in self.chunks:
            await asyncio.sleep(self.pause)
            yield item


def read(*chunks, pause=0, deadline=1):
    async def create(**_):
        return Response(chunks, pause)

    async def execute():
        client = Obj(chat=Obj(completions=Obj(create=create)))
        texts = []
        try:
            async for text in GatewayStreamingModel(client, "x", deadline, None).stream("suggest", "y"):
                texts.append(text)
        except ports.ModelUnavailable:
            texts.append("FALHOU")
        return texts

    return asyncio.run(execute())


def test_stream_completo_entrega_so_trechos_com_texto():
    assert read(chunk(""), chunk("Olá"), chunk("!"), chunk(finish="stop")) == ["Olá", "!"]


def test_stream_cortado_sem_fim_declarado_e_falha():
    assert read(chunk("Olá"), chunk(" ")) == ["Olá", " ", "FALHOU"]


def test_prazo_vale_ate_o_primeiro_trecho_e_nao_depois():
    assert read(chunk("tarde"), chunk(finish="stop"), pause=0.3, deadline=0.1) == ["FALHOU"]
    assert read(chunk("a"), chunk("b"), chunk("c"), chunk(finish="stop"), pause=0.1, deadline=0.25) == ["a", "b", "c"]
