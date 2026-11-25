# Auto-Channel

Esteira automatizada para criar e gerenciar canais *faceless* no YouTube e em redes sociais, com IA (Google Gemini) e revisão humana. Vários canais isolados ("Projetos") com nicho, identidade, voz, prompts e credenciais próprios.

- Arquitetura: `docs/ARQUITETURA.md` · Telas: `docs/UI-UX.md` · Frontend (design e estrutura): `docs/FRONTEND.md` · Dados: `docs/MODELO-DADOS.md`
- Plano de desenvolvimento: docs/PLANO-DESENVOLVIMENTO.md · **fichas passo a passo** (execução por modelo pequeno, ex.: Haiku): `docs/plano/README.md`
- Specs de origem: `docs/referencia/`
- Licença Apache 2.0, autor jherodek (jmarcuss@gmail.com). Novos arquivos-fonte não precisam de cabeçalho de licença.

## Estado atual

Fase de arquitetura concluída. F0 concluída no código (T01 a T21 e T25 a T27). As tarefas que dependem de contas externas (F0-T22 a F0-T24, F1-T30, F2-T16, F4-T09, F5-T03, F5-T08, F5-T23 e F5-T26) ficam na **Etapa final** do plano; o primeiro uso é local, com fakes. Siga o plano tarefa a tarefa, na ordem de dependências, **pela ficha da tarefa** em `docs/plano/` (`/next-task`). As fichas da F0 existem; as das fases seguintes são escritas com `/detail-phase <fase>` quando a anterior fecha.

## Stack

- **Backend** (`backend/`): Python 3.12, FastAPI, SQLAlchemy 2 (async) + Alembic, Pydantic v2, APScheduler. Pacote `autochannel` em `backend/src/autochannel/`.
- **Mídia:** FFmpeg **com versão fixada em `ffmpeg.lock`** (o mesmo em dev, CI e app; ADR-015), Pillow, faster-whisper (alinhamento; ADR-016). Render conforme ADR-004: áudio mestre primeiro, segmentos só de vídeo com quadros exatos e normalização rígida. Sem MoviePy.
- **Banco:** SQLite em modo WAL (ADR-002), SQL portável (ARQUITETURA §1.3). Fila de jobs própria com reserva atômica e **rate limiting por token bucket** (ADR-003). Sem Redis, Celery ou PostgreSQL.
- **Processo único** por instalação: API + worker + agendador + render inline; trabalho pesado em subprocess.
- **Frontend** (`frontend/`): React 18, Vite, TypeScript strict, Tailwind, shadcn/ui, TanStack Query, React Router, dnd-kit. Modo claro/escuro por tokens CSS.
- **Desktop** (`desktop/`): Electron, que sobe o backend empacotado (com SQLite) e o FFmpeg. É a instalação principal, por usuário do Windows (ADR-011). Usuário local único, sem papéis; **login opcional, desligado por padrão** (ADR-012).
- **Manual do usuário** (`docs/manual/`, ADR-018): exibido dentro do app em `/help` e na ajuda contextual `?`/`F1`. Mudou algo visível? Atualize o capítulo.
- **Dev:** Docker Compose. A nuvem (AWS Lambda/EC2) é fase opcional F6.

## Comandos

```bash
# Ambiente completo de desenvolvimento
docker compose --profile local up -d

# Backend (em backend/)
uv sync
uv run autochannel serve --reload   # 127.0.0.1; com DEPLOY_PROFILE=dev no .env, o token aparece no log
uv run pytest --cov=autochannel --cov-fail-under=80
uv run ruff check . && uv run ruff format --check . && uv run mypy   # sem caminho: o CI checa src e tests (pyproject: files)
uv run alembic upgrade head

# Frontend (em frontend/)
pnpm install
pnpm dev
pnpm test            # Vitest
pnpm lint            # ESLint + Prettier --check
pnpm typecheck
pnpm e2e             # Playwright

# Desktop (em desktop/)
pnpm install
pnpm dev
pnpm test            # Vitest (main process)
pnpm lint            # ESLint + Prettier --check
pnpm typecheck
pnpm dist            # instalador (electron-builder)

# Consistência da documentação (tabelas, ADRs, tarefas, links)
python scripts/check_docs.py

# CI: .github/workflows/ci.yml (jobs docs, backend, frontend) roda em PR e em push na main

# FFmpeg fixado (dev local, fora do Docker)
./scripts/fetch-ffmpeg
```

Os comandos acima são o alvo. Ao criar cada parte do projeto, configure-os exatamente assim e corrija este arquivo se algo mudar.

## Arquitetura essencial

- Hexagonal. `domain/` (regras e máquina de estados, sem I/O), `pipeline/` (passos), `jobs/` (fila), `providers/` e `publishers/` (adaptadores atrás de portas), `render/` (Timeline → FFmpeg), `storage/`, `secrets/`, `api/`, `agent/`.
- **Todo provedor externo** (LLM, TTS, mídia, rede social, storage) implementa uma porta. A escolha vem das Configurações, nunca de `if provider == …` espalhado pelo código.
- **Configuração em camadas:** sistema → global → projeto → produção (tabela `settings`, schema Pydantic por namespace).
- **Toda tabela de domínio tem `project_id`.** Toda consulta da API é filtrada por projeto.
- **Estados da Produção** só mudam via `ProductionStateMachine`, que enfileira os próximos jobs na mesma transação.
- **Jobs idempotentes** (`idempotency_key` = hash dos insumos). Artefatos imutáveis e versionados; render com cache por hash de segmento.
- **Credenciais** criptografadas (AES-256-GCM, envelope). A UI e a API nunca devolvem segredos, só `last4`.
- **API local protegida** (ADR-012): bind em `127.0.0.1`, token por instância, allowlist de Host e validação de Origin. Nunca afrouxe isso (nada de CORS `*` ou bind em `0.0.0.0` fora do container de dev).
- **Chamadas a APIs externas sempre via rate limiter** (`rate_key`); nunca chame um provedor fora de um job.

## Convenções

- Código, identificadores, arquivos, tabelas e enums em **inglês**. Documentação, textos de UI e mensagens ao usuário em **português do Brasil**.
- Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`), com escopo opcional (`feat(render): …`).
- Trunk-based: branches curtas `feat/…` e `fix/…` a partir da `main`, um PR pequeno por tarefa do plano.
- Detalhes em `.claude/rules/`: `code-style.md`, `testing.md`, `api-conventions.md`.

## Sempre

- Rodar **lint + typecheck + testes** da parte alterada antes de dar uma tarefa por concluída, e informar o resultado real (comandos em `docs/plano/README.md` §3).
- Seguir a **ficha** da tarefa passo a passo: um passo por vez, rodando o `Verifique:` de cada um. Na dúvida ou na 2ª falha, parar e perguntar (`docs/plano/README.md` §5).
- Ao concluir uma tarefa do plano, **marcar `- [x]`** em `docs/PLANO-DESENVOLVIMENTO.md`.
- Ao mudar arquitetura, modelo de dados ou fluxo de telas, **atualizar** o doc correspondente em `docs/` (e o ADR, se for decisão) e rodar `python scripts/check_docs.py`.
- Usar o Context7 para consultar a documentação atual de bibliotecas e APIs (FastAPI, SQLAlchemy, YouTube Data API, Electron…).

## Nunca

- **Chamar APIs reais ou pagas em testes** (Gemini, YouTube, TikTok, Meta, X, ElevenLabs, Pexels). Use fakes dos adaptadores ou cassetes gravados (sem segredos).
- **Publicar de verdade** em qualquer rede social durante o desenvolvimento sem pedido explícito no chat.
- Colocar segredos, tokens ou chaves em código, docs, testes ou commits. Use variáveis de ambiente e `.env` (fora do git).
- Renderizar vídeo pesado em processo da API. Render sempre via job.
- Criar recursos para inflar métricas ou simular engajamento.
