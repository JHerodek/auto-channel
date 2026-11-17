---
description: Cria e valida uma migração Alembic a partir das mudanças nos modelos
argument-hint: "<descrição curta da mudança>"
---

Migração: $ARGUMENTS

1. Confira se os modelos SQLAlchemy em `backend/src/autochannel/db/models/` já refletem a mudança e se ela bate com `docs/MODELO-DADOS.md`. Se não bater, ajuste o doc ou pergunte.
2. Rode (o banco de dev é SQLite em `./data/autochannel.db`):
   `uv run alembic revision --autogenerate -m "<descrição em snake_case>"`
3. **Revise o arquivo gerado à mão:**
   - o Alembic precisa estar em **modo batch** (`render_as_batch=True`), porque o SQLite não altera colunas in-place;
   - autogenerate não detecta tudo (renomeações, índices parciais, `server_default`): corrija;
   - só tipos portáveis (ARQUITETURA §1.3), sem SQL específico de um banco;
   - toda tabela de domínio tem `project_id` indexado e FK;
   - colunas novas `NOT NULL` em tabela com dados precisam de default ou backfill em etapas;
   - `downgrade()` precisa estar implementado e correto.
4. Valide: `uv run alembic upgrade head`, `uv run alembic downgrade -1` e `uv run alembic upgrade head` de novo.
5. Rode os testes de integração do banco.
6. Atualize `docs/MODELO-DADOS.md` se o modelo mudou.
7. Mostre o resumo da migração e o resultado dos comandos. Nunca rode `DROP` ou `TRUNCATE` manual fora da migração.
