---
paths:
  - "backend/**/*.py"
  - "frontend/**/*.{ts,tsx}"
  - "desktop/**/*.ts"
---

# Estilo de código

## Geral
- Identificadores, arquivos e comentários de código em **inglês**. Textos de UI em **pt-BR**, centralizados em `frontend/src/locales/pt-BR.json` (ver `docs/FRONTEND.md` §11).
- Funções pequenas e nomes descritivos. Sem abreviações obscuras.
- Sem código morto, `print`/`console.log` de debug ou TODO sem tarefa do plano associada (`# TODO(F1-T13): …`).

## Python (backend)
- Ruff para lint e format (linha de 100), regras `E,W,F,I,B,UP,SIM,RUF,N,ASYNC,S,PT` (as mesmas do `pyproject.toml`). mypy `strict = true`.
- Type hints em tudo. Pydantic v2 para I/O e SQLAlchemy 2 com `Mapped[...]`.
- `async` de ponta a ponta na API e nos workers. I/O bloqueante (FFmpeg, Pillow) roda em subprocess ou `asyncio.to_thread`.
- Arquivos `snake_case.py`, classes `PascalCase`, constantes `UPPER_SNAKE`.
- `domain/` não importa de `api/`, `providers/`, `publishers/` nem `db/`. As dependências apontam para dentro.
- Adaptadores implementam `Protocol`s definidos em `providers/<tipo>/port.py`. Todo adaptador tem um `Fake…` para testes.
- Erros de domínio são exceções próprias (`DomainError` e subclasses), mapeadas para RFC 9457 na camada `api/`.
- Logs com `structlog` e contexto (`project_id`, `production_id`, `job_id`). Nunca logar segredos ou payloads de credenciais.

## TypeScript (frontend e desktop)
- `strict: true`, sem `any` (use `unknown` + narrowing). ESLint (typescript-eslint, react-hooks, jsx-a11y) + Prettier.
- Componentes funcionais `PascalCase.tsx`; hooks `useXxx.ts`; organização por feature em `src/features/<feature>/`.
- Dados do servidor só via TanStack Query (cliente gerado do OpenAPI). Sem `fetch` solto em componentes.
- Estilos com Tailwind e tokens CSS (`--bg`, `--surface`, `--text`, `--accent`…). **Proibido** usar cores hardcoded que quebrem o modo escuro.
- Acessibilidade: elementos interativos nativos, `aria-*` quando necessário, foco visível.
- Electron: `contextIsolation: true`, `nodeIntegration: false` e IPC só por `preload` com API mínima tipada.
