"""Forma e números do README, conferidos só pela leitura dos arquivos (sem Docker)."""
import re

import pytest

from test_adrs import ADR_DIR, ADRS, DASHES, levels, read, sections

ROOT = ADR_DIR.parents[1]
README = ROOT / "README.md"
REQUIRED = ("Visão geral", "Diagnóstico da v1", "Como rodar", "Métrica", "Tabela de capacidades",
            "Tabela de fallback", "Fluxos", "Troca de modelo", "Roteiro de governança",
            "Mapa de decisões")


def section(title):
    body = sections(read(README)).get(title, "")
    assert body.strip(), f"seção ausente ou vazia: {title}"
    return body


def rows(body):
    """Linhas de tabela como listas de células, sem o separador."""
    found = [[cell.strip() for cell in line.strip().strip("|").split("|")]
             for line in body.splitlines() if line.startswith("|")]
    return [row for row in found if not set("".join(row)) <= set("-: ")]


def gateway_config():
    return read(ROOT / "gateway" / "config.yaml")


def destinations():
    """{nome no gateway: {timeout, stream_timeout}}."""
    entries = re.split(r"^  - model_name: *", gateway_config(), flags=re.MULTILINE)[1:]
    return {entry.split()[0]: {key: int(re.search(rf"^ +{key}: *(\d+)", entry, re.MULTILINE)[1])
                               for key in ("timeout", "stream_timeout")}
            for entry in entries}


@pytest.mark.parametrize("title", REQUIRED)
def test_tem_a_secao_obrigatoria(title):
    section(title)


def test_visao_geral_em_ate_dois_paragrafos():
    paragraphs = [p for p in section("Visão geral").split("\n\n") if p.strip()]
    assert 1 <= len(paragraphs) <= 2


def test_identifica_o_componente_que_chama_o_gateway():
    assert "app/helpdesk/adapters/gateway.py" in read(README)


def test_mapa_de_decisoes_tem_todo_adr_com_o_nivel():
    table = rows(section("Mapa de decisões"))
    for path in ADRS:
        row = [r for r in table if f"docs/adr/{path.name}" in r[0]]
        assert len(row) == 1, f"ADR fora do mapa: {path.name}"
        assert row[0][1] == levels(read(path))[0] and row[0][2], path.name


def test_tentativas_por_destino_iguais_as_do_gateway():
    retries = {key: int(value) for key, value in
               re.findall(r"^ +(\w+Retries): *(\d+)", gateway_config(), re.MULTILINE)}
    body = section("Tabela de capacidades")
    assert retries["RateLimitErrorRetries"] == retries["InternalServerErrorRetries"]
    assert f"até {retries['InternalServerErrorRetries'] + 1} em `429` e `5xx`" in body
    assert f"; {retries['TimeoutErrorRetries'] + 1} em timeout" in body


def test_prazos_por_tentativa_iguais_aos_do_gateway():
    table = rows(section("Tabela de capacidades"))
    column = table[0].index("Prazo por tentativa no gateway")
    config = destinations()
    checked = set()
    # A seção tem outras tabelas; a das capacidades é a das linhas com nome lógico conhecido.
    for row in [r for r in table[1:] if r[0].strip("`") in config]:
        name = row[0].strip("`")
        # Em streaming, o que limita a tentativa é a espera de cada leitura.
        key = "stream_timeout" if "streaming" in row[column] else "timeout"
        values = {entry[key] for destination, entry in config.items()
                  if destination == name or destination.startswith(f"{name}-")}
        assert values == {int(row[column].split()[0])}, name
        checked.add(name)
    assert checked == {d for d in config if not d.endswith(("-equivalent", "-mini"))}


def test_sem_travessao_e_sem_caminho_local():
    text = read(README)
    assert not [d for d in DASHES if d in text]
    assert not re.search(r"\.local/|/mnt/[a-z]/|\b[A-Z]:\\", text)


def test_sem_link_quebrado():
    text = read(README)
    anchors = {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
               for title in re.findall(r"^#{1,6} +(.+?)\s*$", text, re.MULTILINE)}
    broken = []
    for target in re.findall(r"\]\(\s*([^)\s]+)[^)]*\)", text):
        if target.startswith("#"):
            if target[1:] not in anchors:
                broken.append(target)
        elif not re.match(r"[a-z][a-z0-9+.-]*:", target) and not (ROOT / target.split("#")[0]).exists():
            broken.append(target)
    assert not broken
