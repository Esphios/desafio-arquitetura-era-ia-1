"""Forma dos ADRs em docs/adr/, conferida só pela leitura dos arquivos (sem Docker)."""
import re
from pathlib import Path

import pytest

ADR_DIR = Path(__file__).resolve().parents[2] / "docs" / "adr"
TEMPLATE = ADR_DIR / "0000-template.md"
ADRS = sorted(p for p in ADR_DIR.glob("*.md") if p != TEMPLATE)
LEVELS = ("corporativa", "solução", "software")
DASHES = ("\u2013", "\u2014")


def read(path):
    return path.read_text(encoding="utf-8")


def sections(text):
    """{título da seção de nível 2: corpo}."""
    parts = re.split(r"^## +(.+?)\s*$", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def levels(text):
    return re.findall(r"^- Nível:\s*(.*?)\s*$", text, flags=re.MULTILINE)


def test_existe_adr_alem_do_template():
    assert ADRS


@pytest.mark.parametrize("level", LEVELS)
def test_ha_um_adr_em_cada_nivel(level):
    assert any(levels(read(path)) == [level] for path in ADRS)


def test_numero_unico_e_igual_ao_do_titulo():
    numbers = []
    for path in ADRS:
        name = re.fullmatch(r"(\d{4})-[a-z0-9-]+\.md", path.name)
        assert name, f"nome fora do padrão NNNN-titulo.md: {path.name}"
        assert read(path).startswith(f"# {name[1]}. "), f"título sem o número: {path.name}"
        numbers.append(name[1])
    assert len(numbers) == len(set(numbers))


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.stem)
def test_tem_as_secoes_do_template_preenchidas(path):
    found = sections(read(path))
    for title in sections(read(TEMPLATE)):
        assert found.get(title, "").strip(), f"seção ausente ou vazia: {title}"


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.stem)
def test_tem_status_data_e_um_unico_nivel(path):
    text = read(path)
    assert re.search(r"^- Status: (proposta|aceita|substituída por .+)$", text, re.MULTILINE)
    assert re.search(r"^- Data: \d{4}-\d{2}-\d{2}$", text, re.MULTILINE)
    assert len(levels(text)) == 1 and levels(text)[0] in LEVELS


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.stem)
def test_considera_ao_menos_duas_opcoes(path):
    options = sections(read(path)).get("Opções consideradas", "")
    assert len(re.findall(r"^\d+\. +\S", options, re.MULTILINE)) >= 2


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.stem)
def test_sem_travessao(path):
    lines = [n for n, line in enumerate(read(path).splitlines(), 1) if any(d in line for d in DASHES)]
    assert not lines, f"travessão nas linhas {lines}"


@pytest.mark.parametrize("path", ADRS, ids=lambda p: p.stem)
def test_sem_link_relativo_quebrado(path):
    targets = re.findall(r"\]\(\s*([^)\s]+)[^)]*\)", read(path))
    broken = [t for t in targets
              if not re.match(r"[a-z][a-z0-9+.-]*:|#", t) and not (path.parent / t.split("#")[0]).exists()]
    assert not broken
