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
SKIP_DIRS = {"node_modules", ".git", ".venv", "referencia"}
# Cópias geradas por scripts/build-desktop-resources.sh (fora do git): os links relativos delas
# apontam para a raiz do repositório e não resolvem de dentro de desktop/resources.
SKIP_PATHS = ("desktop/resources", "desktop/release")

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
        and not p.relative_to(ROOT).as_posix().startswith(SKIP_PATHS)
    ]


# Rotas do sitemap (UI-UX §2) que ainda não têm capítulo no manual (ADR-018). A lista só pode
# encolher: cada tela que ganhar capítulo sai daqui. Gerada pela própria checagem.
MANUAL_EXEMPT: frozenset[str] = frozenset(
    {
    "/notifications",
    "/p/:slug/analytics",
    "/p/:slug/calendar",
    "/p/:slug/dashboard",
    "/p/:slug/distribution",
    "/p/:slug/engagement",
    "/p/:slug/library",
    "/p/:slug/revenue",
    "/p/:slug/series",
    "/p/:slug/strategy",
    }
)

MANUAL_REQUIRED = ("id", "title", "route", "order")
MANUAL_DIR = ROOT / "docs/manual"
SITEMAP_BLOCK = re.compile(r"^## 2\. Sitemap\s*\n+```\n(.*?)\n```", re.MULTILINE | re.DOTALL)
TREE_LINE = re.compile(r"^(\s*)(?:├──|└──)\s+(\S+)")


def manual_chapters() -> tuple[list[dict[str, str]], list[str]]:
    """Lê o front matter de cada capítulo de docs/manual; devolve (capítulos, problemas)."""
    chapters: list[dict[str, str]] = []
    problems: list[str] = []
    for path in sorted(MANUAL_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        parts = text.split("---", 2)
        if len(parts) < 3 or parts[0].strip():
            problems.append(f"{path.relative_to(ROOT)}: falta o front matter (--- no topo)")
            continue
        fields: dict[str, str] = {}
        for line in parts[1].splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                fields[key.strip()] = value.strip()
        for key in MANUAL_REQUIRED:
            if not fields.get(key):
                problems.append(f"{path.relative_to(ROOT)}: campo '{key}' ausente no front matter")
        chapters.append(fields)
    ids = [c.get("id", "") for c in chapters]
    for chapter_id in sorted({i for i in ids if i and ids.count(i) > 1}):
        problems.append(f"docs/manual: id de capítulo duplicado '{chapter_id}'")
    return chapters, problems


def sitemap_leaves() -> list[str]:
    """Caminhos-folha do sitemap (UI-UX §2), montados a partir da árvore por indentação."""
    text = (ROOT / "docs/UI-UX.md").read_text(encoding="utf-8")
    match = SITEMAP_BLOCK.search(text)
    if match is None:
        raise SystemExit("docs/UI-UX.md: bloco do sitemap não encontrado (## 2. Sitemap)")
    stack: list[dict[str, object]] = []
    nodes: list[dict[str, object]] = []
    for line in match.group(1).splitlines():
        top = re.match(r"^(/\S*)", line)
        if top:
            stack = []
            node: dict[str, object] = {"depth": -1, "path": top.group(1).rstrip("/") or "/", "kids": False}
            nodes.append(node)
            stack.append(node)
            continue
        tree = TREE_LINE.match(line)
        if tree is None or tree.group(2).startswith("?"):
            continue  # abas (?tab=...) são parâmetros de URL, não rotas
        depth = len(tree.group(1))
        while stack and int(str(stack[-1]["depth"])) >= depth:
            stack.pop()
        if not stack:
            continue
        parent = stack[-1]
        parent["kids"] = True
        path = f"{str(parent['path']).rstrip('/')}/{tree.group(2)}"
        node = {"depth": depth, "path": path, "kids": False}
        nodes.append(node)
        stack.append(node)
    return sorted(str(n["path"]) for n in nodes if not n["kids"])


def covers(chapter_route: str, route: str) -> bool:
    if chapter_route == "/":
        return route == "/"
    return route == chapter_route or route.startswith(chapter_route + "/")


def check_manual() -> list[str]:
    """Todo capítulo tem front matter; toda rota-folha do sitemap tem capítulo (ou está em MANUAL_EXEMPT)."""
    chapters, problems = manual_chapters()
    routes = [c.get("route", "") for c in chapters if c.get("route")]
    for leaf in sitemap_leaves():
        covered = any(covers(route, leaf) for route in routes)
        if covered and leaf in MANUAL_EXEMPT:
            problems.append(f"docs/manual: '{leaf}' já tem capítulo; remova de MANUAL_EXEMPT")
        elif not covered and leaf not in MANUAL_EXEMPT:
            problems.append(f"docs/manual: rota '{leaf}' do sitemap sem capítulo")
    leaves = set(sitemap_leaves())
    for stale in sorted(MANUAL_EXEMPT - leaves):
        problems.append(f"docs/manual: '{stale}' em MANUAL_EXEMPT não existe no sitemap")
    return problems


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

    problems.extend(check_manual())
    print(f"tabelas definidas: {len(tables)} | ADRs: {len(adrs)} | tarefas: {len(tasks)}")
    if problems:
        print("\n".join(sorted(set(problems))))
        return 1
    print("documentação consistente")
    return 0


if __name__ == "__main__":
    sys.exit(main())
