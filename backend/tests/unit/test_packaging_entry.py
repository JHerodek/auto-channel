"""Entrada do executável congelado (F2-T02): `freeze_support()` antes de subir o servidor."""

import ast
from pathlib import Path

ENTRY = Path(__file__).resolve().parents[2] / "packaging" / "entry.py"


def _calls(tree: ast.AST) -> list[str]:
    return [ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)]


def test_entry_chama_freeze_support_antes_do_main_dentro_do_guard() -> None:
    tree = ast.parse(ENTRY.read_text(encoding="utf-8"))
    guards = [
        node
        for node in tree.body
        if isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'"
    ]

    # Sem o guard, o processo filho do multiprocessing reexecutaria o `main()` (outro servidor).
    assert len(guards) == 1
    calls = _calls(ast.Module(body=guards[0].body, type_ignores=[]))
    assert calls.index("multiprocessing.freeze_support") < calls.index("main")
