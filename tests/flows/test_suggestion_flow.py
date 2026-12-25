"""F2 pela borda, contra o compose no ar."""
import json
from pathlib import Path

import pytest

from stack import CLAUDE, GPT, attempts, fail, restart_gateway, suggest

pytestmark = pytest.mark.usefixtures("clean_provider")

# Texto fixado na v1 para este ticket.
CASE = json.loads((Path(__file__).resolve().parents[1] / "characterization" / "expected"
                   / "reply_suggestion.json").read_text(encoding="utf-8"))[0]


def test_primeiro_trecho_cedo_texto_completo_e_cabecalhos():
    result = suggest(CASE["request"])

    assert result.status_code == 200, result.text
    assert result.headers["content-type"].startswith("text/event-stream")
    assert result.headers["cache-control"] == "no-cache"
    assert result.data == CASE["response"]
    assert result.events[-1] == ("end", {"ticket_id": CASE["request"]["ticket_id"]})
    assert all(event == "data" and set(data) == {"chunk"} and data["chunk"]
               for event, data in result.events[:-1])
    assert len(result.events) > 100, "o texto chegou em bloco"
    assert result.elapsed <= 1.5, f"primeiro trecho em {result.elapsed:.2f} s"
    assert result.elapsed < result.total / 2
    print(f"F2 primeiro trecho {result.elapsed:.2f} s, total {result.total:.2f} s")


def test_queda_no_meio_vira_um_evento_de_erro_sem_texto_de_outro_modelo():
    fail(CLAUDE[0], "midstream_error", CLAUDE[1])
    result = suggest(CASE["request"])

    *chunks, last = result.events
    assert chunks and all(event == "data" for event, _ in chunks)
    assert last == ("error", {"ticket_id": CASE["request"]["ticket_id"],
                              "message": "A geração foi interrompida"})
    text = result.data["suggestion"]
    assert CASE["response"]["suggestion"].startswith(text) and len(text) < 1200
    assert attempts("suggest") == [(*CLAUDE, 500)]


@pytest.mark.parametrize("mode", ["error_500", "timeout", "slow"])
def test_primario_com_falha_entrega_o_texto_pelo_equivalente(mode):
    fail(CLAUDE[0], mode, CLAUDE[1])
    result = suggest(CASE["request"])

    assert result.status_code == 200, result.text
    assert result.data == CASE["response"]
    assert result.elapsed <= 15, f"primeiro trecho em {result.elapsed:.2f} s"
    assert [(c[0], c[1]) for c in attempts("suggest")][-1] == GPT
    print(f"F2 {mode}: primeiro trecho {result.elapsed:.2f} s, total {result.total:.2f} s")
    if mode != "error_500":
        restart_gateway()  # encerra a tentativa presa antes do próximo cenário
