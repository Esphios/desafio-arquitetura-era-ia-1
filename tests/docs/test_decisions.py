"""Conteúdo dos ADRs de solução, conferido só pela leitura dos arquivos (sem Docker)."""
import re

import pytest

from test_adrs import ADR_DIR, ADRS, levels, read

ROOT = ADR_DIR.parents[1]
FEATURES = ("F1", "F2", "F3", "F4")
QUESTIONS = ("Alguém está esperando agora?", "Cabe no orçamento de latência?",
             "É consumível aos poucos?")
# Serviços que o enunciado dispensa de ADR próprio.
GIVEN = {"provider-fake", "edge", "app", "gateway"}


def adr(number):
    found = list(ADR_DIR.glob(f"{number}-*.md"))
    assert len(found) == 1, f"ADR {number} ausente"
    return read(found[0])


def feature_sections(text):
    """{F1: corpo da subseção `### F1...`}."""
    parts = re.split(r"^(#{2,3}) +(.+?)\s*$", text, flags=re.MULTILINE)
    return {title[:2]: body for mark, title, body in zip(parts[1::3], parts[2::3], parts[3::3])
            if mark == "###" and title[:2] in FEATURES}


def compose_services():
    block = re.search(r"^services:\n(.*?)(?=^\S|\Z)", read(ROOT / "compose.yaml"),
                      re.MULTILINE | re.DOTALL)[1]
    return re.findall(r"^  ([\w-]+):\s*$", block, re.MULTILINE)


@pytest.mark.parametrize("number", ["0006", "0007", "0008"])
def test_adr_de_solucao_existe(number):
    assert levels(adr(number)) == ["solução"]


@pytest.mark.parametrize("number", ["0006", "0007"])
def test_uma_secao_por_feature(number):
    assert sorted(feature_sections(adr(number))) == list(FEATURES)


@pytest.mark.parametrize("feature", FEATURES)
def test_modo_de_execucao_responde_as_tres_perguntas(feature):
    body = feature_sections(adr("0006")).get(feature, "")
    missing = [question for question in QUESTIONS if question not in body]
    assert not missing


@pytest.mark.parametrize("feature", FEATURES)
def test_fallback_decide_o_modelo_fraco(feature):
    assert "mini" in feature_sections(adr("0007")).get(feature, "")


def test_nenhum_marcador_a_conferir():
    assert [path.name for path in ADRS if "CONFERIR" in read(path)] == []


def test_servico_extra_do_compose_tem_adr():
    services = compose_services()
    assert GIVEN <= set(services)
    texts = [read(path) for path in ADRS]
    missing = [s for s in services if s not in GIVEN and not any(f"`{s}" in t for t in texts)]
    assert not missing
