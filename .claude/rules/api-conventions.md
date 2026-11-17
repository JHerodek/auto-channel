---
paths:
  - "backend/src/autochannel/api/**"
  - "frontend/src/api/**"
---

# Convenções da API

- **REST** com prefixo versionado **`/api/v1`**. Recursos no plural e em inglês: `/api/v1/projects/{project_id}/productions/{id}`.
- Recursos de projeto ficam **aninhados em `/projects/{project_id}/…`**. A dependência `get_project_context` valida o acesso. Nunca aceite `project_id` só no corpo.
- Métodos: `GET` lê, `POST` cria ou executa ações (`POST …/productions/{id}/actions/approve`), `PATCH` faz atualização parcial, `DELETE` faz **exclusão física** (não há estado `DELETED`). Arquivar é ação (`POST …/actions/archive` e `…/actions/restore`). Regras: `DELETE /productions/{id}` só para produção `ARCHIVED` (senão 409); `DELETE /projects/{id}` exige `?confirm=<slug>`. Toda exclusão grava `audit_logs` (UI-UX §6.1). Ações que mudam estado usam o endpoint de ação e passam pela máquina de estados.
- **Erros: RFC 9457 Problem Details** (`application/problem+json`) com `type`, `title`, `status`, `detail`, `instance` e extensões `code` (ex.: `production.invalid_transition`) e `errors[]` para validação.
- **Paginação por cursor:** `?limit=50&cursor=…` → `{ "items": [...], "next_cursor": "…" | null }`. Limite máximo de 200.
- Filtros por query string (`?status=REVIEW&series_id=…`); ordenação com `?sort=-updated_at`.
- JSON em `snake_case`, datas ISO 8601 em UTC (`Z`), IDs UUID em string.
- **Idempotência:** `POST` que dispara trabalho aceita o header `Idempotency-Key`.
- Trabalho longo responde **202** com `{ "job_id": … }`. O progresso chega via **SSE** em `GET /api/v1/events?project_id=…`.
- **Segredos nunca saem da API.** Credenciais retornam só `last4`, `status` e `expires_at`.
- **OpenAPI** é a fonte do contrato. O cliente TS do frontend é gerado a partir dele (`pnpm gen:api`). Não edite o código gerado.
- Endpoints de agentes (`/api/v1/agents/*`) usam token de agente e não aceitam sessão de usuário.
