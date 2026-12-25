"""Regras da aplicação conferidas só pela leitura do código (sem Docker)."""
import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "app" / "helpdesk"


def tree(name):
    return ast.parse((PACKAGE / name).read_text(encoding="utf-8"))


def test_sdk_sem_retry():
    clients = [node for path in PACKAGE.rglob("*.py")
               for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
               if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("OpenAI", "AsyncOpenAI")]
    assert clients
    for client in clients:
        retries = [k.value for k in client.keywords if k.arg == "max_retries"]
        assert retries and ast.literal_eval(retries[0]) == 0


def test_aplicacao_nao_le_a_chave_mestra():
    assert not [p.name for p in PACKAGE.rglob("*.py") if "MASTER" in p.read_text(encoding="utf-8")]


def test_uma_unica_excecao_de_dominio_nas_portas():
    errors = [node.name for node in tree("ports.py").body if isinstance(node, ast.ClassDef)
              and any(getattr(base, "id", "") == "Exception" for base in node.bases)]
    assert errors == ["ModelUnavailable"]
