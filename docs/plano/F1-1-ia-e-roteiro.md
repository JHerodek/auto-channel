# F1, MVP YouTube (parte 1): provedor de IA, prompts, domínio da produção, ideias, roteiro e guardrails

> Leia primeiro [README.md](README.md). Tarefas: F1-T01 a F1-T07. Pressupõe a **F0 concluída** ([F0-1](F0-1-base.md), [F0-2](F0-2-fila-e-ui.md)).
>
> **Aviso de nomes.** Estas fichas foram escritas antes do código da F0 existir. Os nomes abaixo vêm das fichas da F0 e **devem ser conferidos com `grep` antes do primeiro passo**: `DomainError`, `PermanentError`/`RetryableError`, `enqueue`, `JobContext`, `job_handler`, `session_factory`, `ProjectScopedMixin`, `CredentialService`, `settings.service.resolve_for`, `Page`/`PageParams`, `get_project_context`, `record_usage`, `EventBus`. Se o código real diverge, **use o código real** e anote em "Divergências" no relatório (ou pare e pergunte se a diferença for de comportamento, não de nome).
>
> **Padrão de provedores (CLAUDE.md):** todo provedor implementa uma porta (`Protocol`) em `providers/<tipo>/port.py`, tem um `Fake…` e é escolhido por `ProviderRegistry` a partir das Configurações. Nunca `if provider == "x"` espalhado. Chamadas externas só dentro de jobs.

---

### F1-T01 · Porta `LLMProvider` + adaptador Gemini + `FakeLLMProvider`
**Branch:** `feat/f1-t01-llm-gemini` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T12, F0-T14
> **Pré-requisito herdado da F0:** o limitador de taxa existe, mas `LIMITS` (em `jobs/ratelimit.py`) só é preenchido pela rota de demonstração do perfil dev. Fora dele, nenhum `rate_key` tem rpm, rpd nem concorrência. **Antes de qualquer chamada real ao Gemini**, popule `LIMITS` a partir das Configurações (por provedor, prefixo antes de `:`; o bucket é por chave completa, então `gemini:flash` e `gemini:pro` têm contadores separados com os mesmos limites) e teste que o RPD bloqueia. Não invente números: use os da documentação atual do provedor.

**Leia antes:** `docs/ARQUITETURA.md` §5.1, `.claude/rules/code-style.md` (adaptadores). Context7: SDK `google-genai` (saída estruturada, `response_schema`, tratamento de erros).
**Resultado observável:** `FakeLLMProvider` e o adaptador Gemini (com SDK simulado) devolvem um objeto Pydantic validado; um 429 vira `RateLimited`.

**Passo 1 — Porta e tipos (arquivos: `providers/llm/port.py`, `providers/llm/errors.py`; ~40 min)**
```python
T = TypeVar("T", bound=BaseModel)

@dataclass(frozen=True)
class LLMResult(Generic[T]):
    parsed: T
    model: str
    tokens_in: int
    tokens_out: int

class LLMProvider(Protocol):
    name: str
    async def generate_structured(
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]: ...
```
Erros (em `errors.py`): `RateLimited(retry_after_s: float | None)`, `ProviderUnavailable` (5xx, timeout), `ProviderAuthError` (401/403, **permanente**), `InvalidModelOutput` (JSON inválido após a nova tentativa). Mapeie-os para o worker: `RateLimited` → chama `on_rate_limited` (F0-T14) e levanta `RetryableError`; `ProviderAuthError` → `PermanentError`.
**Verifique:** `uv run mypy` → sem erros.

**Passo 2 — `FakeLLMProvider` (arquivo: `providers/llm/fake.py`; ~30 min)**
Recebe uma fila de respostas (`dict` ou exceção) e devolve a próxima; registra as chamadas (`self.calls`). Se a fila acabar, levanta `AssertionError("FakeLLMProvider sem resposta")` (falha visível no teste).
```python
fake = FakeLLMProvider([{"ideas": [{"title": "5 hábitos", "angle": "...", "rationale": "...", "keywords": ["sono"], "score": 0.8}]}])
```
Teste: duas chamadas consomem duas respostas; exceção enfileirada é levantada.
**Verifique:** `uv run pytest tests/unit/providers/llm -q` → verde.

**Passo 3 — Adaptador Gemini (arquivo: `providers/llm/gemini.py`; ~120 min)**
```bash
cd backend && uv add google-genai
```
`GeminiProvider(api_key: str, model: str, client_factory=None)`. O `client_factory` (injetável) permite testar sem rede. Fluxo de `generate_structured`: chama o SDK com `system_instruction`, `response_mime_type="application/json"` e `response_schema=schema`; valida com `schema.model_validate_json(...)`; **se falhar, 1 nova tentativa** com o erro de validação anexado ao `user` ("Sua resposta anterior era inválida: <erro>. Responda só o JSON válido"); se falhar de novo → `InvalidModelOutput`. Tokens vêm de `usage_metadata`. Mapeie exceções do SDK: 429 → `RateLimited` (leia `retryDelay` se existir), 5xx/timeout → `ProviderUnavailable`, 401/403 → `ProviderAuthError`.
Teste com `client_factory` falso (classe que devolve respostas fixas): (a) JSON válido → `parsed` ok; (b) 1º inválido, 2º válido → sucesso e **2 chamadas**; (c) 2 inválidos → `InvalidModelOutput`; (d) erro 429 simulado → `RateLimited(retry_after_s=12)`.
**Verifique:** `uv run pytest tests/unit/providers/llm/test_gemini.py -q` → 4 passed. Nenhum teste toca a rede (`grep -rn "generativelanguage" tests` → nada).

**Passo 4 — Registro de provedores (arquivos: `providers/registry.py`, `providers/llm/__init__.py`; ~60 min)**
```python
class ProviderRegistry:
    def __init__(self, credentials: CredentialService, settings: SettingsService) -> None: ...
    async def llm(self, project_id: UUID) -> LLMProvider: ...
```
Resolve o namespace `ai` do projeto (F0-T12) e usa um mapa `LLM_FACTORIES = {"gemini": make_gemini, "openai_compat": make_openai_compat, "fake": make_fake}`; a chave de API vem do `CredentialService.reveal` (nunca logue). Provedor `fake` só é aceito quando `deploy_profile == "dev"` ou nos testes (usado no E2E, F1-T29). Adicione `"fake"` ao `Literal` do campo `provider` do `AiSettings`.
Teste: com `ai.provider="fake"` devolve `FakeLLMProvider`; com `gemini` sem credencial → `DomainError("provider.not_configured", …, 409)`.
**Verifique:** teste de integração passa.

**Passo 5 — Uso e custo (arquivo: `providers/llm/usage.py`; ~40 min)**
Função `record_llm_usage(session, project_id, provider, result, job_id, today)` grava dois `record_usage` (métricas `tokens_in` e `tokens_out`, `cost_usd=0` no free tier). Será chamada pelos handlers (T05, T06).
**Verifique:** teste: 1 chamada → 2 linhas de uso.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · `# TODO(F1-T02)` no registro para o fallback · marcar `- [x] **F1-T01**` · commit: `feat(llm): porta LLMProvider, adaptador Gemini, fake e registro de provedores`.

---

### F1-T02 · Fallback compatível com OpenAI com troca automática
**Branch:** `feat/f1-t02-llm-fallback` · **Tempo:** ~4 h (4 passos) · **Depende de:** F1-T01
**Leia antes:** `docs/ARQUITETURA.md` §5.1.

**Passo 1 — Adaptador `/chat/completions` (arquivo: `providers/llm/openai_compat.py`; ~90 min)**
Usa `httpx.AsyncClient` (injetável, para `httpx.MockTransport` nos testes). `POST {base_url}/chat/completions` com `Authorization: Bearer <chave>` e corpo:
```json
{"model": "modelo-x", "messages": [{"role": "system", "content": "…"}, {"role": "user", "content": "…"}],
 "response_format": {"type": "json_schema", "json_schema": {"name": "out", "schema": {…}, "strict": true}}}
```
Mesma regra de validação com 1 nova tentativa e mesmo mapa de erros do T01. `base_url` e `model` vêm do namespace `ai` (acrescente os campos `fallback_base_url: str = ""` e `fallback_model: str = ""`).
Testes com `MockTransport`: sucesso; 429 com `Retry-After: 7` → `RateLimited(7)`; 401 → `ProviderAuthError`.
**Verifique:** `uv run pytest tests/unit/providers/llm/test_openai_compat.py -q` → verde.

**Passo 2 — `FallbackLLMProvider` (arquivo: `providers/llm/fallback.py`; ~60 min)**
Envolve `primary` e `secondary`. Troca para o secundário quando o primário levanta `ProviderUnavailable` **ou** `RateLimited` com `retry_after_s` maior que 60 (ou desconhecido e RPD esgotado). `ProviderAuthError` e `InvalidModelOutput` **não** trocam (o problema é do pedido/chave). Guarda qual foi usado em `result.model` e em `self.last_used`.
Tabela de testes: (primário ok) → primário; (Unavailable) → secundário; (RateLimited 5 s) → propaga (o worker espera); (RateLimited 300 s) → secundário; (AuthError) → propaga.
**Verifique:** 5 casos passam.

**Passo 3 — Ligar no registro (arquivo: `providers/registry.py`; ~40 min)**
Se o projeto tem credencial `openai_compat` **e** `fallback_base_url` preenchido, `llm()` devolve `FallbackLLMProvider(primary, secondary)`; senão, o primário. Teste dos dois caminhos.
**Verifique:** teste passa.

**Passo 4 — Fechamento (~15 min)**
Gate do backend · remover o `# TODO(F1-T02)` · marcar `- [x] **F1-T02**` · commit: `feat(llm): fallback compatível com OpenAI com troca automática`.

---

### F1-T03 · `prompt_templates` versionados + seeds
**Branch:** `feat/f1-t03-prompt-templates` · **Tempo:** ~5 h (5 passos) · **Depende de:** F1-T01
**Leia antes:** `docs/MODELO-DADOS.md` (`prompt_templates`), skill `prompt-engineering`, `docs/referencia/plano-youtube-saude-mental.md` (tom do canal exemplo).

**Passo 1 — Modelo e migração (arquivo: `db/models/prompt_template.py`; ~40 min)**
Campos de `docs/MODELO-DADOS.md`; `UNIQUE(scope_type, scope_id, kind, name, version)`; `output_schema` e `variables` em `JSON`. Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Renderização de templates (arquivo: `providers/llm/prompts/render.py`; ~45 min)**
```bash
uv add jinja2
```
`render(template: str, variables: dict) -> str` com `jinja2.Environment(undefined=StrictUndefined, autoescape=False)`: variável faltando → `DomainError("prompt.missing_variable", …, 422)` (nunca renderiza em silêncio). Teste: `render("Nicho: {{ niche }}", {"niche": "saúde"}) == "Nicho: saúde"`; sem `niche` → erro.
**Verifique:** testes passam.

**Passo 3 — Seeds (arquivos: `providers/llm/prompts/seeds/*.json`; ~100 min)**
Um arquivo por `kind`: `ideation`, `script_long`, `seo_youtube`, `thumbnail_text`. Formato:
```json
{
  "kind": "ideation", "name": "default", "version": 1,
  "system_prompt": "Você é estrategista de conteúdo para canais faceless em {{ language }}. Responda apenas JSON.",
  "user_template": "Canal: {{ project_name }}\nNicho: {{ niche }}\nPúblico: {{ audience }}\nTom: {{ tone_of_voice }}\nIdeias já usadas (não repetir):\n{% for t in existing_titles %}- {{ t }}\n{% endfor %}\nGere {{ count }} ideias de vídeo.",
  "variables": ["language", "project_name", "niche", "audience", "tone_of_voice", "existing_titles", "count"],
  "output_schema": {"title": "IdeaBatch"}
}
```
O `output_schema` aponta para a classe Pydantic de saída (registrada em `providers/llm/prompts/schemas.py`: `IdeaBatch`, `ScriptOut`, `SeoOut`, `ThumbnailTextOut`), e o JSON Schema gerado é gravado no banco. Use a skill `prompt-engineering` para redigir os textos (pt-BR, regras de saída, exemplos curtos). `script_long` exige: gancho nos primeiros 15 s, cenas com `narration_text` e `visual_query_en` (busca em **inglês**), CTA final, sem alegações de cura.
**Verifique:** cada seed valida contra o schema de variáveis (teste que renderiza todas com valores de exemplo).

**Passo 4 — Carregar seeds e resolver (arquivos: `providers/llm/prompts/loader.py`, `resolver.py`; ~60 min)**
`seed_prompts(session)`: *upsert* idempotente das seeds globais (rodar duas vezes não duplica; só insere versões novas), chamado no *startup* da API. `get_active_template(session, kind, project_id)`: o override do projeto (`is_active`, maior versão) vence o global.
Teste: seed duas vezes → mesmas linhas; override do projeto vence.
**Verifique:** `uv run pytest tests/integration/providers -q -k prompt` → verde.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T03**` · commit: `feat(prompts): prompt_templates versionados com seeds e resolução por projeto`.

---

### F1-T04 · `series`, `ideas`, `productions` + máquina de estados
**Branch:** `feat/f1-t04-production-domain` · **Tempo:** ~7 h (6 passos) · **Depende de:** F0-T13b
**Leia antes:** `docs/ARQUITETURA.md` §4.2, `docs/MODELO-DADOS.md` (`series`, `ideas`, `productions`), `docs/UI-UX.md` §6.1.

**Passo 1 — Modelos e migração (arquivos: `db/models/series.py`, `idea.py`, `production.py`; ~70 min)**
Campos de `docs/MODELO-DADOS.md`; todos herdam `ProjectScopedMixin`. Em `productions`, acrescente `status_before_archive` (texto, nulo) para o *restore* e **documente** isso em `MODELO-DADOS.md`. Índices `(project_id, status)` e `(project_id, updated_at DESC)`. Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Tabela de transições, função pura (arquivo: `domain/production.py`; ~90 min)**
```python
class ProductionStatus(StrEnum):
    IDEA = "IDEA"; IDEA_APPROVED = "IDEA_APPROVED"; SCRIPTING = "SCRIPTING"
    SCRIPT_REVIEW = "SCRIPT_REVIEW"; PRODUCING = "PRODUCING"
    STORYBOARD_REVIEW = "STORYBOARD_REVIEW"; REVIEW = "REVIEW"
    SCHEDULED = "SCHEDULED"; PUBLISHING = "PUBLISHING"; PUBLISHED = "PUBLISHED"
    EXPORTED = "EXPORTED"; FAILED = "FAILED"; ARCHIVED = "ARCHIVED"

@dataclass(frozen=True)
class JobSpec:
    type: str
    payload: dict
    rate_key: str | None = None
    capability: str = "io"
```
Eventos e transições (origem → destino, jobs a enfileirar):

| Evento | De | Para | Jobs enfileirados |
|---|---|---|---|
| `approve_idea` | IDEA | IDEA_APPROVED | `script.generate` |
| `start_script` | IDEA_APPROVED | SCRIPTING | (o job já foi enfileirado) |
| `script_ready` | SCRIPTING | SCRIPT_REVIEW | — |
| `regenerate_script` | SCRIPT_REVIEW | SCRIPTING | `script.generate` |
| `approve_script` | SCRIPT_REVIEW | PRODUCING | `voice.synthesize`, `assets.resolve` |
| `storyboard_ready` | PRODUCING | STORYBOARD_REVIEW | — |
| `approve_storyboard` | STORYBOARD_REVIEW | PRODUCING | `audio.master` |
| `render_ready` | PRODUCING | REVIEW | `seo.generate`, `thumbnail.generate` (se ainda não existem) |
| `schedule` | REVIEW | SCHEDULED | `publish.schedule` |
| `start_publish` | SCHEDULED | PUBLISHING | `publish.upload` |
| `published` | PUBLISHING | PUBLISHED | — |
| `export` | REVIEW | EXPORTED | `export.package` |
| `fail(step)` | SCRIPTING, PRODUCING, PUBLISHING | FAILED | — (grava `failed_step`) |
| `retry` | FAILED | origem do passo (`script.*` → SCRIPTING; `voice.*`, `assets.*`, `audio.*`, `timeline.*`, `render.*` → PRODUCING; `publish.*` → PUBLISHING) | o job do `failed_step` |
| `archive` | IDEA, IDEA_APPROVED, SCRIPT_REVIEW, REVIEW, FAILED, EXPORTED, PUBLISHED | ARCHIVED | — (guarda `status_before_archive`) |
| `restore` | ARCHIVED | `status_before_archive` | — |

```python
def transition(production: Production, event: str, *, now: datetime, **ctx) -> TransitionResult: ...
# TransitionResult(new_status, jobs: list[JobSpec], failed_step: str | None, audit_action: str)
```
Transição inválida → `DomainError("production.invalid_transition", …, 409)` com `detail` "de X para Y não permitido". `approve_storyboard` só existe se o projeto exigir o portão; sem portão, `storyboard_ready` já enfileira `audio.master` (parâmetro `ctx["storyboard_gate"]`).
**Verifique:** `uv run pytest tests/unit/domain -q -k production` → ver passo 3.

**Passo 3 — Testes de transição (arquivo: `tests/unit/domain/test_production_machine.py`; ~60 min)**
`@pytest.mark.parametrize` com **todas** as linhas da tabela acima (válidas: confere `new_status` e os tipos de job) e as inválidas principais: `approve_idea` em SCRIPTING; `approve_script` em IDEA; `export` em PRODUCING; `restore` fora de ARCHIVED; `archive` em PRODUCING (**proibido**: render em andamento).
**Verifique:** todos passam; conte: pelo menos 16 válidas + 5 inválidas.

**Passo 4 — Serviço transacional (arquivo: `domain/production_service.py` ou `db/repositories/productions.py`; ~80 min)**
`apply_event(session, production_id, event, *, now, **ctx)`: carrega com bloqueio otimista (compare `updated_at`), chama `transition`, atualiza o status e **enfileira os `JobSpec` na mesma transação** (`enqueue` da F0-T13a, com `idempotency_key = sha256(f"{production_id}:{job_type}:{input_hash}")`), grava `audit_logs` (F0-T21) e publica `production.updated` no `EventBus` **depois do commit**.
Teste de integração: `approve_idea` cria exatamente 1 job `script.generate`; se a transação falhar no meio (simule uma exceção depois do `enqueue`), **não** sobra job nem mudança de status; chamar `approve_idea` duas vezes → a 2ª dá 409 e não cria 2º job.
**Verifique:** `uv run pytest tests/integration/domain -q` → verde.

**Passo 5 — API de produções e séries (arquivo: `api/productions/router.py`; ~70 min)**
Aninhado em `/api/v1/projects/{project_id}/`: `GET productions` (cursor, filtros `?status=`), `GET productions/{id}`, `POST productions/{id}/actions/{event}` (um endpoint por evento permitido pela API: `approve-idea`, `approve-script`, `regenerate-script`, `approve-storyboard`, `schedule`, `export`, `retry`, `archive`, `restore`), `DELETE productions/{id}` (**só ARCHIVED**, senão 409; grava auditoria), CRUD simples de `series`. Eventos internos (`script_ready`, `render_ready`, `fail`…) **não** são expostos.
**Verifique:** testes de API: `DELETE` de produção ativa → 409; de arquivada → 204 e cascata (cenas/roteiros somem quando existirem).

**Passo 6 — Fechamento (~20 min)**
Gate do backend · atualizar `docs/MODELO-DADOS.md` (`status_before_archive`) e `docs/ARQUITETURA.md` §4.2 se a tabela divergir · `python scripts/check_docs.py` · marcar `- [x] **F1-T04**` · commit: `feat(domain): produções, ideias, séries e máquina de estados transacional`.

---

### F1-T05 · Job `ideation.generate` + tela Ideias
**Branch:** `feat/f1-t05-ideation` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T03, F1-T04, F0-T16, F0-T17a
**Leia antes:** `docs/UI-UX.md` (tela Ideias), `docs/ARQUITETURA.md` §4.1.

**Passo 1 — Esquema de saída (arquivo: `providers/llm/prompts/schemas.py`; ~20 min)**
```python
class IdeaOut(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    angle: str
    rationale: str
    keywords: list[str] = Field(min_length=1, max_length=8)
    score: float = Field(ge=0, le=1)

class IdeaBatch(BaseModel):
    ideas: list[IdeaOut] = Field(min_length=1, max_length=20)
```
**Verifique:** teste unitário valida um exemplo e rejeita `score=1.5`.

**Passo 2 — Handler (arquivo: `pipeline/ideation.py`; ~100 min)**
`@job_handler("ideation.generate")`: payload `{"project_id", "count": 5, "series_id": null}`. Passos: (1) carrega o projeto e os títulos já existentes (ideias e produções) para `existing_titles`; (2) `ctx.services.providers.llm(project_id)`; (3) renderiza o template `ideation`; (4) `generate_structured(..., schema=IdeaBatch)`; (5) descarta ideias com título quase igual a um existente (normalize: minúsculas, sem acento/pontuação; igualdade ou `SequenceMatcher.ratio() > 0.85`); (6) insere `ideas` (`source="ai"`, `status="new"`, `created_by_job_id`); (7) `record_llm_usage`; (8) publica `idea.updated`.
Teste com `FakeLLMProvider`: resposta com 3 ideias, uma repetida → 2 inseridas; uso registrado; nenhuma chamada de rede.
**Verifique:** `uv run pytest tests/integration/pipeline/test_ideation.py -q` → verde.

**Passo 3 — API (arquivo: `api/ideas/router.py`; ~60 min)**
`POST /projects/{project_id}/ideas/actions/generate` (`{"count": 5}`) → **202** `{"job_id"}`; `rate_key = f"gemini:{credential_id}"`; `idempotency_key` = hash(projeto, contagem, minuto atual) para evitar duplo clique. `GET /ideas` (cursor, `?status=`), `POST /ideas/{id}/actions/approve` (cria a `production` em IDEA e aplica `approve_idea`, que enfileira `script.generate`), `POST /ideas/{id}/actions/reject`, `POST /ideas` (manual).
**Verifique:** teste de API: aprovar uma ideia → existe 1 produção `IDEA_APPROVED` e 1 job `script.generate` na fila; a ideia vira `approved`.

**Passo 4 — Tela Ideias (arquivos: `frontend/src/features/ideas/*`; ~120 min)**
Rota `/p/:slug/ideas`. Botão **Gerar ideias** (mostra `JobProgress` via SSE), tabela com título, ângulo, palavras-chave, pontuação, ações **Aprovar** (atalho `A` na linha em foco) e **Rejeitar**; formulário de ideia manual; `EmptyState` com uma ação ("Gerar ideias"). Atualiza por SSE (`idea.updated`), sem polling. Textos em `pt-BR.json`.
**Verifique:** testes de componente (aprovar chama o endpoint; estado vazio) + `pnpm lint && pnpm typecheck && pnpm test`.

**Passo 5 — Fechamento (~15 min)**
Gates do backend e do frontend · `# TODO(F1-T31)` manual (Produção) · marcar `- [x] **F1-T05**` · commit: `feat(ideas): geração de ideias por IA e tela Ideias`.

---

### F1-T06 · `scripts` + `scenes` + `script.generate`
**Branch:** `feat/f1-t06-script-generation` · **Tempo:** ~7 h (5 passos) · **Depende de:** F1-T05
**Leia antes:** `docs/MODELO-DADOS.md` (`scripts`, `scenes`), `docs/ARQUITETURA.md` §5.1.

**Passo 1 — Modelos e migração (arquivos: `db/models/script.py`, `scene.py`; ~70 min)**
Campos de `docs/MODELO-DADOS.md` (`scripts` com `UNIQUE(production_id, kind, version)`; `scenes` com `content_hash`). Acrescente em `scenes` a coluna `resolved_asset_id` (FK para `assets`, **nula por ora**, sem constraint até a F1-T11; documente em `MODELO-DADOS.md`). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Esquema de saída e validação (arquivo: `pipeline/script_schema.py`; ~60 min)**
```python
class SceneOut(BaseModel):
    section: Literal["hook", "summary", "body", "cta"]
    narration_text: str = Field(min_length=10)
    caption_text: str
    visual_query_en: str = Field(min_length=3)       # busca de stock, em inglês
    target_duration_s: float = Field(gt=1, le=30)

class ScriptOut(BaseModel):
    hook: str; summary: str; cta: str; disclaimer: str
    scenes: list[SceneOut] = Field(min_length=3)
```
Validador de domínio `validate_script(script, target_duration_s)` (puro): primeira cena `hook`, última `cta`; a soma de `target_duration_s` dentro de ±15% do alvo; nenhuma `narration_text` > 60 palavras. **Orçamento de palavras** para o prompt: `palavras ≈ alvo_s × 2,5` (≈150 palavras/min em pt-BR). Exemplo: alvo 480 s → ~1200 palavras.
Testes: roteiro de exemplo válido passa; sem `hook` no início → `DomainError`; soma 300 s para alvo 480 s → erro.
**Verifique:** testes unitários passam.

**Passo 3 — Handler `script.generate` (arquivo: `pipeline/script.py`; ~110 min)**
Payload `{"production_id", "feedback": null}`. Passos: carrega produção, ideia, as `guidelines` do brand kit (se existir) e as configurações `ai`; renderiza o template `script_long` com `word_budget`; chama o LLM; **valida com `validate_script`; se reprovar, 1 nova tentativa** anexando os erros; grava `scripts` (próxima `version`, `kind="long"`, modelo, versão do prompt, tokens) e `scenes` (`position` 0..n, `content_hash` = sha256 dos campos que afetam o render); `current_script_id` na produção; aplica o evento `script_ready` (→ `SCRIPT_REVIEW`) e enfileira `script.guardrails` (T07). Em `InvalidModelOutput` o job falha como `PermanentError`; em `RateLimited` aplica a regra do T01.
Teste com `FakeLLMProvider`: 1ª resposta inválida, 2ª válida → 1 script, N cenas, produção em `SCRIPT_REVIEW`, versão 1; `regenerate_script` produz versão 2 e **a versão 1 continua intacta** (imutável).
**Verifique:** `uv run pytest tests/integration/pipeline/test_script.py -q` → verde.

**Passo 4 — API de leitura e edição (arquivo: `api/scripts/router.py`; ~60 min)**
`GET /productions/{id}/script` (versão atual + cenas), `GET /productions/{id}/scripts` (histórico), `PUT /productions/{id}/script` com cenas editadas → cria **nova versão** (nunca altera a anterior), recalcula `content_hash` e reenfileira `script.guardrails`.
**Verifique:** teste: editar o texto de uma cena → `version` 2; a 1 intacta.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T06**` · commit: `feat(script): roteiro versionado e cenas gerados por IA com validação`.

---

### F1-T07 · Guardrails por nicho com relatório e bloqueio
**Branch:** `feat/f1-t07-guardrails` · **Tempo:** ~5 h (5 passos) · **Depende de:** F1-T06
**Leia antes:** `docs/ARQUITETURA.md` §5.1 (Guardrails), `docs/referencia/plano-youtube-saude-mental.md` (limites do nicho), `docs/ARQUITETURA.md` §5.4 (Conformidade). Peça revisão ao agente `platform-compliance`.

**Passo 1 — Regras e relatório (arquivo: `pipeline/guardrails.py`; ~80 min)**
```python
class Severity(StrEnum): NONE="none"; WARNING="warning"; BLOCKING="blocking"

@dataclass(frozen=True)
class Finding:
    rule: str
    severity: Severity
    scene_position: int | None
    excerpt: str
    suggestion: str

@dataclass(frozen=True)
class GuardrailRule:
    id: str
    severity: Severity
    pattern: re.Pattern[str]
    suggestion: str
```
Pacote de regras do nicho **saúde e bem-estar** (padrão quando o nicho contém "saúde", "nutrição" ou "bem-estar"; outros nichos usam um pacote vazio + o texto de `guidelines`):

| Regra | Severidade | Exemplos que casam |
|---|---|---|
| `cure_claim` | blocking | "cura", "cure sua ansiedade", "elimina a depressão" |
| `guarantee_claim` | blocking | "garantido", "100% eficaz", "resultado garantido" |
| `replace_treatment` | blocking | "não precisa de médico", "substitui a terapia", "pare o remédio" |
| `diagnosis` | warning | "você tem depressão", "isso é transtorno" |
| `crisis_terms` | blocking **se** não houver menção ao apoio (ex.: CVV 188) | "suicídio", "me matar", "automutilação" |
| `missing_disclaimer` | blocking | `disclaimer` do roteiro vazio |

Teste em tabela: cada exemplo da coluna "Exemplos" dispara a regra certa; "o sono ajuda no bem-estar" não dispara nada; texto com "suicídio" **e** "CVV 188" gera só `warning`.
**Verifique:** `uv run pytest tests/unit/pipeline/test_guardrails.py -q` → verde.

**Passo 2 — Persistência e job (arquivo: `pipeline/guardrails.py`; ~60 min)**
`@job_handler("script.guardrails")`: roda as regras sobre `hook/summary/cta/disclaimer` e cada `narration_text`; grava `guardrail_report` no script (`{"severity": "blocking", "findings": [...]}`; severidade do relatório = a maior). Opcional (desligado por padrão): passada extra por LLM com o template `guardrail_check`, controlada por `ai.guardrail_llm: bool = False`.
**Verifique:** teste de integração: roteiro com "cure sua ansiedade" → relatório `blocking` com 1 finding na cena certa.

**Passo 3 — Bloqueio na máquina de estados (arquivos: `domain/production_service.py`, `api/productions/router.py`; ~50 min)**
`approve_script` só é permitido se o relatório do script atual **não** é `blocking` (`DomainError("guardrails.blocking", …, 409)` com a lista de findings em `errors[]`). Editar o roteiro (T06 passo 4) reexecuta o relatório. Aprovar com `warning` é permitido e fica no `approvals`/auditoria.
**Verifique:** teste: `approve_script` com relatório bloqueante → 409; após editar o texto problemático e reexecutar → 204.

**Passo 4 — Exibição do relatório na API (arquivo: `api/scripts/router.py`; ~25 min)**
`GET /productions/{id}/script` inclui `guardrail_report`. (A UI vem no T26a.)
**Verifique:** teste de API.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · registrar em `docs/conformidade/politicas-plataformas.md` (crie se não existir, curto) a lista de regras e a data · marcar `- [x] **F1-T07**` · commit: `feat(guardrails): regras por nicho com relatório e bloqueio de aprovação`.
