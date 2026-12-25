"""O stream da F2 com uma porta falsa: sem Docker."""
import asyncio

import pytest
from fastapi import HTTPException

from helpdesk import ports, schemas, suggestion

TICKET = schemas.TicketInput(ticket_id="TK-1", text="meu pedido")


class Model:
    def __init__(self, *items):
        self.items, self.delivered = items, 0

    async def stream(self, task, content):
        for item in self.items:
            if isinstance(item, Exception):
                raise item
            self.delivered += 1
            yield item


def open_stream(model):
    async def execute():
        response = suggestion.suggest(TICKET, model)
        if not asyncio.iscoroutine(response):
            pytest.fail("a sugestão ainda não é um stream")
        return await response

    return execute


def events(model):
    async def execute():
        response = await open_stream(model)()
        return [(part, model.delivered) async for part in response.body_iterator]

    return asyncio.run(execute())


def test_um_evento_por_trecho_sem_acumular():
    parts = events(Model("Olá, ", "tudo ", "bem?"))
    assert [text for text, _ in parts] == [
        'data: {"chunk": "Olá, "}\n\n', 'data: {"chunk": "tudo "}\n\n', 'data: {"chunk": "bem?"}\n\n',
        'event: end\ndata: {"ticket_id": "TK-1"}\n\n']
    assert [delivered for _, delivered in parts] == [1, 2, 3, 3]


def test_falha_antes_do_primeiro_trecho_nao_vira_200():
    with pytest.raises(ports.ModelUnavailable):
        asyncio.run(open_stream(Model(ports.ModelUnavailable("x")))())


def test_stream_sem_texto_vira_502():
    with pytest.raises(HTTPException) as error:
        asyncio.run(open_stream(Model())())
    assert error.value.status_code == 502


def test_falha_no_meio_vira_um_unico_evento_de_erro_e_encerra():
    parts = events(Model("Olá, ", ports.ModelUnavailable("segredo"), "nunca"))
    assert [text for text, _ in parts] == [
        'data: {"chunk": "Olá, "}\n\n',
        'event: error\ndata: {"ticket_id": "TK-1", "message": "A geração foi interrompida"}\n\n']
