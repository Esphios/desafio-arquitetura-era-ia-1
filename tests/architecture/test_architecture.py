"""Regras estruturais de app/helpdesk, conferidas só pela leitura do código (sem Docker)."""
import ast
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
PACKAGE = APP / "helpdesk"
sys.path.insert(0, str(ROOT / "metrics"))

import coupling  # noqa: E402

ADAPTER = "adapters.gateway"
FEATURES = {"classification", "suggestion", "report", "extraction"}
STABLE_BY_NATURE = {"schemas"}
# SDKs de modelo e clientes HTTP: quem importa um deles sabe falar com a rede.
NETWORK_LIBRARIES = {"openai", "anthropic", "litellm", "httpx", "requests", "aiohttp", "urllib3",
                     "urllib.request", "http.client", "socket"}
LOGICAL_NAMES = ["ticket-classification", "reply-suggestion", "topics-report", "order-extraction"]


def app_files():
    return [p for p in APP.rglob("*") if p.is_file() and "__pycache__" not in p.parts]


def components():
    trees = coupling.parse_package(PACKAGE)
    return {".".join(parts): (parts, tree) for parts, tree in trees.items() if parts[-1] != "__init__"}


def internal_dependencies():
    modules = components()
    return {name: coupling.dependencies(tree, parts, PACKAGE.name, modules) - {name}
            for name, (parts, tree) in modules.items()}


def imported_libraries(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return {library for library in NETWORK_LIBRARIES
            for name in names if name == library or name.startswith(library + ".")}


@pytest.mark.parametrize("pattern", [
    r"gpt-fake|claude-fake",
    r"FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY|sk-fake-openai|sk-ant-fake",
], ids=["nome_fisico_de_modelo", "chave_de_provider"])
def test_app_nao_conhece(pattern):
    found = [str(p.relative_to(ROOT)) for p in app_files()
             if re.search(pattern, p.read_text(encoding="utf-8", errors="replace"))]
    assert not found


def test_so_o_adaptador_importa_sdk_ou_cliente_http():
    users = {name for name, (_, tree) in components().items() if imported_libraries(tree)}
    assert users == {ADAPTER}


def test_o_unico_sdk_e_o_openai():
    used = set().union(*(imported_libraries(tree) for _, tree in components().values()))
    assert used == {"openai"}
    requirements = (APP / "requirements.txt").read_text(encoding="utf-8")
    assert "anthropic" not in requirements
    assert "openai==3.19.0" in requirements
    assert "pydantic==2.14.4" in requirements


def test_so_o_main_depende_do_adaptador():
    dependents = {name for name, targets in internal_dependencies().items() if ADAPTER in targets}
    assert dependents == {"main"}


def test_feature_nao_importa_outra_feature_nem_adaptador():
    dependencies = internal_dependencies()
    for feature in FEATURES:
        forbidden = {t for t in dependencies[feature] if t in FEATURES or t.startswith("adapters.")}
        assert not forbidden, f"{feature} importa {sorted(forbidden)}"


def test_nenhum_componente_na_zona_de_dor_fora_das_excecoes():
    zone = set(coupling.pain_zone(coupling.measure(PACKAGE)))
    assert zone <= STABLE_BY_NATURE


def test_init_vazio_para_nao_esconder_acoplamento():
    filled = [str(p.relative_to(ROOT)) for p in PACKAGE.rglob("__init__.py")
              if p.read_text(encoding="utf-8").strip()]
    assert not filled


@pytest.mark.parametrize("name", LOGICAL_NAMES)
def test_nome_logico_aparece_uma_unica_vez(name):
    source = "\n".join(p.read_text(encoding="utf-8") for p in app_files() if p.suffix == ".py")
    assert len(re.findall(rf"""["']{name}["']""", source)) == 1
