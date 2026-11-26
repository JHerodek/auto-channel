# F6, Nuvem opcional (parte 1): Render Agent, S3Storage e render por Lambda

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F6-T01a, F6-T01b, F6-T02, F6-T03a, F6-T03b. Pressupõe F0, F1 e F3-T02 (cache por `segment_hash`) concluídas.
> A F6 é **opcional** e é **exceção ao orçamento zero** (`docs/ARQUITETURA.md` §2.4). Nada aqui roda sem o usuário ativar o perfil `hybrid`.
>
> **Regras de segurança desta parte (valem para todas as fichas):**
> 1. **Nunca** chamar a AWS de verdade (nem `aws ...`, nem `boto3` sem *stub*). Testes usam `moto` (`from moto import mock_aws`) ou classes falsas; um *fixture* de sessão define `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SECURITY_TOKEN` e `AWS_SESSION_TOKEN` como `testing`, `AWS_DEFAULT_REGION=us-east-1`, e **remove** `AWS_PROFILE`, para nenhuma credencial real ser usada por engano. O `mock_aws` precisa estar ativo **antes** de criar o cliente `boto3` (nunca crie cliente no nível do módulo).
> 2. Todo segredo (token de agente, chave de assinatura HMAC, segredo de callback) aparece **uma única vez**, é guardado cifrado (F0-T11) e **nunca** vai para log, resposta ou teste (use `"test-secret-0000"`).
> 3. Os endpoints de agente e de callback são a **única** exceção ao token de instância da F0-T09 e têm autenticação própria; cada ficha diz qual rota entra na lista de isentas e como é protegida.
> 4. Peça revisão ao agente `security-auditor` ao fim de T01b, T02 e T03b.
>
> **Nomes reais (conferidos no código em 24/11/2026; caminhos relativos a `backend/src/autochannel/`):**
>
> | Nome | Onde | Assinatura / observação |
> |---|---|---|
> | `reserve` | `jobs/queue.py` | `reserve(session, worker_id, capabilities: set[Capability], *, now, lease_seconds=60, limits_for=..., limiter=None, overflow=None, overflowed=None) -> Job \| None`. **Não filtra por tipo de job** (ver T01a passo 4) |
> | `complete`, `fail_job`, `extend_lease`, `update_progress` | `jobs/queue.py` | `complete(session, job_id, worker_id, result, *, now)`; `fail_job(session, job_id, worker_id, exc, *, now)`; `extend_lease(session, job_id, worker_id, *, now, lease_seconds)` |
> | `reap_expired` | `jobs/reaper.py` | o ceifador que devolve jobs com lease vencido |
> | `Capability` | `jobs/types.py` | `IO="io"`, `FFMPEG="ffmpeg"`, `GPU="gpu"` |
> | worker inline | `jobs/worker.py` | `worker_id="inline:main"`, `DEFAULT_CAPABILITIES = {IO, FFMPEG}` |
> | `StorageBackend`, `LocalStorage` | `storage/port.py`, `storage/local.py` | `put_file`, `local_path` (**síncrono**), `delete`, `exists` |
> | `storage_key`, `ingest` | `storage/assets.py` | `projects/<project_id>/<kind>/<sha[:2]>/<sha><ext>`; `ingest(session, storage, project_id, src, kind, *, source, retention, delete_source, duration_s, width, height)` |
> | `build_segment_args`, `render_segment`, `escape_filter_path`, `count_frames` | `render/ffmpeg/segment.py` | o plano chamava de `build_segment_command`; o nome real é `build_segment_args(scene, profile, output, ass=None, fonts_dir=None, vertical_mode=None)` |
> | `run`, `run_checked`, `ffprobe_json` | `render/ffmpeg/run.py` | |
> | `segment_hash` | `render/hashing.py` | **não** inclui o encoder |
> | handler `render.segment` | `pipeline/render_segments.py` | `render_scene_segment(ctx, payload)`; cria `LocalStorage(ctx.storage_root)` direto; `FONTS_DIR` = `render/fonts` |
> | `record_usage` / `check_budget` | `usage/service.py` / `usage/budget.py` | |
> | `deploy_profile` | `config.py` (`Settings`) | `dev \| desktop \| hybrid`, padrão `desktop` |
> | isenções | `api/security.py` (`TOKEN_EXEMPT_PATHS`, token de instância) e `api/auth/guard.py` (`EXEMPT_PATHS`, login) | as duas comparam o **caminho exato**, não prefixo. O plano chamava de `EXEMPT` |
> | `RenderSettings` | `settings/schemas.py` | |
> | Tela da Fila | `frontend/src/features/queue/QueuePage.tsx` | status do sistema em `GET /api/v1/system/status` |
>
> **Decisão de storage no `hybrid` (revisão de 24/11/2026; ARQUITETURA §2.4):** o storage **principal continua `LocalStorage`** (no EBS, no EC2). O S3 é só **área de troca** (prefixo `render/`, insumos e saídas de agentes e do Lambda, 1 dia) e **backup** (Litestream, `backup/`). Por isso o `S3Storage` da F6-T02 implementa uma porta nova e pequena, `TransferStore`, e **não** a `StorageBackend`. Os 17 módulos que criam `LocalStorage(...)` direto continuam iguais.
>
> **Contrato de argumentos remotos (vale para agente e Lambda):** o servidor monta os argumentos com `build_segment_args` usando **placeholders** no lugar dos caminhos: `{input0}` (clipe), `{input1}` (legenda `.ass`, quando há legenda ou texto sobreposto), `{fonts}` (pasta de fontes empacotada do lado de quem executa) e `{output}`. O placeholder aparece **dentro** da string do `-vf`/`-filter_complex` (`ass={input1}:fontsdir={fonts}`), porque é assim que `_ass_filter` monta o filtro; `escape_filter_path` não altera `{` e `}`, então o placeholder chega intacto. Quem executa substitui: em `-i` pelo caminho cru; dentro de filtro por `escape_filter_path(caminho)`. Encoder remoto **sempre `libx264`** (`dataclasses.replace(profile, encoder="libx264")`): o Lambda não tem GPU e o EC2 também cai em `libx264`, então todo segmento de uma produção `hybrid` sai do mesmo encoder.
>
> **Verificado em 17/11/2026** (Context7): Litestream 0.5.x (`litestream restore -o` e `litestream.yml` com `dbs`/`replica`), OpenTofu (`required_providers` com `hashicorp/aws`). **Verificado em 24/11/2026** (Context7): `moto` (`mock_aws` como decorador ou contexto; variáveis falsas da regra 1). O que for específico da AWS (Lambda em imagem de contêiner) a ficha manda **conferir na documentação oficial** antes de usar.

---

### F6-T01a · Protocolo do Render Agent: lease por long-poll e heartbeat
**Branch:** `feat/f6-t01a-agent-lease` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T02
**Leia antes:** `docs/ARQUITETURA.md` §4.5 e §4.6 (diagrama), `docs/MODELO-DADOS.md` (`render_agents`), `.claude/rules/api-conventions.md` (última regra: endpoints de agentes).
**Resultado observável:** um cliente de teste registra um agente, pede um lease, recebe um job `render.segment` e mantém o lease com heartbeat; fora do perfil `hybrid` as rotas respondem 404.

**Passo 1 — Modelo `RenderAgent` e migração (arquivo: `db/models/render_agent.py`; ~45 min)**
Campos de `docs/MODELO-DADOS.md` (`render_agents`: `name` único, `token_hash`, `capabilities` em `JSON` com lista, `slots`, `version`, `os`, `gpu`, `last_seen_at`, `status` ∈ `online|offline|revoked`). Acrescente `signing_key_enc` (`LargeBinary`) e `signing_key_dek` (`LargeBinary`) para a chave de assinatura do T01b (nulas por ora). Migração via `/migration`.
**Verifique:** `uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head` → sem erro.

**Passo 2 — Token de agente e dependência de autenticação (arquivos: `agent/auth.py`, `api/agents/deps.py`; ~70 min)**
```python
def new_agent_token() -> tuple[str, str]:
    token = "acag_" + secrets.token_urlsafe(32)        # mostrado UMA vez
    return token, hashlib.sha256(token.encode()).hexdigest()

async def get_agent(request: Request, session: SessionDep) -> RenderAgent:
    # lê "Authorization: Bearer acag_..."; compara sha256 com hmac.compare_digest;
    # agente revogado -> 401 "agent.revoked"; token inexistente -> 401 "agent.invalid_token"
```
Rotas do usuário (exigem a sessão normal): `POST /api/v1/agents` (`{"name": "pc-da-sala", "capabilities": ["ffmpeg"], "slots": 1}` → `201 {"id", "name", "token": "acag_..."}`, **o token só aparece nesta resposta**), `GET /api/v1/agents` (sem token), `POST /api/v1/agents/{id}/actions/revoke`.
**Isenção do token de instância e do login:** hoje há **duas** listas, ambas por caminho exato: `TOKEN_EXEMPT_PATHS` em `api/security.py` (token de instância) e `EXEMPT_PATHS` em `api/auth/guard.py` (login). Acrescente nos dois módulos uma tupla `AGENT_MACHINE_PREFIXES: Final = ("/api/v1/agents/lease", "/api/v1/agents/jobs/")` e troque o teste `path in ...` por `path in ... or path.startswith(AGENT_MACHINE_PREFIXES)`. Proteja essas rotas com `get_agent`. As rotas do usuário (`/api/v1/agents`, `/api/v1/agents/{id}/actions/revoke`) **não** entram: continuam com token de instância e sessão.
Testes: token certo → 200; errado → 401; revogado → 401; `GET /api/v1/agents` **não** contém `token` nem `token_hash` no corpo; `POST /api/v1/agents` **sem** o token de instância → 401 `security.missing_token` (a isenção não vazou para a rota do usuário); `/api/v1/agents/leasex` não é isenta (o prefixo é a rota inteira).
**Verifique:** `uv run pytest tests/integration/api/test_agents_auth.py -q` → verde.

**Passo 3 — Desligar fora do `hybrid` (arquivo: `api/agents/router.py`; ~30 min)**
Dependência `require_hybrid` aplicada a **todas** as rotas `/api/v1/agents/*`: `deploy_profile != "hybrid"` → `404 agents.disabled` (o endpoint "não existe" no desktop e no dev; ARQUITETURA §6).
**Verifique:** teste: com `deploy_profile="dev"` o `POST /api/v1/agents/lease` devolve 404 mesmo com token válido.

**Passo 4a — Filtro por tipo no `reserve` (arquivo: `jobs/queue.py`; ~40 min)**
O `reserve` real só filtra por capacidade. Com `ffmpeg`, o agente receberia também `render.assemble`, thumbnails e o Short, que dependem do banco e do storage local. Acrescente dois parâmetros opcionais, só por palavra-chave, sem mudar o comportamento atual:
```python
async def reserve(session, worker_id, capabilities, *, now, lease_seconds=60,
                  job_types: frozenset[str] | None = None,      # só estes tipos
                  exclude_types: frozenset[str] = frozenset(),  # nunca estes
                  limits_for=get_limits, limiter=None, overflow=None, overflowed=None) -> Job | None
```
Aplique os dois filtros na mesma consulta que já filtra capacidade (dentro do `BEGIN IMMEDIATE`). Testes: job `render.assemble` na fila + `job_types={"render.segment"}` → `None`; `exclude_types={"render.segment"}` não pega o segmento; sem os parâmetros, a suíte antiga da fila continua verde.
**Verifique:** `uv run pytest tests -q -k "queue or reserve"` → verde.

**Passo 4 — `POST /api/v1/agents/lease` com long-poll (arquivo: `api/agents/lease.py`; ~100 min)**
Corpo: `{"capabilities": ["ffmpeg"], "slots_free": 1, "version": "0.1.0", "os": "win32", "gpu": null}`. Fluxo: atualiza `last_seen_at`/`version`/`os`/`gpu`; capacidades efetivas = interseção com as cadastradas **e** só `ffmpeg`/`gpu` (agente **nunca** recebe `io`); laço até **25 s**: chama `reserve(session, f"agent:{agent.name}", capabilities, now=..., lease_seconds=60, job_types=frozenset({"render.segment"}))`; achou → `200` com o job (`job_id`, `type`, `payload`, `lease_expires_at`, `heartbeat_every_s: 15`); não achou em 25 s → `204`. Espera entre tentativas: `await asyncio.sleep(1.0)` (não bloqueia o *event loop*). `slots_free == 0` → `204` imediato. A reserva respeita o rate limiter e o `BEGIN IMMEDIATE` da F0.
Teste com `FakeClock`/`now` injetado: (a) fila vazia + `timeout_s` reduzido para 0,3 s por parâmetro de teste → 204; (b) job `render.segment` na fila → 200 e `lease_owner == "agent:pc-da-sala"`; (c) job `io` na fila → 204 (o agente não pega); (d) dois agentes disputando 1 job → só um recebe; (e) job `render.assemble` (capacidade `ffmpeg`) na fila → 204.
**Worker inline no `hybrid`:** enquanto houver agente `online`, o worker `inline:main` chama `reserve(..., exclude_types=frozenset({"render.segment"}))`, senão ele pegaria o segmento primeiro. A decisão fina (agente, Lambda ou inline) vem da F6-T03b (`choose_backend`); aqui basta "agente online → inline não pega segmento".
**Verifique:** `uv run pytest tests/integration/api/test_agents_lease.py -q` → 5 passed.
Se falhar: o teste (a) demora 25 s → o `timeout_s` precisa ser injetável (`LeaseSettings`), não constante.

**Passo 5 — Heartbeat, cancelamento e agente "offline" (arquivos: `api/agents/jobs.py`, `agent/presence.py`; ~70 min)**
`POST /api/v1/agents/jobs/{job_id}/heartbeat` (`{"progress": 0.4, "message": "frame 120/300"}`): confere que o `lease_owner` é o agente (senão 409 erro `lease_lost` (da F0-T13a)), chama `extend_lease` e `update_progress`, publica `job.updated` no `EventBus` e responde `{"cancel": false}` (`true` se o job foi cancelado). Função pura `agent_status(last_seen_at, now)`: `online` se visto há ≤ 45 s, senão `offline` (3 batimentos perdidos); `revoked` vence. Se o agente some, o **ceifador** (F0-T13a) devolve o job à fila quando o lease expira.
Testes: heartbeat estende o lease (data nova > antiga); de outro agente → 409; `agent_status` em tabela (10 s → online, 60 s → offline, revogado → revoked).
**Verifique:** `uv run pytest tests/integration/api/test_agents_heartbeat.py tests/unit/agent -q` → verde.

**Fechamento:** gate do backend · `python scripts/check_docs.py` · atualizar `docs/MODELO-DADOS.md` (`signing_key_enc`, `signing_key_dek`) · marcar `- [x] **F6-T01a**` · commit: `feat(agent): protocolo do Render Agent com lease por long-poll e heartbeat`.

---

### F6-T02 · `S3Storage` com lifecycle
**Branch:** `feat/f6-t02-s3-storage` · **Tempo:** ~6 h (6 passos) · **Depende de:** F1-T11
**Leia antes:** `docs/ARQUITETURA.md` §2.4 (linhas S3 e regra do lifecycle) e §4.7, `storage/port.py` e `storage/local.py` (F1-T11). **Confira na documentação oficial do boto3** as assinaturas de `generate_presigned_url`, `put_object_tagging` e `head_object`.
**Resultado observável:** `S3Storage` implementa a porta `TransferStore` (área de troca com agentes e Lambda; **não** substitui o `LocalStorage`, ver "Decisão de storage" no topo) e gera URLs pré-assinadas; tudo testado com `moto`, sem AWS.

**Passo 1 — Dependências e *guard* de credenciais nos testes (arquivos: `backend/pyproject.toml`, `tests/conftest.py`; ~30 min)**
```bash
cd backend && uv add boto3 && uv add --dev "moto[s3]"
```
No `conftest.py`, *fixture* `autouse` de sessão: define as 5 variáveis de teste da regra 1 e remove `AWS_PROFILE` (o `monkeypatch` é de escopo de função; num *fixture* de sessão use `pytest.MonkeyPatch.context()`). Teste que **prova** o guard: `os.environ["AWS_ACCESS_KEY_ID"] == "testing"`.
**Verifique:** `uv run pytest tests/unit/test_aws_guard.py -q` → 1 passed.

**Passo 2 — Porta `TransferStore` (arquivo novo: `storage/transfer.py`; ~40 min)**
**Não** mexa em `storage/port.py` nem em `storage/local.py`. Crie uma porta separada:
```python
@dataclass(frozen=True)
class ObjectInfo:
    size_bytes: int
    sha256: str | None          # do metadado, quando houver

class TransferStore(Protocol):
    async def upload(self, src: Path, key: str, *, tags: dict[str, str] | None = None) -> None: ...
    async def download(self, key: str, dest: Path) -> None: ...
    async def presign_get(self, key: str, *, expires_s: int = 900) -> str: ...
    async def presign_put(self, key: str, *, expires_s: int = 900, content_type: str | None = None) -> str: ...
    async def head(self, key: str) -> ObjectInfo | None: ...
    async def set_tags(self, key: str, tags: dict[str, str]) -> None: ...
    async def delete(self, key: str) -> None: ...

def transfer_key(project_id: uuid.UUID, job_id: uuid.UUID, name: str) -> str:
    return f"render/{project_id}/{job_id}/{name}"     # ex.: input0.mp4, input1.ass, output.mp4
```
`transfer_key` valida `name` (só `[a-z0-9_.-]`, sem `/` nem `..`). Teste: `transfer_key(p, j, "../x")` → `DomainError`.
**Verifique:** `uv run mypy` → sem erros; o teste passa.

**Passo 3 — `S3Storage` (arquivo: `storage/s3.py`; ~120 min)**
`S3Storage(bucket, client=None)` implementa `TransferStore`; o cliente `boto3` é injetável. `boto3` é **síncrono**: toda chamada vai em `asyncio.to_thread`. Só aceita chaves com prefixo `render/` (ou `backup/`, reservado ao Litestream), sem `..` nem caminho absoluto. `upload` usa `upload_file` com `ExtraArgs={"Metadata": {"sha256": ...}, "Tagging": "retention=ephemeral"}` (tags usadas pelo lifecycle); `download` usa `download_file` para um arquivo temporário e renomeia (nunca deixa destino parcial). `presign_get/put` usam `generate_presigned_url("get_object"/"put_object", Params={"Bucket", "Key"}, ExpiresIn=expires_s)`; **limite máximo de 3600 s** (acima → `DomainError("storage.invalid_expiry")`).
Testes com `moto` (`mock_aws`): `upload` → `head` traz o tamanho e o `sha256`; `delete` → `head` devolve `None`; chave `../x` ou `projects/...` → erro; `presign_get` devolve URL com `X-Amz-Signature` e `X-Amz-Expires=900`; `expires_s=7200` → erro; `download` baixa e o conteúdo bate.
**Verifique:** `uv run pytest tests/unit/storage/test_s3.py -q` → 6 passed. Nenhum teste toca a rede (`grep -rn "amazonaws.com" tests | grep -v moto` → nada).

**Passo 4 — Regras de lifecycle como dado (arquivo: `storage/lifecycle.py`; ~60 min)**
Função pura `lifecycle_rules() -> list[dict]` com as regras da ARQUITETURA §2.4, no formato do `put_bucket_lifecycle_configuration`:

| Regra | Filtro | Ação |
|---|---|---|
| `render-1d` | prefixo `render/` | expira em 1 dia |
| `ephemeral-1d` | tag `retention=ephemeral` | expira em 1 dia |
| `abort-multipart` | prefixo vazio | aborta *multipart* incompleto após 1 dia |

O prefixo `backup/` (Litestream) **não** entra em nenhuma regra de expiração. Como o storage principal é local, não há arquivo final no S3 e a regra "finais 7 dias após a publicação" da ARQUITETURA §2.4 não se aplica (registrado em "Divergências"). **O bucket e o lifecycle reais são criados pelo OpenTofu (F6-T04a)**; esta função existe para o OpenTofu e os testes usarem **a mesma definição** (o teste de T04a lê o `.tf` e compara os números). Teste: `moto` aplica `lifecycle_rules()` e `get_bucket_lifecycle_configuration` devolve 3 regras.
**Verifique:** `uv run pytest tests/unit/storage/test_lifecycle.py -q` → verde.

**Passo 5 — Escolha pela configuração (arquivos: `storage/registry.py`, `config.py`; ~40 min)**
`get_transfer_store(settings) -> TransferStore | None`: em `deploy_profile="hybrid"` com `S3_BUCKET` definido → `S3Storage`; `hybrid` sem `S3_BUCKET` → `DomainError("storage.s3_not_configured")` no *startup*; fora do `hybrid` → `None` (desktop e dev não têm área de troca). O `STORAGE_BACKEND` do `.env.example` **continua `local`**; o valor `s3` não é suportado (storage principal é sempre local, ver o topo) e deve dar erro claro no *startup* em vez de ser ignorado. Nunca `if backend ==` fora do registro.
**Verifique:** testes: `hybrid` sem bucket → erro claro; `STORAGE_BACKEND=s3` → erro claro; `desktop` → `None`.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · revisão do `security-auditor` (chaves de objeto, expiração) · marcar `- [x] **F6-T02**` · commit: `feat(storage): S3Storage com URLs pré-assinadas e regras de lifecycle`.

---

### F6-T01b · Render Agent: `complete`/`fail` assinados, URLs pré-assinadas, tela de agentes e cliente
**Branch:** `feat/f6-t01b-agent-complete` · **Tempo:** ~8,5 h (8 passos) · **Depende de:** F6-T01a, F6-T02
**Leia antes:** `docs/ARQUITETURA.md` §4.6 (passos `complete(hash, quadros, sha256) assinado`), ficha do F6-T01a, `render/hashing.py` e `pipeline/render_segments.py` (F1-T17a).

**Passo 1 — Assinatura HMAC, função pura (arquivo: `agent/signing.py`; ~60 min)**
```python
def sign(key: bytes, *, ts: int, job_id: str, body: bytes) -> str:
    msg = f"{ts}.{job_id}.".encode() + hashlib.sha256(body).hexdigest().encode()
    return hmac.new(key, msg, hashlib.sha256).hexdigest()

def verify(key: bytes, *, ts: int, job_id: str, body: bytes, signature: str, now: int, window_s: int = 300) -> bool:
    # False se |now - ts| > window_s; compara com hmac.compare_digest
```
Cabeçalhos: `X-AC-Timestamp` (segundos Unix) e `X-AC-Signature` (hex). Testes: assinatura válida passa; corpo alterado falha; `ts` 301 s no passado falha; `job_id` diferente falha.
**Verifique:** `uv run pytest tests/unit/agent/test_signing.py -q` → 4 passed.

**Passo 2 — Chave de assinatura por agente (arquivo: `agent/auth.py`; ~45 min)**
No `POST /api/v1/agents` (T01a), gere também `signing_key` (32 bytes, base64) e devolva **junto do token, uma única vez**; grave só **cifrada** (envelope AES-GCM da F0-T11, com `aad = b"agent:" + id`) em `signing_key_enc`/`signing_key_dek`. Função interna `load_signing_key(agent)`.
**Verifique:** teste: a resposta do `POST` contém `signing_key`; o `GET` não; no banco o texto da chave de teste **não** aparece.

**Passo 3a — Separar preparo e finalização do segmento (arquivo: `pipeline/render_segments.py`; ~90 min)**
Hoje `render_scene_segment` faz tudo num bloco: lê a cena, calcula o hash, consulta o cache, escreve o `.ass`, renderiza e grava. Extraia, **sem mudar o comportamento local** (os testes do F1/F3 continuam verdes):
```python
@dataclass(frozen=True)
class SegmentPlan:
    render_id: uuid.UUID; project_id: uuid.UUID; raw_entry: dict[str, Any]
    spec: SceneSpec; profile: RenderProfile; vertical_mode: str | None
    digest: str; clip_path: Path; ass_text: str | None     # None = sem legenda nem texto

async def prepare_segment(ctx, payload) -> SegmentPlan | None:
    # passos 1 e 2 atuais; devolve None quando o cache resolveu (já gravou o segmento)

async def finalize_segment(ctx, plan: SegmentPlan, out: Path) -> dict[str, Any]:
    # o `ingest` + `_upsert_segment` + `_mark_segments_done_if_complete` atuais

def remote_args(plan: SegmentPlan) -> list[str]:
    spec = dataclasses.replace(plan.spec, clip_path=Path("{input0}"))
    profile = dataclasses.replace(plan.profile, encoder="libx264")
    return build_segment_args(spec, profile, "{output}",
                              ass="{input1}" if plan.ass_text else None,
                              fonts_dir="{fonts}" if plan.ass_text else None,
                              vertical_mode=plan.vertical_mode)
```
O handler local vira `plan = await prepare_segment(...)`; `None` → devolve `{"cached": True, ...}`; senão escreve `ass_text`, chama `render_segment` e `finalize_segment`.
Teste novo: `remote_args` de uma cena com legenda contém `-i {input0}`, `ass={input1}:fontsdir={fonts}` e termina em `{output}`; nenhum caminho real do disco aparece nos argumentos.
**Verifique:** `uv run pytest tests -q -k "render_segment or segments"` → verde (suíte antiga + o teste novo).

**Passo 3 — Insumos na área de troca e URLs pré-assinadas no lease (arquivo: `api/agents/lease.py`; ~70 min)**
Quando o `reserve` entrega um `render.segment` ao agente: `plan = await prepare_segment(...)`; se `None` (cache), conclua o job ali mesmo e volte ao laço. Senão, envie os insumos para a área de troca com `transfer_key(project_id, job_id, ...)`: o clipe como `input0<ext>` (`upload(plan.clip_path, ...)`) e, se houver, o `.ass` como `input1.ass`. Saída: `output.mp4`. Troque cada chave por **URL pré-assinada**: `presign_get` para entradas e `presign_put` para a saída (`expires_s=900`). **O agente nunca recebe credencial AWS.** O lease sai assim:
```json
{"job_id": "…", "type": "render.segment", "heartbeat_every_s": 15,
 "args": ["-y", "-hide_banner", "-loglevel", "error", "-i", "{input0}", "-vf", "scale=…,ass={input1}:fontsdir={fonts}", "…", "{output}"],
 "inputs": [{"name": "input0", "url": "https://…"}, {"name": "input1", "url": "https://…"}],
 "output": {"url": "https://…", "key": "render/<project_id>/<job_id>/output.mp4"},
 "expect": {"frame_count": 102, "segment_hash": "abcd…"}}
```
Teste com `moto`: o lease devolve URLs com `X-Amz-Signature`; todas as chaves ficam **dentro** de `render/<project_id>/<job_id>/` do job (isolamento); cena sem legenda → só `input0`.
**Verifique:** `uv run pytest tests/integration/api/test_agents_lease_urls.py -q` → verde.

**Passo 4 — `complete` e `fail` assinados (arquivo: `api/agents/jobs.py`; ~100 min)**
`POST /api/v1/agents/jobs/{job_id}/complete` — corpo `{"segment_hash", "frame_count", "sha256", "size_bytes", "output_key"}`. Ordem das checagens: (1) `get_agent`; (2) `lease_owner` do job é o agente; (3) **assinatura** (`verify`, janela de 300 s) → 401 `agent.bad_signature`; (4) `segment_hash` e `frame_count` iguais ao esperado do job; (5) `output_key` é exatamente `transfer_key(project_id, job_id, "output.mp4")` e `transfer.head(output_key)` existe com `size_bytes` igual → senão 422 `agent.output_mismatch`; (6) **baixa** a saída (`transfer.download`) para um temporário em `ctx.storage_root`, confere `sha256` e `count_frames` (divergiu → 422 `agent.output_mismatch` e apaga o temporário); (7) `finalize_segment(ctx, plan, tmp)` (passo 3a), que faz o `ingest` local com `delete_source=True`, e `complete` do job; (8) apaga os objetos `render/<project_id>/<job_id>/` (o lifecycle de 1 dia é só a rede de segurança). O `plan` é recalculado com `prepare_segment`; guarde o `segment_hash` esperado no `result` do lease para conferir. **Idempotente**: repetir o mesmo `complete` devolve 200 sem duplicar. `POST …/fail` (`{"code": "ffmpeg_error", "message": "…", "retryable": true}`) assinado igual; chama `fail_job` (`retryable=false` → `PermanentError`).
O segmento baixado tem poucos MB (720p, alguns segundos); baixar e conferir é mais simples e mais seguro que registrar um *asset* sem ver o arquivo.
Testes: fluxo feliz; assinatura errada → 401 e o job continua `leased`; `output_key` de outro job → 422; `sha256` diferente do enviado → 422; `complete` duplicado → 1 só `render_segments`; `fail` retryable volta à fila com `run_after`.
**Verifique:** `uv run pytest tests/integration/api/test_agents_complete.py tests/integration/pipeline -q` → verde.

**Passo 5 — Cliente do agente (arquivos: `agent/client.py`, `agent/runner.py`; ~100 min)**
`AgentClient(base_url, token, signing_key, http=httpx.AsyncClient)` com `lease()`, `heartbeat()`, `complete()`, `fail()` (assina com `sign`). `AgentRunner.run_once()`: `lease` → baixa as `inputs` (por URL, em `tmp`) → `validate_ffmpeg_args` e `fill_placeholders` de `render/ffmpeg/argcheck.py` (F6-T03a passo 2; **escreva esse módulo aqui**, o T03a só o reaproveita) com `{fonts}` = `FONTS_DIR` do pacote → roda o FFmpeg com `run_checked` (`render/ffmpeg/run.py`), com heartbeat a cada 15 s → confere `count_frames` contra `expect.frame_count` → `PUT` da saída na URL → `complete` com `sha256` e `size_bytes`. Erros → `fail` com `retryable` conforme o tipo. O servidor é confiável, mas o agente roda no PC do usuário: nada é executado sem passar pelo `validate_ffmpeg_args`.
Teste com servidor falso (`httpx.MockTransport`) e FFmpeg real curto (clipe de 1 s **com legenda**, para exercitar `ass={input1}:fontsdir={fonts}`): `run_once()` termina com `complete` assinado; argumento `-i http://evil/x` → recusado antes de executar.
**Verifique:** `uv run pytest tests/integration/agent/test_runner.py -q` → verde.

**Passo 6 — Tela de agentes (arquivos: `frontend/src/features/queue/AgentsPanel.tsx`, `CreateAgentDialog.tsx`; ~90 min)**
Painel na rota `/queue` (`QueuePage.tsx`; aba **Agentes**; só aparece com `deploy_profile` = `hybrid`; hoje o `StatusOut` de `GET /api/v1/system/status` **não** traz o perfil: acrescente o campo `deploy_profile` e regenere o `frontend/openapi.json`, que o CI compara com `scripts/check_openapi.py`): tabela (nome, SO, GPU, versão, slots, `StatusBadge` online/offline/revogado **com texto**, visto há…), botão **Novo agente** que mostra o **token e a chave de assinatura uma única vez** (cópia e caixa "Já guardei" obrigatória, como o código de recuperação da F0-T26), **Revogar** (`ConfirmDialog`). Atualiza por SSE.
**Verifique:** testes de componente: os segredos somem depois de confirmar; revogar chama o endpoint; `jest-axe` sem violações; `pnpm lint && pnpm typecheck && pnpm test` → verdes.

**Passo 7 — Fechamento (~20 min)**
Gates do backend e do frontend · `# TODO(F6-T05)` no cliente para o modo desktop · revisão do `security-auditor` · marcar `- [x] **F6-T01b**` · commit: `feat(agent): complete/fail assinados, URLs pré-assinadas, cliente e tela de agentes`.

---

### F6-T03a · Imagem Lambda de render (sem acesso ao banco)
**Branch:** `feat/f6-t03a-lambda-image` · **Tempo:** ~6 h (5 passos) · **Depende de:** F6-T02, F1-T17b
**Leia antes:** `docs/ARQUITETURA.md` §2.4 (linhas Lambda e ECR), §4.4 item 9, `ffmpeg.lock`, `scripts/fetch-ffmpeg`. **Confira na documentação oficial da AWS** a imagem base `public.ecr.aws/lambda/python` (tag da versão 3.12), o contrato do `handler` e o emulador local (RIE) antes de escrever o `Dockerfile`.
**Resultado observável:** a imagem constrói localmente e, rodando com o emulador do Lambda, renderiza um segmento de teste a partir de arquivos locais, sem rede e sem banco.

> **Regra fixa:** a função **não** acessa o banco, **não** usa credencial além das URLs pré-assinadas do payload e (no T03b) do segredo do callback. Nada de `boto3` no *handler* de render.

**Passo 1 — Contrato do evento (arquivo: `infra/lambda-render/contract.py`; ~50 min)**
Modelo do evento de entrada com `dataclasses` (sem Pydantic, para a imagem ficar pequena; mesmo formato do lease do T01b, mais o callback):
```json
{"job_id": "…", "args": ["-y", "-hide_banner", "-loglevel", "error", "-i", "{input0}", "-vf", "…,ass={input1}:fontsdir={fonts}", "…", "{output}"],
 "inputs": [{"name": "input0", "url": "https://…"}, {"name": "input1", "url": "https://…"}],
 "output": {"url": "https://…", "key": "render/<project_id>/<job_id>/output.mp4"},
 "expect": {"frame_count": 102, "segment_hash": "abcd…"},
 "callback": {"url": "https://painel.exemplo.com/api/v1/render/callback", "secret_param": "/auto-channel/lambda-callback-secret"}}
```
Arquivo **sem dependências** do pacote `autochannel` (a imagem não leva o backend). Teste: evento válido carrega; sem `output` → erro de validação.
**Verifique:** `uv run pytest tests/unit/lambda_render/test_contract.py -q` → verde (o teste adiciona `infra/lambda-render` ao `sys.path` por *fixture*).

**Passo 2 — Validação dos argumentos (arquivo: `infra/lambda-render/validate.py`; ~50 min)**
O módulo `backend/src/autochannel/render/ffmpeg/argcheck.py` nasce no T01b (passo 5), **sem importar nada do resto do pacote**. Confira que ele tem as regras abaixo (complete o que faltar) e reaproveite-o: o `agent/runner.py` importa normalmente, e a imagem Lambda copia esse **único arquivo** no `Dockerfile` (passo 4). O `validate.py` de `infra/lambda-render/` vira só um *re-export* fino (`from argcheck import validate_ffmpeg_args, fill_placeholders`), com um teste que importa pelos dois caminhos.
`validate_ffmpeg_args(args, input_names)`:
- placeholders aceitos: `{inputN}` (só os nomes de `input_names`), `{output}` e `{fonts}`; qualquer outro `{...}` → recusa;
- `{output}` aparece **uma vez** e é o último argumento; todo `-i` é seguido de um `{inputN}` inteiro;
- argumento que começa com `-/` (FFmpeg 7+: lê o valor da opção de um **arquivo**), `-filter_script`, `-filter_complex_script`, `-dump_attachment` → recusa;
- em qualquer argumento: `http:`, `https:`, `ftp:`, `tcp:`, `udp:`, `rtmp:`, `file:`, `pipe:`, `concat:`, `subfile:`, `data:` → recusa;
- dentro do valor de `-vf`/`-filter_complex`: filtros `movie`, `amovie`, `sendcmd`, `asendcmd`, `zmq`, `azmq`, `lavfi` → recusa; `ass=` e `subtitles=` só com `{inputN}` logo depois; `fontsdir=` só com `{fonts}`.
`fill_placeholders(args, paths: dict[str, Path]) -> list[str]`: em `-i` e no último argumento, o caminho cru; dentro de filtro, `escape_filter_path(caminho)`. Para não duplicar código, **mova** `escape_filter_path` de `render/ffmpeg/segment.py` para `argcheck.py` e faça `segment.py` importá-la de lá (os testes de `segment.py` continuam verdes).
Testes em tabela: aceita `remote_args` de uma cena com legenda (gerado de verdade, T01b passo 3a), de uma cena Ken Burns e de uma vertical com `-filter_complex`; recusa `http://…`, `pipe:1`, `lavfi`, `movie=/etc/passwd`, `ass=/tmp/x.ass`, `-/vf`, saída no meio, `{input9}` não declarado. `fill_placeholders` com um caminho Windows (`C:\\x\\a.ass`) gera `ass=C\\:/x/a.ass`.
**Verifique:** `uv run pytest tests/unit/lambda_render/test_validate.py -q` → verde.

**Passo 3 — *Handler* com dependências injetáveis (arquivo: `infra/lambda-render/handler.py`; ~100 min)**
```python
def handler(event, context, *, downloader=http_get, uploader=http_put, runner=run_ffmpeg, now=time.time):
    ev = Event.model_validate(event)
    validate_ffmpeg_args(ev.args, [i.name for i in ev.inputs])
    workdir = Path(tempfile.mkdtemp(dir="/tmp"))
    # 1) baixa cada input para workdir/<name> (downloader), limite de tamanho
    # 2) fill_placeholders (com {fonts} = FONTS_DIR=/opt/fonts), roda o FFmpeg com timeout (runner)
    # 3) ffprobe -count_frames: frame_count == ev.expect.frame_count, senão erro "render.frame_mismatch"
    # 4) sha256 + tamanho do arquivo; PUT na URL de saída (uploader)
    # 5) devolve {"status": "ok", "frame_count", "sha256", "size_bytes", "duration_ms"} (o callback é do T03b)
    # 6) finally: apaga workdir (o /tmp do Lambda é reaproveitado entre invocações)
```
Binários: `FFMPEG_PATH=/opt/ffmpeg/ffmpeg`, `FFPROBE_PATH=/opt/ffmpeg/ffprobe`. Só `urllib`/`hashlib`/`subprocess` da biblioteca padrão (imagem pequena).
Testes com `downloader`/`uploader`/`runner` falsos e FFmpeg real curto: fluxo feliz devolve `ok`; `frame_count` divergente → erro; falha do FFmpeg limpa o `workdir`; saída maior que o limite (`MAX_OUTPUT_MB=200`) recusada.
**Verifique:** `uv run pytest tests/unit/lambda_render -q` → verde.

**Passo 4 — `Dockerfile` enxuto com o FFmpeg do `ffmpeg.lock` (arquivo: `infra/lambda-render/Dockerfile`; ~50 min)**
```dockerfile
FROM public.ecr.aws/lambda/python:3.12 AS fetch
RUN dnf install -y xz tar gzip && dnf clean all
COPY ffmpeg.lock /tmp/ffmpeg.lock
COPY scripts/fetch-ffmpeg /tmp/fetch-ffmpeg
RUN python /tmp/fetch-ffmpeg --lock /tmp/ffmpeg.lock --dest /tmp/ff --platform linux-x64 \
 && mkdir -p /opt/ffmpeg && cp /tmp/ff/bin/ffmpeg /tmp/ff/bin/ffprobe /opt/ffmpeg/   # confira o caminho real na saída do fetch

FROM public.ecr.aws/lambda/python:3.12
COPY --from=fetch /opt/ffmpeg /opt/ffmpeg
COPY backend/src/autochannel/render/fonts/ /opt/fonts/
COPY infra/lambda-render/contract.py infra/lambda-render/handler.py infra/lambda-render/validate.py ${LAMBDA_TASK_ROOT}/
COPY backend/src/autochannel/render/ffmpeg/argcheck.py ${LAMBDA_TASK_ROOT}/
ENV FFMPEG_PATH=/opt/ffmpeg/ffmpeg FFPROBE_PATH=/opt/ffmpeg/ffprobe FONTS_DIR=/opt/fonts
CMD ["handler.handler"]
```
(Opções reais do `scripts/fetch-ffmpeg`, conferidas em 24/11/2026: `--lock`, `--dest`, `--platform {win32-x64,linux-x64}`, `--force`. A imagem usa o **mesmo** FFmpeg `linux-x64` do `ffmpeg.lock`, ADR-015, e copia **só** `ffmpeg` e `ffprobe`. As fontes vêm de `render/fonts/`, as mesmas do render local, com o `OFL.txt`.) Sem `pydantic`: o `contract.py` usa `dataclasses` para manter a imagem < 400 MB.
**Verifique (local, sem AWS):** `docker build -f infra/lambda-render/Dockerfile -t autochannel-lambda-render .` → conclui; `docker image ls autochannel-lambda-render --format "{{.Size}}"` → abaixo de ~500 MB (limite do Free Tier do ECR); `docker run --rm --entrypoint /opt/ffmpeg/ffmpeg autochannel-lambda-render -version` → primeira linha com `8.1.3` (a versão do `ffmpeg.lock`).
Se falhar: `dnf: command not found` → a imagem base mudou de gerenciador de pacotes (`microdnf`); confira a documentação oficial da imagem.

**Passo 5 — Teste local com o emulador do Lambda (arquivos: `infra/lambda-render/README.md`, `scripts/lambda-local-test.sh`; ~60 min)**
O script sobe o contêiner (`docker run -d -p 9000:8080 …`), serve com `python -m http.server` um clipe de entrada gerado por `ffmpeg -f lavfi` numa pasta temporária (loopback) e um *receptor* `PUT` mínimo (script Python de 15 linhas), e chama:
```bash
curl -s -XPOST "http://localhost:9000/2015-03-31/functions/function/invocations" -d @evento.json
```
Resultado esperado: `{"status": "ok", "frame_count": 90, ...}`. **Nenhuma** credencial AWS no contêiner; o README explica o que o script faz.
**Verifique:** `bash scripts/lambda-local-test.sh` → imprime `status: ok` e `frame_count` igual ao esperado.

**Fechamento:** gate do backend (`uv run pytest tests/unit/lambda_render`) · `# TODO(F6-T03b)` no *handler* para o callback · **não** enviar a imagem ao ECR (isso é F6-T04b, ação do usuário) · marcar `- [x] **F6-T03a**` · commit: `feat(lambda): imagem de render com o FFmpeg do ffmpeg.lock e handler sem acesso ao banco`. Peça revisão ao agente `media-pipeline-expert`.

---

### F6-T03b · Disparo assíncrono, callback HMAC e teto mensal de GB-s
**Branch:** `feat/f6-t03b-lambda-dispatch` · **Tempo:** ~7 h (6 passos) · **Depende de:** F6-T03a, F6-T01b
**Leia antes:** `docs/ARQUITETURA.md` §2.4 (Lambda: "Teto configurável (padrão 5)") e §4.4 itens 8 e 9, `render/backends/` (se existir), `signing.py` do T01b, `usage/budget.py` (F0-T20).
**Resultado observável:** com um cliente Lambda **falso**, o job `render.segment` é despachado, o callback assinado o conclui e o consumo em GB-s é registrado; passando do teto, o job cai para o próximo *backend*.

> O despacho real usa `boto3` (`lambda.invoke`), mas **todo teste usa um cliente falso** (classe `FakeLambdaClient` que grava as chamadas). A primeira invocação real é **Ação do usuário**, na **Etapa final** (depois do `apply` do T04b), e só com a conta dele.

**Passo 1 — Escolha de *backend*, função pura (arquivo: `render/backends/select.py`; ~60 min)**
```python
@dataclass(frozen=True)
class BackendState:
    name: str                 # "inline" | "agent" | "lambda"
    available: bool           # agent online? lambda dentro do teto?
    in_flight: int
    limit: int

def choose_backend(order: list[str], states: dict[str, BackendState]) -> str | None
```
`order` vem de `render.backends` (padrão `["inline"]`; `.env.example`: `RENDER_BACKENDS`). Regra: o **primeiro** da ordem com `available` e `in_flight < limit`; nenhum → `None` (o job espera na fila). Exemplo: `order=["agent","lambda","inline"]`, agente offline, Lambda `in_flight=5/5` → `"inline"`.
Testes em tabela (5 casos, incluindo "nenhum disponível → None").
**Verifique:** `uv run pytest tests/unit/render/test_select_backend.py -q` → verde.

**Passo 2 — Cota mensal de GB-s, função pura (arquivo: `render/backends/gbs.py`; ~50 min)**
```python
def estimate_gb_s(memory_mb: int, est_seconds: float) -> float:
    return memory_mb / 1024 * est_seconds           # 3072 MB x 60 s = 180.0 GB-s

def lambda_allowed(spent_gb_s: float, estimate: float, cap: float) -> bool:
    return spent_gb_s + estimate <= cap
```
`cap` = `render.lambda_monthly_gb_s` (acrescente ao `RenderSettings`; **padrão 300000**, deixando folga sob o *always free* de 400.000 GB-s/mês; confirme o valor atual em <https://aws.amazon.com/lambda/pricing/> e registre a data). A estimativa de segundos vem de `frame_count / 30 × 4` (regra empírica, ajustável, `# TODO` de calibração com dados reais).
Teste: gasto 299.900 + estimativa 180 > 300.000 → `False`; 100.000 + 180 → `True`.
**Verifique:** `uv run pytest tests/unit/render/test_gbs.py -q` → verde.

**Passo 3 — Despachante (arquivo: `render/backends/lambda_backend.py`; ~110 min)**
`LambdaRenderBackend(client, function_name, transfer: TransferStore, memory_mb=3072, max_concurrency=5)`. `dispatch_once(ctx, now) -> bool`: (1) confere teto de GB-s (usa `usage_records` do mês, métrica `lambda_gb_s`, provedor `lambda`) e concorrência (`jobs` com `lease_owner = "lambda:main"` em andamento < 5); (2) **reserva** com `reserve(session, "lambda:main", {Capability.FFMPEG}, now=now, lease_seconds=900, job_types=frozenset({"render.segment"}))` (T01a passo 4a; 900 s é mais que o timeout da função: se ela morrer, o `reap_expired` devolve o job); (3) `prepare_segment` (T01b passo 3a; `None` → cache resolveu, conclua o job e volte), envia os insumos para a área de troca e monta o evento (T03a) com `remote_args(plan)`, **URLs pré-assinadas** e o bloco `callback` (é o mesmo código do lease do agente: extraia `build_remote_io(ctx, plan, job)` para `render/backends/remote_io.py` e use nos dois lugares); (4) `client.invoke(FunctionName=..., InvocationType="Event", Payload=json.dumps(evento))` — **assíncrono** (o job não fica preso esperando); resposta diferente de 202 → `fail_job` retryable. Registra um evento de job "despachado ao Lambda".
**Onde roda:** não é o worker inline que despacha (ele já seria dono do lease). Crie um laço `lambda_dispatcher` iniciado no *lifespan* (como o worker da F0-T15), **só** em `hybrid` e com `"lambda"` em `RENDER_BACKENDS`, que chama `dispatch_once` quando `choose_backend` devolve `"lambda"`. Quando `choose_backend` devolve outro *backend*, o worker inline usa `exclude_types={"render.segment"}` (T01a) e o segmento espera o agente.
Testes com `FakeLambdaClient`: despacha 5 jobs → 5 `invoke` e o 6º **não** é despachado (teto de concorrência); `invoke` devolve 500 → job volta à fila com `run_after`; segmento com cache → nenhum `invoke`; nenhum evento contém credencial AWS (procure `AKIA`, `aws_secret`).
**Verifique:** `uv run pytest tests/integration/render/test_lambda_dispatch.py -q` → verde.

**Passo 4 — Endpoint de callback assinado (arquivo: `api/render/callback.py`; ~90 min)**
`POST /api/v1/render/callback` (`hybrid` apenas; senão 404). **Isenta do token de instância e do login** (acrescente a rota exata a `TOKEN_EXEMPT_PATHS` em `api/security.py` e a `EXEMPT_PATHS` em `api/auth/guard.py`), protegida **só** pelo HMAC com o segredo global `lambda_callback_secret` (lido do ambiente/SSM; nunca do banco em texto). Mesma verificação do T01b (`verify`, janela de 300 s; o `job_id` do corpo entra na assinatura), mais: o job precisa estar `leased` por `lambda:main`. Corpo `{"job_id", "status": "ok"|"error", "frame_count", "sha256", "size_bytes", "output_key", "duration_ms", "message"}`. `ok` → mesmos passos (5) a (8) do `complete` do T01b (confere a chave, baixa, confere `sha256` e quadros, `finalize_segment`, apaga a área de troca) e **registra uso**: `record_usage(provider="lambda", metric="lambda_gb_s", quantity=memory_gb × duration_ms/1000)`; `error` → `fail_job` (retryable). **Idempotente** (callback repetido devolve 200 sem duplicar).
Testes: assinatura errada → 401 e o job continua `leased`; `ok` conclui e grava `lambda_gb_s` (3072 MB × 12 s = 36 GB-s); duplicado → 1 só registro; `status=error` → job volta à fila.
**Verifique:** `uv run pytest tests/integration/api/test_render_callback.py -q` → verde.

**Passo 5 — Fallback e teto na prática (arquivo: `render/backends/lambda_backend.py`; ~60 min)**
Se o teto estourar ou o Lambda falhar 2 vezes **no mesmo segmento**, marque o job para o próximo *backend* da ordem (`payload.excluded_backends += ["lambda"]`) e emita o evento SSE `render.backend_fallback` (a Fila mostra o aviso). Teste: teto estourado → o mesmo job é executado `inline` e o uso do mês **não** sobe.
**Verifique:** `uv run pytest tests/integration/render/test_lambda_fallback.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · tela da Fila (F0-T19): a coluna de *backend* já mostra `lambda:` (confira sem alterar) · `python scripts/check_docs.py` · revisão do `security-auditor` (callback, janela de replay, isolamento por prefixo) · marcar `- [x] **F6-T03b**` · commit: `feat(render): disparo assíncrono no Lambda, callback HMAC e teto mensal de GB-s`.

---

## Divergências (revisão de 24/11/2026, `/detail-phase F6 revisar`)

Conferido contra o código no fim da F2 e com a F3 em andamento (F3-T02 concluída). O que mudou nesta ficha e por quê:

| # | Divergência | Ajuste feito |
|---|---|---|
| 1 | O plano citava `build_segment_command` e `EXEMPT`. Os nomes reais são `build_segment_args` e **duas** listas de isenção por caminho exato (`TOKEN_EXEMPT_PATHS` em `api/security.py`, `EXEMPT_PATHS` em `api/auth/guard.py`) | Tabela de nomes reais no topo; T01a passo 2 usa prefixos explícitos nas duas listas, com teste de que a rota do usuário não ficou isenta |
| 2 | O `reserve` não filtra por tipo: com `ffmpeg`, o agente e o Lambda receberiam `render.assemble`, thumbnails e o Short, que dependem do banco e do disco local; e o worker inline pegaria o segmento antes do agente | T01a passo 4a acrescenta `job_types`/`exclude_types` ao `reserve` |
| 3 | A legenda (`.ass`) e as fontes entram **dentro** da string do filtro (`ass=…:fontsdir=…`), não como `-i`. O contrato antigo (`{inputN}` só como argumento inteiro) recusaria toda cena com legenda ou texto sobreposto | Contrato de argumentos remotos no topo (`{input1}`, `{fonts}`, escape dentro do filtro); `remote_args` no T01b passo 3a; regras do `argcheck` ampliadas no T03a passo 2 (incluindo `-/opção`, `movie=`, `sendcmd`); fontes copiadas para a imagem Lambda |
| 4 | O handler `render.segment` faz preparo, render e gravação num bloco só, e cria `LocalStorage` direto; não havia como reaproveitar o preparo e a finalização no agente e no Lambda | T01b passo 3a extrai `prepare_segment`, `finalize_segment` e `remote_args` sem mudar o comportamento local |
| 5 | O storage principal no `hybrid` não estava decidido (a F6-T02 deixava para o T05, que não decidia). Trocar o storage principal por S3 exigiria mexer em 17 módulos que criam `LocalStorage(...)` e em 16 chamadas síncronas a `local_path` | Decidido conforme a ARQUITETURA §2.4: storage principal **local** (EBS); S3 só como área de troca `render/` e backup. A F6-T02 vira a porta `TransferStore`; o `complete` e o callback **baixam** a saída e fazem o `ingest` local; a regra "finais 7 dias após a publicação" sai do lifecycle |
| 6 | O `segment_hash` não inclui o encoder: segmentos NVENC (local) e `libx264` (remoto) poderiam se misturar | Encoder remoto fixado em `libx264`; no `hybrid` o EC2 também usa `libx264`. Desktop como agente com GPU fica fora do escopo da F6 |
| 7 | `GET /api/v1/system/status` (`StatusOut`) só tem `credentials_need_reconnect` | T01b passo 6 acrescenta `deploy_profile` e regenera `frontend/openapi.json` |
| 8 | O despacho ao Lambda pelo próprio worker inline brigaria pelo lease (o worker já é o dono) | T03b passo 3 usa um laço `lambda_dispatcher` no *lifespan* que reserva como `lambda:main` |
| 9 | `moto` recomenda também `AWS_SECURITY_TOKEN`/`AWS_SESSION_TOKEN` falsos e `mock_aws` ativo antes de criar o cliente | Regra 1 do topo e T02 passo 1 |
| 10 | O critério "`docker image ls` < ~500 MB" do T03a passo 4 mede o tamanho **descomprimido**: a imagem tem 1,24 GB, por causa da base `public.ecr.aws/lambda/python:3.12` e do FFmpeg de 345 MB. O limite do ECR (Free Tier) conta o **comprimido** | Medido em 26/11/2026: ~315 MB comprimidos (`docker save` + gzip, aproximação). Critério passa a ser o comprimido; o critério descomprimido sai |
| 10 | (F6-T03b) O `.dockerignore` da raiz serve ao `docker compose` de desenvolvimento (`backend.Dockerfile` e `frontend.Dockerfile` usam o contexto `.`); uma allowlist ali quebraria o dev | Allowlist só da imagem Lambda em `infra/lambda-render/Dockerfile.dockerignore` (BuildKit lê o `<Dockerfile>.dockerignore`); conferida por simulação das regras, sem `docker build` nesta sessão |
| 11 | (F6-T03b) O handler copia `signing.py` (HMAC) junto com `argcheck.py`, para o callback usar o mesmo código do servidor | `signing.py` entra na imagem; `maximum_retry_attempts = 0` vira requisito da F6-T04b, porque o erro é relançado e o Lambda não pode repetir a invocação |
| 12 | (F6-T03b) Com agente online, a rota é o agente (T01a), antes da ordem de `RENDER_BACKENDS` | `routing.current_route`; sem agente, vale a ordem com vagas e a cota do momento |

**Estimativa:** T01a passa de 1d para ~1d (+40 min), T01b de 1d para ~1,5d (passo 3a). As demais não mudam.
