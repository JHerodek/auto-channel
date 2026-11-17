"""Checa a consistência da documentação (somente biblioteca padrão).

Verificações:
1. Toda tabela citada nos Markdown (`tabela`, `tabela.coluna`, entidades do diagrama ER)
   está definida em docs/MODELO-DADOS.md (linha `**tabela**:`).
2. Toda referência ADR-NNN existe na tabela de ADRs de docs/ARQUITETURA.md §9.
3. Toda referência a tarefa (F0-T01, F3-T11a...) existe em docs/PLANO-DESENVOLVIMENTO.md
   e toda dependência de tarefa aponta para um ID existente.
4. Links relativos em Markdown apontam para arquivos existentes.
5. Toda fase com ficha em docs/plano/ tem uma seção `### Fx-Txx` para cada tarefa dela.

Uso: python scripts/check_docs.py   (sai com código 1 se houver problemas)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"node_modules", ".git", "referencia"}

TABLE_DEF = re.compile(r"^\*\*([a-z][a-z0-9_]*)\*\*", re.MULTILINE)
ER_ENTITY = re.compile(r"^\s+([A-Z][A-Z0-9_]+)\s+[|}o]{2}--[|}o]{2}\s+([A-Z][A-Z0-9_]+)", re.MULTILINE)
# Citações explícitas de tabela: `tabela.coluna` ou "tabela `nome`" / "`nome` (tabela".
DOTTED = re.compile(r"`([a-z][a-z0-9_]*)\.([a-z_]+)`")
TABLE_BLOCK = re.compile(r"^\*\*([a-z][a-z0-9_]*)\*\*(.*?)(?=^\*\*[a-z]|^#|\Z)", re.MULTILINE | re.DOTALL)
COLUMN = re.compile(r"`([a-z][a-z0-9_]*)")
NAMED = re.compile(r"[Tt]abelas?\s+`([a-z][a-z0-9_]*)`|`([a-z][a-z0-9_]*)`\s+\(?tabela")
ADR_REF = re.compile(r"\bADR-(\d{3})\b")
ADR_DEF = re.compile(r"^\|\s*ADR-(\d{3})\s*\|", re.MULTILINE)
TASK_REF = re.compile(r"\bF\d-T\d+[a-z]?\b")
TASK_LINE = re.compile(r"^- \[[ x]\] \*\*(F\d-T\d+[a-z]?)\*\* · (.*)$", re.MULTILINE)
MD_LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")

# Nomes em crase que parecem tabelas mas não são (enums, namespaces, campos, termos).
NOT_TABLES = {
    "settings_namespace", "video_gen", "long_16x9", "short_9x16", "made_for_kids",
    "required_capability", "segment_hash", "rate_key", "idempotency_key", "word_timings",
    "scene_boundaries", "visual_source", "video_gen_provider", "project_id", "production_id",
    "job_id", "frame_count", "scope_type", "scope_id", "last4", "status", "publishAt",
}


# Sufixos que são tipos de job (`assets.resolve`) ou métodos de API (`thumbnails.set`), não colunas.
ACTIONS = {
    "generate", "generate_video", "resolve", "synthesize", "align", "build", "segment",
    "segments", "assemble", "master", "check", "schedule", "upload", "collect",
    "fetch_comments", "cleanup", "guardrails", "set", "insert", "list", "update", "search", "package",
}


def markdown_files() -> list[Path]:
    return [
        p for p in ROOT.rglob("*.md")
        if not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)
    ]


def main() -> int:
    problems: list[str] = []
    model = (ROOT / "docs/MODELO-DADOS.md").read_text(encoding="utf-8")
    arch = (ROOT / "docs/ARQUITETURA.md").read_text(encoding="utf-8")
    plan = (ROOT / "docs/PLANO-DESENVOLVIMENTO.md").read_text(encoding="utf-8")

    tables = set(TABLE_DEF.findall(model))
    columns = {t: set(COLUMN.findall(body)) for t, body in TABLE_BLOCK.findall(model)}
    adrs = set(ADR_DEF.findall(arch))
    tasks = {m.group(1): m.group(2) for m in TASK_LINE.finditer(plan)}

    # Entidades do diagrama ER precisam ser tabelas definidas.
    for a, b in ER_ENTITY.findall(model):
        for ent in (a, b):
            if ent.lower() not in tables:
                problems.append(f"MODELO-DADOS ER: entidade {ent} sem definição `**{ent.lower()}**`")

    for path in markdown_files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")

        # "tabela `x`": precisa existir.
        for name in sorted({a or b for a, b in NAMED.findall(text)} - NOT_TABLES):
            if name not in tables:
                problems.append(f"{rel}: tabela `{name}` citada mas não definida em MODELO-DADOS.md")
        # `x.coluna`: se x é tabela, a coluna deve existir; se x é singular/plural errado de
        # uma tabela e a coluna existe nela (ex.: `production.status`), acusa o nome.
        # Tipos de job e códigos de erro (`script.generate`) não batem com colunas e são ignorados.
        for name, col in sorted(set(DOTTED.findall(text))):
            if col in ACTIONS:
                continue
            if name in tables:
                if columns.get(name) and col not in columns[name]:
                    problems.append(f"{rel}: coluna `{name}.{col}` não definida em MODELO-DADOS.md")
                continue
            for near in {name + "s", name + "es", name[:-1]} & tables:
                if col in columns.get(near, set()):
                    problems.append(f"{rel}: `{name}.{col}` deveria usar a tabela `{near}`")

        for num in ADR_REF.findall(text):
            if num not in adrs:
                problems.append(f"{rel}: ADR-{num} não existe em ARQUITETURA §9")

        for tid in TASK_REF.findall(text):
            if tid not in tasks:
                problems.append(f"{rel}: tarefa {tid} não existe no plano")

        for target in MD_LINK.findall(text):
            if "://" in target or target.startswith("mailto:"):
                continue
            if not (path.parent / target).exists():
                problems.append(f"{rel}: link quebrado -> {target}")

    for tid, rest in tasks.items():
        fields = rest.split(" · ")
        deps = fields[-2] if len(fields) >= 2 else "—"
        if deps.strip() == "—":
            continue
        for dep in re.split(r",\s*", deps):
            if re.fullmatch(r"F\d-T\d+[a-z]?", dep) and dep not in tasks:
                problems.append(f"PLANO: {tid} depende de {dep}, que não existe")

    # Fichas passo a passo (docs/plano/Fx-*.md): toda tarefa de uma fase com ficha precisa da
    # seção "### Fx-Txx" em algum arquivo dessa fase.
    ficha_dir = ROOT / "docs" / "plano"
    heading = re.compile(r"^### (F\d-T\d+[a-z]?)\b", re.MULTILINE)
    documented: dict[str, set[str]] = {}
    for ficha in sorted(ficha_dir.glob("F[0-9]-*.md")):
        phase = ficha.name[:2]
        documented.setdefault(phase, set()).update(heading.findall(ficha.read_text(encoding="utf-8")))
    for phase, found in documented.items():
        expected = {tid for tid in tasks if tid.startswith(phase + "-")}
        for tid in sorted(expected - found):
            problems.append(f"docs/plano: tarefa {tid} sem ficha (seção '### {tid}')")
        for tid in sorted(found - expected):
            problems.append(f"docs/plano: ficha {tid} não existe no plano")

    print(f"tabelas definidas: {len(tables)} | ADRs: {len(adrs)} | tarefas: {len(tasks)}")
    if problems:
        print("\n".join(sorted(set(problems))))
        return 1
    print("documentação consistente")
    return 0


if __name__ == "__main__":
    sys.exit(main())
