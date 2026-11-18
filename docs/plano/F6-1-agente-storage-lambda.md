# F6, Nuvem opcional (parte 1): Render Agent, S3Storage e render por Lambda

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F6-T01a, F6-T01b, F6-T02, F6-T03a, F6-T03b. Pressupõe F0, F1 e F3-T02 (cache por `segment_hash`) concluídas.
> A F6 é **opcional** e é **exceção ao orçamento zero** (`docs/ARQUITETURA.md` §2.4). Nada aqui roda sem o usuário ativar o perfil `hybrid`.
>
> **Regras de segurança desta parte (valem para todas as fichas):**
> 1. **Nunca** chamar a AWS de verdade (nem `aws ...`, nem `boto3` sem *stub*). Testes usam `moto` ou classes falsas; um *fixture* de sessão define `AWS_ACCESS_KEY_ID=testing`, `AWS_SECRET_ACCESS_KEY=testing`, `AWS_DEFAULT_REGION=us-east-1` e **remove** `AWS_PROFILE`, para nenhuma credencial real ser usada por engano.
> 2. Todo segredo (token de agente, chave de assinatura HMAC, segredo de callback) aparece **uma única vez**, é guardado cifrado (F0-T11) e **nunca** vai para log, resposta ou teste (use `"test-secret-0000"`).
> 3. Os endpoints de agente e de callback são a **única** exceção ao token de instância da F0-T09 e têm autenticação própria; cada ficha diz qual rota entra na lista de isentas e como é protegida.
> 4. Peça revisão ao agente `security-auditor` ao fim de T01b, T02 e T03b.
>
> **Nomes reais a conferir com `grep` antes de começar:** `reserve`, `complete`, `fail_job`, `extend_lease` (F0-T13a/b), `Capability` (`io`, `ffmpeg`, `gpu`), `worker_id` com prefixo `inline:` (o prefixo vira o *backend* mostrado na Fila: `inline`, `agent`, `lambda`), `StorageBackend` e `LocalStorage` (F1-T11), `render_segment` e `build_segment_command` (F1-T17a), `segment_hash` (F1-T17a), `record_usage` (F0-T20), `deploy_profile` (F0-T07), `EXEMPT` do middleware (F0-T09), `RenderSettings` (F1-T12).
> **Verificado em 17/11/2026** (Context7): Litestream 0.5.x (`litestream restore -o` e `litestream.yml` com `dbs`/`replica`), OpenTofu (`required_providers` com `hashicorp/aws`). O que for específico da AWS (Lambda em imagem de contêiner, `moto`) a ficha manda **conferir na documentação oficial** antes de usar.

---

### F6-T01a · Protocolo do Render Agent: lease por long-poll e heartbeat
**Branch:** `feat/f6-t01a-agent-lease` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T02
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
**Isenção do token de instância:** acrescente o prefixo `/api/v1/agents/` **somente** para as rotas de máquina (`lease`, `jobs/...`) ao `EXEMPT` da F0-T09 e proteja-as com `get_agent`. As rotas do usuário continuam protegidas pelo token de instância e pela sessão.
Testes: token certo → 200; errado → 401; revogado → 401; `GET /api/v1/agents` **não** contém `token` nem `token_hash` no corpo.
**Verifique:** `uv run pytest tests/integration/api/test_agents_auth.py -q` → verde.

**Passo 3 — Desligar fora do `hybrid` (arquivo: `api/agents/router.py`; ~30 min)**
Dependência `require_hybrid` aplicada a **todas** as rotas `/api/v1/agents/*`: `deploy_profile != "hybrid"` → `404 agents.disabled` (o endpoint "não existe" no desktop e no dev; ARQUITETURA §6).
**Verifique:** teste: com `deploy_profile="dev"` o `POST /api/v1/agents/lease` devolve 404 mesmo com token válido.

**Passo 4 — `POST /api/v1/agents/lease` com long-poll (arquivo: `api/agents/lease.py`; ~100 min)**
Corpo: `{"capabilities": ["ffmpeg"], "slots_free": 1, "version": "0.1.0", "os": "win32", "gpu": null}`. Fluxo: atualiza `last_seen_at`/`version`/`os`/`gpu`; capacidades efetivas = interseção com as cadastradas **e** só `ffmpeg`/`gpu` (agente **nunca** recebe `io`); laço até **25 s**: chama `reserve(session, worker_id=f"agent:{agent.name}", capabilities=..., now=..., lease_seconds=60)`; achou → `200` com o job (`job_id`, `type`, `payload`, `lease_expires_at`, `heartbeat_every_s: 15`); não achou em 25 s → `204`. Espera entre tentativas: `await asyncio.sleep(1.0)` (não bloqueia o *event loop*). `slots_free == 0` → `204` imediato. A reserva respeita o rate limiter e o `BEGIN IMMEDIATE` da F0.
Teste com `FakeClock`/`now` injetado: (a) fila vazia + `timeout_s` reduzido para 0,3 s por parâmetro de teste → 204; (b) job `ffmpeg` na fila → 200 e `lease_owner == "agent:pc-da-sala"`; (c) job `io` na fila → 204 (o agente não pega); (d) dois agentes disputando 1 job → só um recebe.
**Verifique:** `uv run pytest tests/integration/api/test_agents_lease.py -q` → 4 passed.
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
**Resultado observável:** `S3Storage` implementa a mesma porta que `LocalStorage` e gera URLs pré-assinadas; tudo testado com `moto`, sem AWS.

**Passo 1 — Dependências e *guard* de credenciais nos testes (arquivos: `backend/pyproject.toml`, `tests/conftest.py`; ~30 min)**
```bash
cd backend && uv add boto3 && uv add --dev "moto[s3]"
```
No `conftest.py`, *fixture* `autouse` de sessão: `monkeypatch.setenv` das 3 variáveis de teste (regra 1) e `delenv("AWS_PROFILE")`. Teste que **prova** o guard: `os.environ["AWS_ACCESS_KEY_ID"] == "testing"`.
**Verifique:** `uv run pytest tests/unit/test_aws_guard.py -q` → 1 passed.

**Passo 2 — Estender a porta com URLs pré-assinadas (arquivos: `storage/port.py`, `storage/local.py`; ~40 min)**
Acrescente à porta (com implementação trivial no `LocalStorage` que levanta `NotImplementedError("presign só em S3")`):
```python
async def presign_get(self, key: str, *, expires_s: int = 900) -> str: ...
async def presign_put(self, key: str, *, expires_s: int = 900, content_type: str | None = None) -> str: ...
async def head(self, key: str) -> ObjectInfo | None: ...     # size_bytes, sha256 se houver metadado
async def set_tags(self, key: str, tags: dict[str, str]) -> None: ...
```
**Verifique:** `uv run mypy` → sem erros.

**Passo 3 — `S3Storage` (arquivo: `storage/s3.py`; ~120 min)**
`S3Storage(bucket, prefix="", client=None, cache_dir: Path)`; o cliente `boto3` é injetável. `boto3` é **síncrono**: toda chamada vai em `asyncio.to_thread`. Mesma chave do `LocalStorage` (`projects/<project_id>/<kind>/<sha[:2]>/<sha><ext>`), com a mesma validação de chave (sem `..`, sem absoluta). `put_file` usa `upload_file` e grava os **metadados** `sha256` e as **tags** `retention=<asset.retention>` (usadas pelo lifecycle). `local_path(key)` **baixa** para `cache_dir` (se ainda não existe) e devolve o caminho. `presign_get/put` usam `generate_presigned_url("get_object"/"put_object", Params={"Bucket", "Key"}, ExpiresIn=expires_s)`; **limite máximo de 3600 s** (acima → `DomainError("storage.invalid_expiry")`).
Testes com `moto` (`mock_aws`): `put_file` → `exists` verdadeiro e `head` traz o tamanho; `delete` → `exists` falso; chave `../x` → erro; `presign_get` devolve URL com `X-Amz-Signature` e `X-Amz-Expires=900`; `expires_s=7200` → erro; `local_path` baixa e o conteúdo bate.
**Verifique:** `uv run pytest tests/unit/storage/test_s3.py -q` → 6 passed. Nenhum teste toca a rede (`grep -rn "amazonaws.com" tests | grep -v moto` → nada).

**Passo 4 — Regras de lifecycle como dado (arquivo: `storage/lifecycle.py`; ~60 min)**
Função pura `lifecycle_rules() -> list[dict]` com as regras da ARQUITETURA §2.4, no formato do `put_bucket_lifecycle_configuration`:

| Regra | Filtro | Ação |
|---|---|---|
| `intermediates-1d` | tag `retention=ephemeral` | expira em 1 dia |
| `published-7d` | tag `published=true` | expira em 7 dias |
| `abort-multipart` | prefixo vazio | aborta *multipart* incompleto após 1 dia |

`S3Storage.mark_published(key)` põe a tag `published=true` (chamado quando a publicação conclui). **O bucket e o lifecycle reais são criados pelo OpenTofu (F6-T04a)**; esta função existe para o OpenTofu e os testes usarem **a mesma definição** (o teste de T04a lê o `.tf` e compara os números). Teste: `moto` aplica `lifecycle_rules()` e `get_bucket_lifecycle_configuration` devolve 3 regras.
**Verifique:** `uv run pytest tests/unit/storage/test_lifecycle.py -q` → verde.

**Passo 5 — Escolha pela configuração (arquivos: `storage/registry.py`, `config.py`; ~40 min)**
`STORAGE_BACKEND=local|s3` (já no `.env.example`) escolhe a implementação; `s3` exige `S3_BUCKET` e região (senão `DomainError("storage.s3_not_configured")` no *startup*). Nunca `if backend ==` fora do registro. Em `hybrid`, `s3` é o padrão para insumos/saídas de agentes e Lambda; o storage principal pode continuar local no EBS (decisão no T05).
**Verifique:** teste: `STORAGE_BACKEND=s3` sem bucket → erro claro.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · revisão do `security-auditor` (chaves de objeto, expiração) · marcar `- [x] **F6-T02**` · commit: `feat(storage): S3Storage com URLs pré-assinadas e regras de lifecycle`.

---

### F6-T01b · Render Agent: `complete`/`fail` assinados, URLs pré-assinadas, tela de agentes e cliente
**Branch:** `feat/f6-t01b-agent-complete` · **Tempo:** ~7 h (7 passos) · **Depende de:** F6-T01a, F6-T02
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

**Passo 3 — URLs pré-assinadas no lease (arquivo: `api/agents/lease.py`; ~70 min)**
O payload de `render.segment` ganha a seção `io` montada pelo orquestrador (ver T03a/b para o formato): `{"inputs": [{"name": "input0", "key": "..."}], "output": {"key": "..."}}`. No `lease`, troque cada chave por **URL pré-assinada**: `presign_get(key)` para entradas e `presign_put(key)` para a saída (`expires_s=900`). **O agente nunca recebe credencial AWS.** O lease sai assim:
```json
{"job_id": "…", "type": "render.segment", "heartbeat_every_s": 15,
 "args": ["-y", "-ss", "0", "-i", "{input0}", "…", "{output}"],
 "inputs": [{"name": "input0", "url": "https://…"}],
 "output": {"url": "https://…", "key": "projects/…/segment/ab/abcd.mp4"},
 "expect": {"frame_count": 102, "segment_hash": "abcd…"}}
```
Teste com `moto`: o lease devolve URLs com `X-Amz-Signature`; a chave da saída fica **dentro** do prefixo do projeto do job (isolamento).
**Verifique:** `uv run pytest tests/integration/api/test_agents_lease_urls.py -q` → verde.

**Passo 4 — `complete` e `fail` assinados (arquivo: `api/agents/jobs.py`; ~100 min)**
`POST /api/v1/agents/jobs/{job_id}/complete` — corpo `{"segment_hash", "frame_count", "sha256", "size_bytes", "output_key"}`. Ordem das checagens: (1) `get_agent`; (2) `lease_owner` do job é o agente; (3) **assinatura** (`verify`, janela de 300 s) → 401 `agent.bad_signature`; (4) `segment_hash` e `frame_count` iguais ao esperado do job; (5) `storage.head(output_key)` existe e `size_bytes` bate → 422 `agent.output_mismatch`; (6) mesmos passos finais do handler local (`ingest` registrando o *asset* sem baixar o arquivo, gravar `render_segments`, enfileirar `render.assemble` quando todos estiverem prontos) e `complete` do job. **Idempotente**: repetir o mesmo `complete` devolve 200 sem duplicar. `POST …/fail` (`{"code": "ffmpeg_error", "message": "…", "retryable": true}`) assinado igual; chama `fail_job` (`retryable=false` → `PermanentError`).
Para os passos finais do handler, **extraia** uma função `finalize_segment(session, job, result)` do `pipeline/render_segments.py` (F1-T17a) e use-a nos dois caminhos (local e agente); os testes do F1 continuam verdes.
Testes: fluxo feliz; assinatura errada → 401 e o job continua `leased`; `output_key` inexistente → 422; `complete` duplicado → 1 só `render_segments`; `fail` retryable volta à fila com `run_after`.
**Verifique:** `uv run pytest tests/integration/api/test_agents_complete.py tests/integration/pipeline -q` → verde.

**Passo 5 — Cliente do agente (arquivos: `agent/client.py`, `agent/runner.py`; ~100 min)**
`AgentClient(base_url, token, signing_key, http=httpx.AsyncClient)` com `lease()`, `heartbeat()`, `complete()`, `fail()` (assina com `sign`). `AgentRunner.run_once()`: `lease` → baixa as `inputs` (por URL, em `tmp`) → substitui `{inputN}`/`{output}` nos `args` → roda o FFmpeg local via `render/ffmpeg/run.py` (F1-T12), com heartbeat a cada 15 s → confere `frame_count` com ffprobe (`render_segment`) → `PUT` da saída na URL → `complete`. Erros → `fail` com `retryable` conforme o tipo. **Validação de `args`**: só aceita placeholders `{inputN}`/`{output}` como caminhos de entrada/saída e recusa argumento que comece com `http`, `ftp`, `tcp`, `pipe:` ou contenha `lavfi` (o servidor é confiável, mas o agente roda no PC do usuário).
Teste com servidor falso (`httpx.MockTransport`) e FFmpeg real curto (clipe de 1 s): `run_once()` termina com `complete` assinado; argumento `-i http://evil/x` → recusado antes de executar.
**Verifique:** `uv run pytest tests/integration/agent/test_runner.py -q` → verde.

**Passo 6 — Tela de agentes (arquivos: `frontend/src/features/queue/AgentsPanel.tsx`, `CreateAgentDialog.tsx`; ~90 min)**
Painel na rota `/queue` (aba **Agentes**; só aparece com `deploy_profile` = `hybrid`, via `GET /api/v1/system/status`): tabela (nome, SO, GPU, versão, slots, `StatusBadge` online/offline/revogado **com texto**, visto há…), botão **Novo agente** que mostra o **token e a chave de assinatura uma única vez** (cópia e caixa "Já guardei" obrigatória, como o código de recuperação da F0-T26), **Revogar** (`ConfirmDialog`). Atualiza por SSE.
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
Modelo Pydantic do evento de entrada (mesmo formato do lease do T01b, mais o callback):
```json
{"job_id": "…", "args": ["-y", "-ss", "0", "-i", "{input0}", "…", "{output}"],
 "inputs": [{"name": "input0", "url": "https://…"}],
 "output": {"url": "https://…", "key": "projects/…/segment/ab/abcd.mp4"},
 "expect": {"frame_count": 102, "segment_hash": "abcd…"},
 "callback": {"url": "https://painel.exemplo.com/api/v1/render/callback", "secret_param": "/auto-channel/lambda-callback-secret"}}
```
Arquivo **sem dependências** do pacote `autochannel` (a imagem não leva o backend). Teste: evento válido carrega; sem `output` → erro de validação.
**Verifique:** `uv run pytest tests/unit/lambda_render/test_contract.py -q` → verde (o teste adiciona `infra/lambda-render` ao `sys.path` por *fixture*).

**Passo 2 — Validação dos argumentos (arquivo: `infra/lambda-render/validate.py`; ~50 min)**
`validate_args(args, input_names)`: aceita só os placeholders `{input0}`… e `{output}`; recusa protocolos de rede, `pipe:`, `lavfi` e `-filter_script`; garante que `{output}` aparece **uma vez** e é o último argumento. A **mesma regra** vale para o cliente do agente (T01b passo 5). Para ter **uma só implementação**, escreva-a em `backend/src/autochannel/render/ffmpeg/argcheck.py` (sem importar nada do resto do pacote) e faça: o `agent/runner.py` importá-la normalmente, e a imagem Lambda copiar esse **único arquivo** no `Dockerfile` (passo 4). O `validate.py` de `infra/lambda-render/` vira só um *re-export* fino (`from argcheck import validate_ffmpeg_args`), com um teste que importa pelos dois caminhos. Testes em tabela: aceita o exemplo acima; recusa `http://…`, `pipe:1`, `lavfi`, saída no meio.
**Verifique:** `uv run pytest tests/unit/lambda_render/test_validate.py -q` → verde.

**Passo 3 — *Handler* com dependências injetáveis (arquivo: `infra/lambda-render/handler.py`; ~100 min)**
```python
def handler(event, context, *, downloader=http_get, uploader=http_put, runner=run_ffmpeg, now=time.time):
    ev = Event.model_validate(event)
    validate_args(ev.args, [i.name for i in ev.inputs])
    workdir = Path(tempfile.mkdtemp(dir="/tmp"))
    # 1) baixa cada input para workdir/<name> (downloader), limite de tamanho
    # 2) substitui os placeholders, roda o FFmpeg com timeout (runner)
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
RUN python /tmp/fetch-ffmpeg --lock /tmp/ffmpeg.lock --dest /tmp/ff \
 && mkdir -p /opt/ffmpeg && cp /tmp/ff/bin/ffmpeg /tmp/ff/bin/ffprobe /opt/ffmpeg/   # confira o caminho real na saída do fetch

FROM public.ecr.aws/lambda/python:3.12
COPY --from=fetch /opt/ffmpeg /opt/ffmpeg
COPY infra/lambda-render/contract.py infra/lambda-render/handler.py ${LAMBDA_TASK_ROOT}/
COPY backend/src/autochannel/render/ffmpeg/argcheck.py ${LAMBDA_TASK_ROOT}/
ENV FFMPEG_PATH=/opt/ffmpeg/ffmpeg FFPROBE_PATH=/opt/ffmpeg/ffprobe
CMD ["handler.handler"]
```
(Confira as opções reais de `scripts/fetch-ffmpeg --help`; a imagem usa o **mesmo** FFmpeg `linux-x64` do `ffmpeg.lock`, ADR-015. Copia **só** `ffmpeg` e `ffprobe`.) Inclua `pydantic` por `pip install --no-cache-dir pydantic` **só se** o `contract.py` o usar (prefira `dataclasses` para manter a imagem < 400 MB).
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
`LambdaRenderBackend(client, function_name, storage, memory_mb=3072, max_concurrency=5)`. `dispatch(session, job)`: (1) confere teto de GB-s (usa `usage_records` do mês, métrica `lambda_gb_s`, provedor `lambda`) e concorrência (`jobs` com `lease_owner = "lambda:main"` em andamento < 5); (2) **reserva o job** com `lease_owner="lambda:main"` e `lease_seconds=900` (mais que o timeout da função; se a função morrer, o ceifador devolve o job); (3) monta o evento (T03a) com **URLs pré-assinadas** (`presign_get`/`presign_put`) e o bloco `callback`; (4) `client.invoke(FunctionName=..., InvocationType="Event", Payload=json.dumps(evento))` — **assíncrono** (o job não fica preso esperando); resposta diferente de 202 → `RetryableError`. Registra um evento de job "despachado ao Lambda". Integre ao *runtime* do worker (F0-T15): para `render.segment`, o worker consulta `choose_backend` antes de executar localmente.
Testes com `FakeLambdaClient`: despacha 5 jobs → 5 `invoke` e o 6º **não** é despachado (teto de concorrência); `invoke` devolve 500 → job volta à fila com `run_after`; nenhum evento contém credencial AWS (procure `AKIA`, `aws_secret`).
**Verifique:** `uv run pytest tests/integration/render/test_lambda_dispatch.py -q` → verde.

**Passo 4 — Endpoint de callback assinado (arquivo: `api/render/callback.py`; ~90 min)**
`POST /api/v1/render/callback` (`hybrid` apenas; senão 404). **Isenta do token de instância** (acrescente a rota ao `EXEMPT` da F0-T09), protegida **só** pelo HMAC com o segredo global `lambda_callback_secret` (lido do ambiente/SSM; nunca do banco em texto). Mesma verificação do T01b (`verify`, janela de 300 s; o `job_id` do corpo entra na assinatura), mais: o job precisa estar `leased` por `lambda:main`. Corpo `{"job_id", "status": "ok"|"error", "frame_count", "sha256", "size_bytes", "output_key", "duration_ms", "message"}`. `ok` → mesmos passos de `complete` do T01b (`finalize_segment`) e **registra uso**: `record_usage(provider="lambda", metric="lambda_gb_s", quantity=memory_gb × duration_ms/1000)`; `error` → `fail_job` (retryable). **Idempotente** (callback repetido devolve 200 sem duplicar).
Testes: assinatura errada → 401 e o job continua `leased`; `ok` conclui e grava `lambda_gb_s` (3072 MB × 12 s = 36 GB-s); duplicado → 1 só registro; `status=error` → job volta à fila.
**Verifique:** `uv run pytest tests/integration/api/test_render_callback.py -q` → verde.

**Passo 5 — Fallback e teto na prática (arquivo: `render/backends/lambda_backend.py`; ~60 min)**
Se o teto estourar ou o Lambda falhar 2 vezes **no mesmo segmento**, marque o job para o próximo *backend* da ordem (`payload.excluded_backends += ["lambda"]`) e emita o evento SSE `render.backend_fallback` (a Fila mostra o aviso). Teste: teto estourado → o mesmo job é executado `inline` e o uso do mês **não** sobe.
**Verifique:** `uv run pytest tests/integration/render/test_lambda_fallback.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · tela da Fila (F0-T19): a coluna de *backend* já mostra `lambda:` (confira sem alterar) · `python scripts/check_docs.py` · revisão do `security-auditor` (callback, janela de replay, isolamento por prefixo) · marcar `- [x] **F6-T03b**` · commit: `feat(render): disparo assíncrono no Lambda, callback HMAC e teto mensal de GB-s`.
