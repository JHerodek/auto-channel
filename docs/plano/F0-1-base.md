# F0, Fundação (parte 1): esqueletos, banco, API e segredos

> Leia primeiro [README.md](README.md) (regras de ouro, gates, quando parar). Tarefas: F0-T01 a F0-T12.
> Backend em `backend/`, pacote `autochannel` em `backend/src/autochannel/`. Os comandos `uv` rodam em `backend/`; os `pnpm`, na pasta da parte.

## Estado de partida (já feito)

### F0-T01 · Inicializar git, monorepo, `.env.example`
Concluída. Existem `backend/`, `frontend/`, `desktop/`, `infra/` (com `.gitkeep`), `.env.example`, `LICENSE`, `NOTICE`.

### F0-T02 · `ffmpeg.lock` + `scripts/fetch-ffmpeg` + `THIRD_PARTY_NOTICES.md`
Concluída. `python scripts/fetch-ffmpeg` baixa o FFmpeg para `tools/ffmpeg/` e confere o SHA-256.

### F0-T03 · Backend: uv, Ruff, mypy, pytest-cov, `/healthz`
Concluída. `backend/pyproject.toml` (Ruff `E,W,F,I,B,UP,SIM,RUF,N,ASYNC,S,PT`, mypy estrito, cobertura 80%), `create_app()` em `backend/src/autochannel/api/main.py` com `GET /healthz`, teste em `backend/tests/test_healthz.py`.

---

### F0-T04 · Frontend: Vite + React + TS strict, Tailwind, shadcn/ui, ESLint + Prettier, Vitest
**Branch:** `feat/f0-t04-frontend-skeleton` · **Tempo:** ~4 h (7 passos) · **Depende de:** F0-T01
**Leia antes:** `docs/FRONTEND.md` §2, §3, §4 (tokens), §11. `.claude/rules/code-style.md` (seção TypeScript).
**Resultado observável:** `pnpm dev` abre uma página "Auto-Channel" com tema claro/escuro por tokens; `pnpm lint && pnpm typecheck && pnpm test` ficam verdes.

> Atenção: pode haver outro worktree trabalhando nesta tarefa (`git worktree list`). Se `frontend/package.json` já existir, **pare** e pergunte.

**Passo 1 — Projeto Vite (arquivos: `frontend/*`; ~20 min)**
Faça, a partir da raiz:
```bash
rm frontend/.gitkeep
cd frontend
pnpm create vite@latest . --template react-ts   # se perguntar sobre pasta não vazia: "Ignore files and continue"
pnpm install
```
**Verifique:** `pnpm build` → termina sem erro e cria `frontend/dist/`. (`dist/` precisa estar no `.gitignore`; confira com `git status`.)
Se falhar: Node < 20 → peça ao usuário para atualizar o Node.

**Passo 2 — TypeScript estrito e script `typecheck` (arquivos: `tsconfig.app.json`, `package.json`; ~10 min)**
Em `tsconfig.app.json`, em `compilerOptions`, confirme `"strict": true` e acrescente `"noUncheckedIndexedAccess": true` e o alias:
```json
"baseUrl": ".",
"paths": { "@/*": ["src/*"] }
```
No `vite.config.ts`, acrescente `resolve: { alias: { "@": path.resolve(__dirname, "src") } }` (`import path from "node:path"`; `pnpm add -D @types/node`). No `package.json`: `"typecheck": "tsc -b"`.
**Verifique:** `pnpm typecheck` → sem saída e código 0. Teste de sanidade: escreva `const x: number = "a"` em `src/App.tsx`, veja o erro, desfaça.

**Passo 3 — Tailwind + tokens de tema (arquivos: `vite.config.ts`, `src/styles/tokens.css`, `src/styles/globals.css`, `src/main.tsx`; ~40 min)**
Confirme os passos atuais do Tailwind com Vite no Context7. Esboço (Tailwind 4):
```bash
pnpm add tailwindcss @tailwindcss/vite
```
`vite.config.ts`: `import tailwindcss from "@tailwindcss/vite"` e `plugins: [react(), tailwindcss()]`.
`src/styles/globals.css`:
```css
@import "tailwindcss";
@import "./tokens.css";
@custom-variant dark (&:where(.dark, .dark *));
@theme inline {
  --color-bg: var(--bg);
  --color-surface: var(--surface);
  --color-surface-2: var(--surface-2);
  --color-text: var(--text);
  --color-muted: var(--muted);
  --color-border: var(--border);
  --color-accent: var(--accent);
  --color-success: var(--success);
  --color-warning: var(--warning);
  --color-danger: var(--danger);
}
body { background: var(--bg); color: var(--text); font-size: 14px; }
```
`src/styles/tokens.css`: copie os valores da tabela de `docs/FRONTEND.md` §4. `:root { --bg: #f6f6f9; --surface: #ffffff; … }` e `.dark { --bg: #181a1e; --surface: #202528; … }` (todos os 10 tokens, mais `--radius-card: 1.2rem; --radius-control: 0.6rem; --radius-pill: 999px`). Importe `./styles/globals.css` em `src/main.tsx` (troque o `index.css`/`App.css` do template e apague-os).
**Verifique:** no `App.tsx`, `<div className="bg-surface text-text p-6 rounded-[var(--radius-card)]">Auto-Channel</div>`; `pnpm dev` → o cartão aparece branco sobre fundo cinza-claro. No DevTools, adicione a classe `dark` em `<html>` → fica escuro.
Se falhar: classe `bg-surface` sem efeito → o bloco `@theme inline` não está sendo lido; confira o `@import` e o plugin.

**Passo 4 — shadcn/ui + lucide (arquivos: `components.json`, `src/components/ui/button.tsx`, `src/lib/utils.ts`; ~30 min)**
```bash
pnpm dlx shadcn@latest init     # base: neutral; aliases: @/components, @/lib/utils
pnpm dlx shadcn@latest add button
pnpm add lucide-react
```
Confira os alias em `components.json` (`components` → `@/components`, `ui` → `@/components/ui`). **Não** deixe o shadcn sobrescrever `tokens.css`: se ele acrescentar variáveis próprias em `globals.css`, mantenha os nossos tokens e mapeie as dele para eles.
**Verifique:** use `<Button>Teste</Button>` no `App.tsx`; `pnpm dev` mostra o botão nos dois temas, sem cor literal nova no código (`grep -rE "#[0-9a-fA-F]{3,6}" src --include=*.tsx` → nada).

**Passo 5 — ESLint + Prettier (arquivos: `eslint.config.js`, `.prettierrc`, `.prettierignore`, `package.json`; ~30 min)**
```bash
pnpm add -D prettier eslint-config-prettier eslint-plugin-jsx-a11y
```
`.prettierrc`: `{ "printWidth": 100, "semi": true, "singleQuote": false, "trailingComma": "all" }`. `.prettierignore`: `dist`, `coverage`, `pnpm-lock.yaml`, `src/api/schema.d.ts`. No `eslint.config.js`, acrescente `jsxA11y.flatConfigs.recommended` e `eslintConfigPrettier` por último. Scripts: `"lint": "eslint . && prettier --check ."`, `"format": "prettier --write ."`.
Rode `pnpm format` uma vez.
**Verifique:** `pnpm lint` → código 0. Teste: troque `<button>` por `<div onClick={…}>` num arquivo, veja o aviso de a11y, desfaça.

**Passo 6 — Vitest + Testing Library (arquivos: `vite.config.ts`, `src/test/setup.ts`, `src/App.test.tsx`; ~40 min)**
```bash
pnpm add -D vitest @vitest/coverage-v8 jsdom @testing-library/react @testing-library/jest-dom @testing-library/user-event
```
`vite.config.ts` (use `defineConfig` de `vitest/config`):
```ts
test: {
  environment: "jsdom",
  globals: true,
  setupFiles: ["./src/test/setup.ts"],
  coverage: {
    provider: "v8",
    include: ["src/**/*.{ts,tsx}"],
    exclude: ["src/main.tsx", "src/test/**", "src/components/ui/**", "src/api/schema.d.ts", "src/**/*.test.{ts,tsx}"],
    thresholds: { lines: 80, functions: 80, branches: 80, statements: 80 },
  },
},
```
`src/test/setup.ts`: `import "@testing-library/jest-dom/vitest";`. Teste:
```tsx
import { render, screen } from "@testing-library/react";
import App from "./App";

it("shows the app name", () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: "Auto-Channel" })).toBeInTheDocument();
});
```
(O `App` deve ter `<h1>Auto-Channel</h1>`.) Scripts: `"test": "vitest run --coverage"`, `"test:watch": "vitest"`. Adicione `"types": ["vitest/globals", "@testing-library/jest-dom"]` ao `tsconfig.app.json` se o `typecheck` reclamar.
**Verifique:** `pnpm test` → 1 teste passa e a tabela de cobertura mostra `App.tsx` ≥ 80%.

**Passo 7 — Estrutura de pastas e catálogo de textos (arquivos: `src/**/.gitkeep`, `src/locales/pt-BR.json`; ~15 min)**
Crie as pastas de `docs/FRONTEND.md` §3: `src/app`, `src/components`, `src/features`, `src/lib`, `src/hooks`, `src/styles`, `src/locales`, `src/api` (cada vazia com `.gitkeep`). Crie `src/locales/pt-BR.json` com `{ "app": { "name": "Auto-Channel" } }` e use `t("app.name")` via um helper simples `src/lib/i18n.ts` (função `t(key)` que busca por caminho no JSON; teste unitário com 2 casos: chave existente e chave ausente devolve a própria chave).
**Fechamento:** gate do frontend (`pnpm lint && pnpm typecheck && pnpm test`) · `pnpm build` · docs: no `CLAUDE.md` confirme que os comandos do frontend existem exatamente como escritos · marcar `- [x] **F0-T04**` · commit: `feat(frontend): esqueleto Vite + React + Tailwind + shadcn + Vitest`.

---

### F0-T05 · Docker Compose de dev (perfil `local`)
**Branch:** `feat/f0-t05-docker-compose` · **Tempo:** ~3 h (5 passos) · **Depende de:** F0-T02, F0-T03, F0-T04
**Leia antes:** `docs/ARQUITETURA.md` §8.2, `scripts/fetch-ffmpeg` (cabeçalho), `.env.example`.
**Resultado observável:** `docker compose --profile local up -d` sobe `app` (API em `127.0.0.1:8000`) e `frontend` (`127.0.0.1:5173`); `curl http://127.0.0.1:8000/healthz` devolve `{"status":"ok",…}`.

> Pode haver outro worktree com esta tarefa (`../Auto-Channel-compose`). Se `docker-compose.yml` já existir, **pare** e pergunte.

**Passo 1 — Dockerfile do backend (arquivo: `infra/docker/backend.Dockerfile`; ~40 min)**
```dockerfile
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends curl xz-utils ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY ffmpeg.lock ./ffmpeg.lock
COPY scripts/fetch-ffmpeg ./scripts/fetch-ffmpeg
RUN python scripts/fetch-ffmpeg --dest /opt/ffmpeg
ENV PATH="/opt/ffmpeg:/opt/ffmpeg/bin:${PATH}" UV_LINK_MODE=copy
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-install-project
COPY backend/ ./
RUN uv sync --frozen
CMD ["uv", "run", "uvicorn", "autochannel.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
```
O `0.0.0.0` vale **só dentro do container** (CLAUDE.md); a exposição à máquina é limitada a `127.0.0.1` no compose (passo 3). Confirme no log do `fetch-ffmpeg` onde fica o executável e ajuste o `PATH`.
**Verifique:** `docker build -f infra/docker/backend.Dockerfile -t autochannel-app .` (a partir da raiz) → `Successfully built`/`naming to …`; `docker run --rm autochannel-app ffmpeg -version` → primeira linha com `8.1.3`.

**Passo 2 — Dockerfile do frontend (arquivo: `infra/docker/frontend.Dockerfile`; ~20 min)**
```dockerfile
FROM node:22-alpine
RUN corepack enable
WORKDIR /app
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
CMD ["pnpm", "dev", "--host", "0.0.0.0", "--port", "5173"]
```
**Verifique:** `docker build -f infra/docker/frontend.Dockerfile -t autochannel-frontend .` → conclui.

**Passo 3 — `docker-compose.yml` (arquivo na raiz; ~30 min)**
```yaml
services:
  app:
    profiles: ["local"]
    build: { context: ., dockerfile: infra/docker/backend.Dockerfile }
    env_file: [.env]
    environment:
      DATABASE_URL: sqlite+aiosqlite:////data/autochannel.db
      AUTOCHANNEL_IN_CONTAINER: "1"
    ports: ["127.0.0.1:8000:8000"]
    volumes:
      - ./data:/data
      - ./backend/src:/app/backend/src
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"]
      interval: 10s
      timeout: 3s
      retries: 5
  frontend:
    profiles: ["local"]
    build: { context: ., dockerfile: infra/docker/frontend.Dockerfile }
    environment:
      VITE_API_TARGET: http://app:8000
    ports: ["127.0.0.1:5173:5173"]
    volumes: ["./frontend/src:/app/src"]
    depends_on: { app: { condition: service_healthy } }
```
Garanta que `data/` está no `.gitignore`. Se o `.env` não existir, o usuário precisa copiar `.env.example` → `.env` (documente no passo 5).
**Verifique:** `docker compose --profile local config` → imprime o YAML resolvido sem erro.

**Passo 4 — Proxy do Vite para `/api` (arquivo: `frontend/vite.config.ts`; ~15 min)**
```ts
server: {
  proxy: { "/api": { target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8000", changeOrigin: false } },
},
```
Observação para a F0-T09: com o proxy, o `Host` chega como `app:8000` no container; a allowlist de Host da API terá uma variável `AUTOCHANNEL_EXTRA_HOSTS` (já prevista na ficha da T09).
**Verifique:** `pnpm lint && pnpm typecheck` no frontend → verdes.

**Passo 5 — Subir e documentar (arquivos: `docs/guias/ambiente-dev.md`; ~40 min)**
```bash
cp .env.example .env
docker compose --profile local up -d --build
docker compose ps
curl -s http://127.0.0.1:8000/healthz
```
Crie `docs/guias/ambiente-dev.md` (pt-BR) com: requisitos (Docker, uv, pnpm, Node 22), os comandos acima, como ver logs (`docker compose logs -f app`), como parar (`docker compose --profile local down`). Atualize a legenda do `docs/README.md` (`ambiente-dev.md` de 📝 para ✅).
**Verifique:** `docker compose ps` → `app` e `frontend` em `running`/`healthy`; `curl` → `{"status":"ok","version":"0.1.0"}`; abrir `http://127.0.0.1:5173` mostra a página.
**Fechamento:** `python scripts/check_docs.py` · marcar `- [x] **F0-T05**` · commit: `chore(infra): Docker Compose de desenvolvimento (perfil local)`.

---

### F0-T06 · CI (GitHub Actions)
**Branch:** `feat/f0-t06-ci` · **Tempo:** ~4 h (5 passos) · **Depende de:** F0-T02, F0-T03, F0-T04
**Leia antes:** `scripts/fetch-ffmpeg` (cabeçalho), `docs/PLANO-DESENVOLVIMENTO.md` §6.
**Resultado observável:** um PR dispara 3 jobs verdes: `backend`, `frontend`, `docs`.

**Passo 1 — Esqueleto do workflow e job `docs` (arquivo: `.github/workflows/ci.yml`; ~20 min)**
```yaml
name: CI
on:
  pull_request:
  push: { branches: [main] }
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
permissions: { contents: read }
jobs:
  docs:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: python scripts/check_docs.py
```
**Verifique:** valide a sintaxe: `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/ci.yml'))"` (se faltar `yaml`, use `uvx --from pyyaml python -c …`) → sem saída.

**Passo 2 — FFmpeg fixado com cache (mesmo arquivo; ~30 min)**
Passo reutilizável nos jobs que precisam de FFmpeg (backend):
```yaml
      - uses: actions/cache@v4
        id: ffmpeg-cache
        with:
          path: tools/ffmpeg
          key: ffmpeg-${{ runner.os }}-${{ hashFiles('ffmpeg.lock') }}
      - run: python scripts/fetch-ffmpeg
      - run: tools/ffmpeg/bin/ffmpeg -version | head -1
```
(Confira o caminho real do executável na saída do `fetch-ffmpeg`; o script pula o download se o cache bater.)
**Verifique (depois do push, ação do usuário):** o passo `ffmpeg -version` imprime `8.1.3`.

**Passo 3 — Job `backend` (mesmo arquivo; ~40 min)**
```yaml
  backend:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: backend } }
    env:
      DATABASE_URL: sqlite+aiosqlite:///${{ runner.temp }}/ci.db
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
        with: { enable-cache: true }
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      # (passos de FFmpeg do passo 2, com working-directory: .)
      - run: uv sync --frozen
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run mypy
      - run: uv run pytest --cov=autochannel --cov-fail-under=80
```
**Verifique:** localmente rode os mesmos 4 comandos `uv run …` → verdes (o CI só repete isso).

**Passo 4 — Job `frontend` (mesmo arquivo; ~30 min)**
```yaml
  frontend:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: frontend } }
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
      - uses: actions/setup-node@v4
        with: { node-version: 22, cache: pnpm, cache-dependency-path: frontend/pnpm-lock.yaml }
      - run: pnpm install --frozen-lockfile
      - run: pnpm lint
      - run: pnpm typecheck
      - run: pnpm test
```
Para o `pnpm/action-setup` achar a versão, o `package.json` do frontend precisa de `"packageManager": "pnpm@<versão>"` (confira com `pnpm --version` e acrescente).
**Verifique:** `pnpm lint && pnpm typecheck && pnpm test` local → verdes.

**Passo 5 — Abrir o PR e conferir (ação do usuário; ~20 min)**
Peça ao usuário para dar `git push` da branch e abrir o PR (você **não** faz push). Quando ele avisar, leia o resultado com `gh run list --limit 3` e `gh run view <id> --log-failed` se algo falhar; corrija e repita.
**Fechamento:** os 3 jobs verdes no PR · registrar no `CLAUDE.md` (seção Comandos) a existência do CI, se ainda não estiver · marcar `- [x] **F0-T06**` · commit: `ci: lint, typecheck e testes de backend e frontend + check_docs`.

---

### F0-T07 · SQLAlchemy async + aiosqlite (WAL), Alembic em batch, migração inicial
**Branch:** `feat/f0-t07-database` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T03
**Leia antes:** `docs/ARQUITETURA.md` §1.3 (portabilidade), `docs/MODELO-DADOS.md` (seções `users` e `projects`), skill `/migration`.
**Resultado observável:** `uv run alembic upgrade head` cria `data/autochannel.db` com as tabelas `users` (1 linha) e `projects`; o teste confirma `journal_mode = wal`.

**Passo 1 — Dependências e configuração (arquivos: `autochannel/config.py`, teste; ~30 min)**
```bash
cd backend
uv add "sqlalchemy[asyncio]>=2.0" aiosqlite alembic pydantic-settings
```
`autochannel/config.py`:
```python
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///./data/autochannel.db"
    app_master_key: str = ""
    deploy_profile: str = "dev"   # dev | desktop | hybrid

@lru_cache
def get_settings() -> Settings:
    return Settings()
```
Teste `tests/unit/test_config.py`: com `monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///x.db")` e `Settings()` (sem cache) → `database_url == "sqlite+aiosqlite:///x.db"`; sem env → valor padrão.
**Verifique:** `uv run pytest tests/unit/test_config.py` → 2 passed.

**Passo 2 — Engine com PRAGMAs (arquivos: `autochannel/db/engine.py`, `db/session.py`, `db/__init__.py`; ~45 min)**
```python
# db/engine.py
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

def create_engine(url: str) -> AsyncEngine:
    engine = create_async_engine(url, future=True)

    @event.listens_for(engine.sync_engine, "connect")
    def _pragmas(dbapi_connection, _record) -> None:  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    return engine
```
```python
# db/session.py
from collections.abc import AsyncIterator
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
```
Teste de integração `tests/integration/db/test_engine.py` com fixture `engine` em `tests/conftest.py` (cria o engine num arquivo `tmp_path / "t.db"` e faz `await engine.dispose()` no fim):
```python
async def test_pragmas_are_applied(engine):
    async with engine.connect() as conn:
        assert (await conn.exec_driver_sql("PRAGMA journal_mode")).scalar() == "wal"
        assert (await conn.exec_driver_sql("PRAGMA foreign_keys")).scalar() == 1
```
Configure `asyncio_mode = "auto"` no `pyproject.toml` (`uv add --dev pytest-asyncio`; `[tool.pytest.ini_options] asyncio_mode = "auto"`).
**Verifique:** `uv run pytest tests/integration/db -q` → 1 passed.
Se falhar: `journal_mode` devolve `delete` → o PRAGMA rodou antes de abrir arquivo em disco; confirme que a URL aponta para arquivo e não `:memory:`.

**Passo 3 — Base declarativa e mixins (arquivos: `autochannel/db/base.py`; ~40 min)**
```python
import uuid
from datetime import UTC, datetime
from sqlalchemy import DateTime, ForeignKey, MetaData, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

def utcnow() -> datetime:
    return datetime.now(UTC)

class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)

class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

class ProjectScopedMixin:
    @declared_attr
    def project_id(cls) -> Mapped[uuid.UUID]:  # noqa: N805
        return mapped_column(Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
```
A convenção de nomes é obrigatória: sem ela o Alembic em modo batch não consegue remover constraints no SQLite.
**Verifique:** `uv run mypy` → sem erros.

**Passo 4 — Modelos `User` e `Project` (arquivos: `db/models/__init__.py`, `db/models/user.py`, `db/models/project.py`; ~50 min)**
Campos exatos em `docs/MODELO-DADOS.md` (`users`, `projects`). Garantia de **linha única** em `users`:
```python
singleton: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa.true())
__table_args__ = (
    UniqueConstraint("singleton", name="uq_users_singleton"),
    CheckConstraint("singleton = 1", name="singleton_true"),
)
```
`Project`: `slug` único, `status` com valores `active|paused|archived` (use `Enum(..., native_enum=False)` com `ProjectStatus` definido em `domain/project.py`; crie o enum agora, sem lógica), `automation_level` SmallInteger com `CheckConstraint("automation_level BETWEEN 0 AND 3")`. Importe os modelos em `db/models/__init__.py` (o Alembic precisa deles registrados).
Teste `tests/integration/db/test_models.py`: criar `User` duas vezes → a segunda falha com `IntegrityError`; criar dois `Project` com o mesmo `slug` → `IntegrityError`.
**Verifique:** `uv run pytest tests/integration/db -q` → todos passam.

**Passo 5 — Alembic async com batch (arquivos: `backend/alembic.ini`, `backend/migrations/env.py`; ~60 min)**
```bash
uv run alembic init -t async migrations
```
Em `migrations/env.py`: `from autochannel.db.base import Base`, `import autochannel.db.models`, `target_metadata = Base.metadata`, e **`render_as_batch=True`** em `context.configure(...)` (nas duas funções, online e offline). A URL vem de `get_settings().database_url`, não do `alembic.ini` (apague `sqlalchemy.url` de lá). Crie a pasta `data/` se não existir (`Path("data").mkdir(exist_ok=True)` no início do `env.py` quando a URL é SQLite relativa).
**Verifique:** `uv run alembic current` → roda sem erro (sem revisões ainda).

**Passo 6 — Migração inicial e teste de ida e volta (arquivos: `migrations/versions/0001_initial.py`, `tests/integration/db/test_migrations.py`; ~60 min)**
```bash
uv run alembic revision --autogenerate -m "initial users and projects" --rev-id 0001
```
Revise o arquivo: confirme `users` e `projects`, o `CheckConstraint` e os nomes de constraint pela convenção. Acrescente ao `upgrade()` a **linha única** de `users`:
```python
op.bulk_insert(users_table, [{"id": uuid.uuid4(), "name": "Usuário", "theme": "system", "locale": "pt-BR", "login_enabled": False, "singleton": True, ...}])
```
(preencha os campos obrigatórios; use a skill `/migration` para a revisão). Teste: aplica `upgrade head`, confere `SELECT count(*) FROM users` = 1, roda `downgrade base`, depois `upgrade head` de novo, usando a API `alembic.command` com `Config` e a URL num arquivo de `tmp_path` (por variável de ambiente `DATABASE_URL` via `monkeypatch` + `get_settings.cache_clear()`).
**Verifique:** `uv run alembic upgrade head && uv run alembic downgrade base && uv run alembic upgrade head` → 3 execuções sem erro; `uv run pytest tests/integration/db -q` → verde.
**Fechamento:** gate do backend · atualizar `docs/MODELO-DADOS.md` se algum campo mudou · marcar `- [x] **F0-T07**` · commit: `feat(db): SQLAlchemy async, SQLite WAL, Alembic e migração inicial`.

---

### F0-T08 · Convenções da API: `/api/v1`, RFC 9457, paginação, OpenAPI
**Branch:** `feat/f0-t08-api-conventions` · **Tempo:** ~5 h (5 passos) · **Depende de:** F0-T03
**Leia antes:** `.claude/rules/api-conventions.md` (inteiro).
**Resultado observável:** erros saem como `application/problem+json`; existe `GET /api/v1/system/version`; `openapi.json` é exportável por comando.

**Passo 1 — Reorganizar testes e criar o roteador v1 (arquivos: `api/v1/router.py`, `api/v1/system.py`, `api/main.py`; ~30 min)**
Mova `backend/tests/test_healthz.py` para `backend/tests/unit/api/test_healthz.py` (`git mv`) e renomeie a função para `test_healthz_returns_ok`. Crie:
```python
# api/v1/router.py
from fastapi import APIRouter
from autochannel.api.v1 import system

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(system.router)
```
```python
# api/v1/system.py
from fastapi import APIRouter
from pydantic import BaseModel
from autochannel import __version__

router = APIRouter(prefix="/system", tags=["system"])

class VersionOut(BaseModel):
    version: str

@router.get("/version", response_model=VersionOut)
async def get_version() -> VersionOut:
    return VersionOut(version=__version__)
```
No `create_app()`: `app.include_router(api_v1)`. O `/healthz` fica na raiz.
**Verifique:** `uv run pytest tests/unit/api -q` → passa; teste novo `GET /api/v1/system/version` → 200 `{"version": "0.1.0"}`.

**Passo 2 — Erros de domínio e Problem Details (arquivos: `domain/errors.py`, `api/errors.py`; ~60 min)**
```python
# domain/errors.py
class DomainError(Exception):
    def __init__(self, code: str, title: str, status: int = 400, detail: str | None = None) -> None:
        super().__init__(title)
        self.code, self.title, self.status, self.detail = code, title, status, detail
```
`api/errors.py`: função `problem_response(request, status, title, code, detail=None, errors=None)` que devolve `JSONResponse(..., media_type="application/problem+json")` com o corpo:
```json
{"type": "about:blank", "title": "Slug já existe", "status": 409, "detail": null,
 "instance": "/api/v1/projects", "code": "project.slug_taken", "errors": []}
```
e `register_error_handlers(app)` com 3 handlers: `DomainError` → status do erro; `StarletteHTTPException` → `code` = `http.<status>`; `RequestValidationError` → 422, `code="validation.failed"`, `errors=[{"field": "body.name", "message": "..."}]` (campo = `".".join(map(str, loc))`). O `detail` nunca carrega traceback.
Testes: rota de teste que levanta `DomainError("x.test", "Título", 409)` → 409, `content-type` começa com `application/problem+json`, `code == "x.test"`; corpo inválido → 422 com `errors[0].field`; rota inexistente → 404 problem+json.
**Verifique:** `uv run pytest tests/unit/api -q` → verdes.

**Passo 3 — Paginação por cursor (arquivos: `api/pagination.py`; ~60 min)**
```python
class Page(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None

def encode_cursor(values: list[str | int | float]) -> str: ...   # base64url(json)
def decode_cursor(cursor: str) -> list[str | int | float]: ...   # DomainError("pagination.invalid_cursor", status=400)

class PageParams:  # dependência
    limit: int = Query(50, ge=1, le=200)
    cursor: str | None = None
```
Exemplo: `encode_cursor(["2026-11-17T10:00:00Z", "a1b2"])` decodifica para a mesma lista. Testes: ida e volta; cursor `"@@@"` → `DomainError`; `limit=201` → 422.
**Verifique:** testes de paginação passam.

**Passo 4 — OpenAPI estável e exportação (arquivos: `api/main.py`, `api/export_openapi.py`; ~40 min)**
No `FastAPI(...)`: `generate_unique_id_function=lambda route: f"{route.tags[0]}_{route.name}"` (todas as rotas precisam de `tags`). `export_openapi.py`:
```python
def main(path: str) -> None:
    Path(path).write_text(json.dumps(create_app().openapi(), indent=2, ensure_ascii=False), encoding="utf-8")
if __name__ == "__main__":
    main(sys.argv[1])
```
Teste: `create_app().openapi()["paths"]["/api/v1/system/version"]["get"]["operationId"] == "system_get_version"`.
**Verifique:** `uv run python -m autochannel.api.export_openapi ../frontend/openapi.json` → cria o arquivo (adicione `frontend/openapi.json` ao `.gitignore`? **não**: ele é versionado e conferido no CI na T17a).

**Passo 5 — Fechamento (~20 min)**
Gate do backend · atualizar `.claude/rules/api-conventions.md` só se algo divergiu · marcar `- [x] **F0-T08**` · commit: `feat(api): prefixo /api/v1, RFC 9457, paginação por cursor e export do OpenAPI`.

---

### F0-T09 · Segurança da API local (ADR-012)
**Branch:** `feat/f0-t09-api-security` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T08
**Leia antes:** `docs/ARQUITETURA.md` §6 (bloco "Proteção da API local"), ADR-012, `.claude/rules/testing.md` ("Segurança local").
**Resultado observável:** requisição com `Host` estranho, `Origin` estranho ou sem token é recusada; `/healthz` continua aberto; os testes de ataque passam.

**Passo 1 — Logging e token da instância (arquivos: `autochannel/logging.py`, `api/security.py`; ~40 min)**
```bash
uv add structlog
```
`logging.py`: `configure_logging()` com `structlog` (JSON no desktop, console no dev). `api/security.py`:
```python
@dataclass(frozen=True)
class SecuritySettings:
    token: str
    port: int
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]

def build_security_settings(port: int, extra_hosts: str = "", dev_origins: str = "") -> SecuritySettings:
    token = secrets.token_urlsafe(32)
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}", *[h for h in extra_hosts.split(",") if h])
    origins = (f"http://127.0.0.1:{port}", f"http://localhost:{port}", *[o for o in dev_origins.split(",") if o])
    return SecuritySettings(token, port, hosts, origins)
```
Variáveis: `AUTOCHANNEL_EXTRA_HOSTS` (ex.: `app:8000` no compose) e `AUTOCHANNEL_DEV_ORIGINS` (ex.: `http://127.0.0.1:5173,http://localhost:5173`). Em `dev`, imprima o token no log de inicialização (uma vez): `log.info("instance_token", token=…)`. **Nunca** logue o token fora do perfil `dev`.
**Verifique:** teste unitário: `build_security_settings(8000, "app:8000")` contém `app:8000`; dois tokens consecutivos são diferentes.

**Passo 2 — Middleware ASGI de Host, Origin e token (arquivo: `api/security.py`; ~90 min)**
Use **middleware ASGI puro** (não `BaseHTTPMiddleware`: atrapalha SSE). Esboço:
```python
class LocalSecurityMiddleware:
    EXEMPT = {"/healthz", "/api/v1/session/bootstrap"}
    MUTATING = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, app: ASGIApp, cfg: SecuritySettings) -> None: ...

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        # 1) Host na allowlist (anti DNS rebinding) -> 400
        # 2) Origin: se presente em método mutável ou no caminho /api/v1/events, tem de estar na allowlist -> 403
        # 3) Token: exceto EXEMPT, exige cookie "ac_token" (ou header "Authorization: Bearer") igual ao token
        #    comparado com hmac.compare_digest -> 401
        # 4) Cabeçalhos de segurança na resposta
```
Respostas de recusa no formato Problem Details (reuse `problem_response` da T08): códigos `security.invalid_host` (400), `security.invalid_origin` (403), `security.missing_token` / `security.invalid_token` (401). Sem `Origin` em método mutável: **permitido** se o token for válido (cliente que não é navegador). Registre no `create_app(security: SecuritySettings | None = None)` (parâmetro para os testes injetarem a configuração).
**Verifique:** `uv run mypy` → sem erro de tipo no middleware.

**Passo 3 — Endpoint de bootstrap do cookie (arquivos: `api/v1/session.py`; ~30 min)**
`POST /api/v1/session/bootstrap` com corpo `{"token": "..."}`: se bater (comparação em tempo constante) → `204` + `Set-Cookie: ac_token=<token>; HttpOnly; SameSite=Strict; Path=/`; senão 401 `security.invalid_token`. (No desktop, o Electron injeta o cookie direto; este endpoint serve ao dev, ver a tela de token da F0-T17a.)
**Verifique:** teste: bootstrap certo → cookie presente com os atributos `httponly` e `samesite=strict`.

**Passo 4 — Cabeçalhos de segurança (arquivo: `api/security.py`; ~20 min)**
Em toda resposta: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (as respostas da API são JSON; a CSP da SPA entra quando o backend servir a SPA, F2). **Não** configure `CORSMiddleware`.
**Verifique:** teste: `GET /healthz` traz os 4 cabeçalhos e **não** traz `access-control-allow-origin`.

**Passo 5 — Bind apenas em `127.0.0.1` (arquivos: `autochannel/server.py`, `autochannel/cli.py` mínimo; ~40 min)**
`server.py`: `def serve(host: str = "127.0.0.1", port: int = 8000)` que recusa `host != "127.0.0.1"` levantando `SystemExit` com mensagem pt-BR, **exceto** se `AUTOCHANNEL_IN_CONTAINER=1` (container de dev) — e só então aceita `0.0.0.0`. Teste: `serve(host="0.0.0.0")` sem a variável → `SystemExit`; com a variável, não levanta (mocke `uvicorn.run`).
**Verifique:** `uv run pytest tests/unit -q -k serve` → verde.

**Passo 6 — Testes de ataque (arquivo: `tests/integration/api/test_security.py`; ~90 min)**
Use `TestClient(create_app(cfg), base_url="http://127.0.0.1:8000")` com `cfg = build_security_settings(8000)`. Tabela de casos (`@pytest.mark.parametrize`):

| Caso | Requisição | Esperado |
|---|---|---|
| Host forjado | `Host: evil.example` | 400 `security.invalid_host` |
| Rebinding | `Host: 127.0.0.1.evil.example:8000` | 400 |
| Sem token | `GET /api/v1/system/version` | 401 `security.missing_token` |
| Token errado | cookie `ac_token=abc` | 401 `security.invalid_token` |
| Token certo | cookie correto | 200 |
| Origin hostil (CSRF) | `POST` com `Origin: https://evil.example` + token certo | 403 `security.invalid_origin` |
| Origin local | `POST` com `Origin: http://127.0.0.1:8000` | passa na segurança |
| healthz aberto | `GET /healthz` sem token | 200 |
| Preflight | `OPTIONS` com `Origin` | sem `access-control-allow-*` |
| SSE hostil | `GET /api/v1/events` com `Origin: https://evil.example` | 403 (rota de teste no app do teste até a T16) |

**Verifique:** `uv run pytest tests/integration/api/test_security.py -q` → todos passam.
**Fechamento:** gate do backend · atualizar `.env.example` com `AUTOCHANNEL_EXTRA_HOSTS` e `AUTOCHANNEL_DEV_ORIGINS` · no `docker-compose.yml` (se existir) defina `AUTOCHANNEL_EXTRA_HOSTS: app:8000` e `AUTOCHANNEL_DEV_ORIGINS` · marcar `- [x] **F0-T09**` · commit: `feat(api): segurança local (Host, Origin, token por instância, bind 127.0.0.1)`. Peça revisão ao agente `security-auditor`.

---

### F0-T10 · CRUD de Projetos + isolamento por `project_id`
**Branch:** `feat/f0-t10-projects` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T07, F0-T09
**Leia antes:** `docs/MODELO-DADOS.md` (`projects`), `docs/UI-UX.md` §6.1, `.claude/rules/api-conventions.md` (Métodos).
**Resultado observável:** é possível criar, listar, editar, arquivar, restaurar e excluir (com `?confirm=<slug>`) projetos pela API.

**Passo 1 — Regras de domínio (arquivo: `domain/project.py`; ~40 min)**
Sem I/O. Conteúdo: `ProjectStatus` (já existe), `validate_slug(slug)` (`^[a-z0-9]+(-[a-z0-9]+)*$`, 3–40 caracteres → `DomainError("project.invalid_slug", …, 422)`), `slugify(name)` (`"Nutrição Mente"` → `"nutricao-mente"`, remove acentos com `unicodedata`), `archive(project)`/`restore(project)` que mudam `status` e levantam `DomainError("project.invalid_transition", …, 409)` se já estiver no estado.
Testes unitários (tabela): `slugify("Nutrição Mente") == "nutricao-mente"`; `validate_slug("Ab")` falha; arquivar duas vezes → 409.
**Verifique:** `uv run pytest tests/unit/domain -q` → verde.

**Passo 2 — Repositório (arquivo: `db/repositories/projects.py`; ~50 min)**
Funções `async`: `create(session, data) -> Project` (slug duplicado → `DomainError("project.slug_taken", …, 409)` capturando `IntegrityError`), `get(session, id)`, `get_by_slug`, `list_page(session, limit, cursor)` ordenada por `(created_at, id)` com cursor da T08, `update`, `delete`.
Teste de integração (banco em arquivo): criar → listar → paginar 3 projetos com `limit=2` (a 1ª página devolve `next_cursor`; a 2ª, `None`).
**Verifique:** `uv run pytest tests/integration/db -q -k projects` → verde.

**Passo 3 — Esquemas e rotas básicas (arquivos: `api/projects/schemas.py`, `api/projects/router.py`; ~70 min)**
`ProjectCreate` (name, niche, description, language="pt-BR", timezone="America/Sao_Paulo", audience, tone_of_voice, accent_color, automation_level=1; `slug` opcional, derivado do nome), `ProjectUpdate` (todos opcionais; `PATCH`), `ProjectOut`. Rotas: `POST /api/v1/projects` (201 + `Location`), `GET /api/v1/projects` (`Page[ProjectOut]`; filtro `?status=`), `GET /api/v1/projects/{project_id}`, `PATCH /api/v1/projects/{project_id}`. `tags=["projects"]`. Inclua o roteador em `api_v1`.
Exemplo de corpo de criação: `{"name": "NutriçãoMente", "niche": "saúde mental", "language": "pt-BR"}` → `{"id": "…", "slug": "nutricaomente", "status": "active", …}`.
**Verifique:** testes de API: criar → 201; criar de novo o mesmo nome → 409 `project.slug_taken`; `GET` inexistente → 404 `project.not_found`.

**Passo 4 — Ações e exclusão (arquivo: `api/projects/router.py`; ~50 min)**
`POST /projects/{id}/actions/archive`, `POST /projects/{id}/actions/restore`, `DELETE /projects/{id}?confirm=<slug>`: sem `confirm` ou com slug errado → 400 `project.confirm_required`; com slug certo → 204 e **remoção em cascata**. O `DELETE` sobre projeto que não está arquivado também é permitido (regra da API: só a exigência do `confirm`).
Teste de cascata: crie um `User`? Não; crie um `Project`, insira uma linha numa tabela de teste com `ProjectScopedMixin` (declare uma tabela só no teste) e confira que ela some ao excluir o projeto.
**Verifique:** testes → verdes; `DELETE` sem `confirm` devolve 400.

**Passo 5 — `get_project_context` e isolamento (arquivos: `api/deps.py`; ~50 min)**
```python
@dataclass(frozen=True)
class ProjectContext:
    project_id: uuid.UUID
    slug: str

async def get_project_context(project_id: uuid.UUID, session: SessionDep) -> ProjectContext:
    project = await projects.get(session, project_id)
    if project is None:
        raise DomainError("project.not_found", "Projeto não encontrado", 404)
    return ProjectContext(project.id, project.slug)
```
Todas as rotas futuras aninhadas em `/projects/{project_id}/…` dependem dele. Teste de isolamento (modelo para as próximas tarefas): rota de teste `GET /api/v1/projects/{project_id}/probe` que devolve só as linhas da tabela de teste do **seu** projeto; crie dois projetos com linhas diferentes e prove que o projeto A nunca vê as do B.
**Verifique:** testes de isolamento passam.

**Passo 6 — Exportação sem credenciais (arquivo: `api/projects/router.py`; ~30 min)**
`GET /api/v1/projects/{project_id}/export` → JSON `{"project": {…}, "settings": [], "exported_at": "…"}` com `Content-Disposition: attachment; filename="<slug>-export.json"`. A lista `settings` entra na F0-T12 (`# TODO(F0-T12): incluir settings do projeto`). **Nunca** inclua credenciais.
**Fechamento:** gate do backend · `# TODO(F0-T21)` no ponto de exclusão/criação para auditar · atualizar `docs/UI-UX.md` §6.1 só se algo divergiu · marcar `- [x] **F0-T10**` · commit: `feat(projects): CRUD, arquivar/restaurar, exclusão com confirmação e isolamento por projeto`.

---

### F0-T11 · Módulo `secrets` (AES-256-GCM em envelope)
**Branch:** `feat/f0-t11-secrets` · **Tempo:** ~5 h (6 passos) · **Depende de:** F0-T07
**Leia antes:** `docs/ARQUITETURA.md` §6 (Credenciais), `docs/MODELO-DADOS.md` (`credentials`), `.env.example` (`APP_MASTER_KEY`).
**Resultado observável:** uma credencial é gravada cifrada, a API devolve só `last4`, e nenhum teste encontra o segredo em respostas ou logs.

**Passo 1 — Dependência e cifra em envelope (arquivo: `secrets/crypto.py`; ~60 min)**
```bash
uv add cryptography
```
```python
from dataclasses import dataclass
from os import urandom
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

@dataclass(frozen=True)
class Envelope:
    encrypted_payload: bytes   # nonce(12) + ciphertext do segredo, cifrado com a DEK
    encrypted_dek: bytes       # nonce(12) + DEK cifrada com a KEK
    key_version: int

def encrypt(plaintext: bytes, kek: bytes, aad: bytes, key_version: int = 1) -> Envelope:
    dek = AESGCM.generate_key(bit_length=256)
    n1, n2 = urandom(12), urandom(12)
    payload = n1 + AESGCM(dek).encrypt(n1, plaintext, aad)
    wrapped = n2 + AESGCM(kek).encrypt(n2, dek, aad)
    return Envelope(payload, wrapped, key_version)

def decrypt(env: Envelope, kek: bytes, aad: bytes) -> bytes:
    try:
        dek = AESGCM(kek).decrypt(env.encrypted_dek[:12], env.encrypted_dek[12:], aad)
        return AESGCM(dek).decrypt(env.encrypted_payload[:12], env.encrypted_payload[12:], aad)
    except InvalidTag as exc:
        raise SecretsError("secrets.decrypt_failed") from exc
```
O `aad` (dados autenticados) liga o segredo ao contexto: `b"gemini:global:"` ou `b"youtube:project:<uuid>"`. `SecretsError` em `secrets/errors.py`.
Testes (`tests/unit/secrets/test_crypto.py`): ida e volta; KEK errada → `SecretsError`; `aad` diferente → `SecretsError`; 1 byte alterado no payload → `SecretsError`; duas cifragens do mesmo texto geram payloads diferentes.
**Verifique:** `uv run pytest tests/unit/secrets -q` → 5 passed.

**Passo 2 — Provedor da KEK (arquivo: `secrets/kek.py`; ~30 min)**
```python
class KekProvider(Protocol):
    def get(self, version: int) -> bytes: ...

class EnvKekProvider:
    def __init__(self, b64_key: str) -> None: ...   # exige 32 bytes após base64; senão SecretsError("secrets.invalid_master_key")
    def get(self, version: int) -> bytes: ...

class StaticKekProvider:  # só para testes
    ...
```
O desktop (F2-T05) entrega a KEK do `safeStorage` ao processo pela mesma variável `APP_MASTER_KEY`. Teste: chave de 16 bytes → erro; vazia → erro com mensagem que ensina a gerar (`python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"`).
**Verifique:** testes do `kek` passam.

**Passo 3 — Modelo `Credential` e migração (arquivos: `db/models/credential.py`, migração; ~50 min)**
Campos exatos de `docs/MODELO-DADOS.md` (`credentials`): `scope_type`, `scope_id` (nulo no global), `provider`, `kind`, `label`, `encrypted_payload` (`LargeBinary`), `encrypted_dek`, `key_version`, `last4`, `scopes` (`JSON` com lista, já que SQLite não tem array), `expires_at`, `last_validated_at`, `status` (`active|invalid|expired`). Índice em `(scope_type, scope_id, provider)`. Gere a migração com `/migration`.
**Verifique:** `uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head` → sem erro.

**Passo 4 — Serviço (arquivo: `secrets/service.py`; ~60 min)**
```python
def compute_last4(secret: str) -> str:
    return secret[-4:] if len(secret) >= 8 else "****"

class CredentialService:
    def __init__(self, session: AsyncSession, kek: KekProvider) -> None: ...
    async def store(self, scope: Scope, provider: str, kind: str, label: str, secret: str, scopes: list[str] | None = None) -> CredentialView: ...
    async def replace(self, credential_id: UUID, secret: str) -> CredentialView: ...
    async def reveal(self, credential_id: UUID) -> str: ...   # só uso interno (jobs); NUNCA exposto pela API
    async def delete(self, credential_id: UUID) -> None: ...
    async def list(self, scope: Scope) -> list[CredentialView]: ...
```
`CredentialView` (Pydantic): `id, provider, kind, label, last4, status, expires_at, scope_type`. Sem campo de payload. Exemplo: `store(..., secret="AIzaSy-test-key-0000")` → `last4 == "0000"`.
Testes: guarda e `reveal` devolve o mesmo texto; o banco **não** contém o texto (`SELECT encrypted_payload` não contém `b"test-key"`); `replace` troca o `last4`.
**Verifique:** `uv run pytest tests/integration/secrets -q` → verde.

**Passo 5 — API de credenciais (arquivos: `api/credentials/router.py`; ~60 min)**
Rotas: `GET/POST /api/v1/credentials` (globais), `PUT /api/v1/credentials/{id}` (substituir), `DELETE /api/v1/credentials/{id}`; as de projeto em `/api/v1/projects/{project_id}/credentials` (usam `get_project_context`). O corpo do `POST`: `{"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": "…"}` → resposta `CredentialView` (**sem** `secret`). O campo `secret` é `SecretStr` no esquema de entrada (não aparece em `repr`).
**Verifique:** teste de API: criar → 201 e o corpo da resposta não contém a string de teste.

**Passo 6 — Testes "canário" (arquivo: `tests/integration/secrets/test_no_leak.py`; ~40 min)**
Com o segredo `"SECRET-CANARY-123456"`: (a) nenhuma resposta (criar, listar, substituir, erro 422) contém o texto; (b) `caplog` e a saída capturada (`capsys`) não contêm o texto; (c) percorra `create_app().openapi()["components"]["schemas"]` e afirme que nenhum esquema **de saída** tem campos `secret`, `encrypted_payload`, `encrypted_dek`.
**Verifique:** os 3 testes passam.
**Fechamento:** gate do backend · `# TODO(F0-T21)` para auditar (metadados apenas) · marcar `- [x] **F0-T11**` · commit: `feat(secrets): credenciais cifradas em envelope AES-256-GCM e API sem vazamento`. Peça revisão ao agente `security-auditor`.

---

### F0-T12 · Settings em camadas
**Branch:** `feat/f0-t12-settings` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T10
**Leia antes:** `docs/MODELO-DADOS.md` (`settings`, com os escopos por namespace), `docs/ARQUITETURA.md` §3.3 item 4.
**Resultado observável:** `GET /api/v1/projects/{id}/settings/ai?resolved=true` devolve os valores finais e de que camada cada campo veio.

**Passo 1 — Modelo `Setting` e migração (arquivos: `db/models/setting.py`; ~40 min)**
Campos: `scope_type` (`global|project|production`), `scope_id` (`Uuid`, **nulo no global**), `namespace`, `value` (`JSON`), `version`, `updated_by`. Índice único `(scope_type, scope_id, namespace)` (em SQLite os `NULL` são distintos, então o escopo global é protegido no serviço, passo 4, não pelo índice). Sem FK em `scope_id` (a produção só existe na F1). Migração via `/migration`.
**Verifique:** `alembic upgrade head` e `downgrade -1` sem erro.

**Passo 2 — Registro de namespaces e escopos (arquivos: `settings/registry.py`, `settings/schemas.py`; ~60 min)**
```python
class Scope(StrEnum):
    GLOBAL = "global"
    PROJECT = "project"
    PRODUCTION = "production"

@dataclass(frozen=True)
class NamespaceSpec:
    name: str
    model: type[BaseModel]
    scopes: frozenset[Scope]

REGISTRY: dict[str, NamespaceSpec] = {}
def register(spec: NamespaceSpec) -> None: ...
```
Registre estes namespaces, com modelos Pydantic de valores **de exemplo** (campos adicionais chegam nas tarefas das fases seguintes):

| Namespace | Escopos aceitos | Campos iniciais (com padrão) |
|---|---|---|
| `ai` | global, projeto, produção | `provider: Literal["gemini","openai_compat"] = "gemini"`, `model: str = "gemini-flash-latest"` (confirme no Context7), `temperature: float = 0.7` |
| `voice` | global, projeto, produção | `provider: Literal["edge","piper"] = "edge"`, `voice: str = ""`, `speed: float = 1.0` |
| `video` | global, projeto, produção | `fps: int = 30`, `resolution: Literal["720p","1080p"] = "720p"` |
| `video_gen` | global, projeto | `enabled: bool = False` |
| `render` | global | `preset: str = "veryfast"`, `slots: int = 1` |
| `storage` | global | `quota_gb: int = 20` |
| `schedule` | global, projeto | `timezone: str = "America/Sao_Paulo"` |

Todos os modelos com `model_config = ConfigDict(extra="forbid")`.
Teste: `REGISTRY["video_gen"].scopes == {GLOBAL, PROJECT}`; `REGISTRY["render"].scopes == {GLOBAL}`.
**Verifique:** `uv run pytest tests/unit/settings -q` → verde.

**Passo 3 — Resolução em camadas, função pura (arquivo: `settings/resolver.py`; ~60 min)**
```python
def resolve(spec: NamespaceSpec, layers: dict[Scope, dict[str, Any]]) -> ResolvedSettings:
    """sistema (padrões do modelo) -> global -> projeto -> produção. Camadas posteriores vencem, campo a campo."""
```
`ResolvedSettings` = `{"values": {...}, "origins": {"temperature": "global", "model": "project", ...}}`.
Casos de teste concretos (`ai`):
- Sem camadas → `values == {"provider": "gemini", "model": "gemini-flash-latest", "temperature": 0.7}`, todas as origens `"system"`.
- Global `{"temperature": 0.5}` + projeto `{"model": "x"}` → `temperature=0.5` (origem `global`), `model="x"` (origem `project`), `provider` (origem `system`).
- Produção `{"temperature": 0.9}` sobre as anteriores → `temperature=0.9` (origem `production`).
- Camada com campo desconhecido → `DomainError("setting.unknown_field", …, 422)`.
**Verifique:** os 4 casos passam.

**Passo 4 — Serviço de persistência (arquivo: `settings/service.py`; ~60 min)**
`get_layer(scope, scope_id, namespace)`, `put_layer(...)` (substitui o dicionário inteiro da camada; valida com `spec.model`, campos parciais permitidos; escopo fora de `spec.scopes` → `DomainError("setting.scope_not_allowed", …, 422)`; incrementa `version`; **no global usa `scope_id IS NULL` na consulta** e faz *upsert* na mesma transação), `delete_layer(...)`, `resolve_for(project_id, production_id, namespace)`.
Teste de integração: `put` global duas vezes → continua **1** linha e `version == 2`; `put` de `video_gen` em produção → 422.
**Verifique:** `uv run pytest tests/integration/settings -q` → verde.

**Passo 5 — Rotas (arquivo: `api/settings/router.py`; ~50 min)**
`GET|PUT|DELETE /api/v1/settings/{namespace}` (global) e `/api/v1/projects/{project_id}/settings/{namespace}`; `GET` aceita `?resolved=true` (devolve `ResolvedSettings`). Namespace inexistente → 404 `setting.unknown_namespace`. Semântica do `PUT`: substitui **toda** a camada (para "restaurar herança" de um campo, o cliente reenvia o dicionário sem ele; a UI da F0-T18b faz isso).
Exemplo: `PUT /api/v1/projects/{id}/settings/ai` corpo `{"model": "x"}` → `200 {"namespace": "ai", "value": {"model": "x"}, "version": 1}`.
**Verifique:** testes de API: PUT global → GET resolvido do projeto reflete; `PUT` com campo inválido → 422 com `errors[]`.

**Passo 6 — Integrar ao export do projeto (arquivo: `api/projects/router.py`; ~20 min)**
Troque o `# TODO(F0-T12)` da T10: `settings` passa a listar as camadas `project` do projeto. Teste: exportar com 1 camada → aparece; nenhuma credencial no JSON.
**Fechamento:** gate do backend · atualizar `docs/MODELO-DADOS.md` (nota sobre o escopo global com `scope_id` nulo) · marcar `- [x] **F0-T12**` · commit: `feat(settings): configurações em camadas com escopos por namespace`.
