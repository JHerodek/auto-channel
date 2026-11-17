# F0, Fundação (parte 2): fila, rate limit, worker, SSE, telas base, orçamento e auditoria

> Leia primeiro [README.md](README.md). Tarefas: F0-T13a a F0-T21. Pressupõe a [parte 1](F0-1-base.md) concluída (banco, API, segurança, projetos, segredos, settings).
> Helper usado em todos os testes de integração: fixture `session_factory` em `backend/tests/conftest.py` (engine num arquivo de `tmp_path`, `Base.metadata.create_all` ou `alembic upgrade head`, `dispose()` no fim). Se ainda não existir, crie-a no primeiro passo que precisar.

---

### F0-T13a · Fila: tabela `jobs`, enfileirar, reserva atômica, lease e ceifador
**Branch:** `feat/f0-t13a-job-queue` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T07
**Leia antes:** `docs/ARQUITETURA.md` §4.3, `docs/MODELO-DADOS.md` (`jobs`).
**Resultado observável:** 10 "workers" concorrentes disputam 50 jobs e cada job é reservado **exatamente uma vez**.

**Passo 1 — Relógio e enums (arquivos: `autochannel/clock.py`, `jobs/types.py`; ~20 min)**
```python
# clock.py
from datetime import UTC, datetime
def utcnow() -> datetime: return datetime.now(UTC)
```
```python
# jobs/types.py
class JobStatus(StrEnum):
    QUEUED = "queued"; LEASED = "leased"; SUCCEEDED = "succeeded"
    FAILED = "failed"; DEAD = "dead"; CANCELLED = "cancelled"

class Capability(StrEnum):
    IO = "io"; FFMPEG = "ffmpeg"; GPU = "gpu"
```
(Reaproveite `db.base.utcnow` se já existir; mantenha um só.)
**Verifique:** `uv run mypy` → sem erros.

**Passo 2 — Modelo `Job` e migração (arquivos: `db/models/job.py`; ~60 min)**
Campos de `docs/MODELO-DADOS.md` (`jobs`): `project_id` (nulo; FK com `ondelete="CASCADE"`), `production_id` (nulo, **sem FK** até a F1), `type`, `payload` (`JSON`), `status`, `priority` (menor número = mais urgente; padrão 100), `run_after`, `attempts`, `max_attempts`, `rate_key`, `required_capability`, `lease_owner`, `lease_expires_at`, `progress` (`Numeric(5,4)`), `progress_message`, `idempotency_key` (único, pode ser nulo), `parent_job_id` (FK para o próprio), `result`, `error`, `started_at`, `finished_at`, mais `created_at`/`updated_at`. Índice parcial:
```python
Index("ix_jobs_queue", "required_capability", "priority", "created_at", sqlite_where=text("status = 'queued'"))
```
Migração via `/migration`.
**Verifique:** `alembic upgrade head`, `downgrade -1`, `upgrade head` → sem erro.

**Passo 3 — Enfileirar (arquivo: `jobs/queue.py`; ~50 min)**
```python
async def enqueue(session, type: str, payload: dict, *, project_id=None, priority=100,
                  run_after=None, rate_key=None, required_capability=Capability.IO,
                  idempotency_key=None, max_attempts=3, now: datetime) -> Job:
```
Não faz `commit` (usa a transação de quem chamou: a máquina de estados da F1 enfileira na **mesma** transação). Se `idempotency_key` já existe, devolve o job existente (consulte antes; trate `IntegrityError` numa transação aninhada `async with session.begin_nested():` e consulte de novo).
Testes: enfileirar e dar `rollback` → nenhum job no banco; mesma `idempotency_key` duas vezes → 1 linha, mesmo `id`.
**Verifique:** `uv run pytest tests/integration/jobs -q -k enqueue` → verde.

**Passo 4 — Reserva atômica (arquivo: `jobs/queue.py`; ~90 min)**
```python
async def reserve(session, worker_id: str, capabilities: set[Capability], *, now: datetime,
                  lease_seconds: int = 60) -> Job | None:
    candidate = (
        select(Job.id)
        .where(Job.status == "queued", Job.run_after <= now, Job.required_capability.in_([c.value for c in capabilities]))
        .order_by(Job.priority, Job.created_at)
        .limit(1)
        .scalar_subquery()
    )
    stmt = (
        update(Job).where(Job.id == candidate)
        .values(status="leased", lease_owner=worker_id, lease_expires_at=now + timedelta(seconds=lease_seconds),
                attempts=Job.attempts + 1, started_at=func.coalesce(Job.started_at, now))
        .returning(Job)
    )
    return (await session.execute(stmt)).scalars().first()
```
Para a transação da fila usar `BEGIN IMMEDIATE` (adquire o bloqueio de escrita no início, sem risco de `database is locked` ao promover leitura em escrita), adicione na criação do engine (T07) o gancho padrão do SQLAlchemy para SQLite:
```python
@event.listens_for(engine.sync_engine, "connect")
def _no_autobegin(dbapi_connection, _record): dbapi_connection.isolation_level = None
@event.listens_for(engine.sync_engine, "begin")
def _begin(conn): conn.exec_driver_sql("BEGIN IMMEDIATE")
```
(Confirme esta receita na seção SQLite/aiosqlite do Context7. Como é o motor do produto inteiro, `BEGIN IMMEDIATE` vale para todas as transações; com processo único isso é aceitável e evita corridas. Se os testes de outras tarefas ficarem lentos ou travarem, **pare e pergunte**.)
**Teste de concorrência (obrigatório)** `tests/integration/jobs/test_reserve_concurrency.py`:
```python
async def test_each_job_is_reserved_exactly_once(session_factory):
    # 50 jobs enfileirados; 10 corrotinas, cada uma com SUA sessão, reservam em laço até receber None
    ...
    assert sorted(all_reserved_ids) == sorted(created_ids)   # sem duplicata e sem perda
```
Mais dois casos: job com `run_after` no futuro não é reservado; `priority=0` sai antes de `priority=100`.
**Verifique:** `uv run pytest tests/integration/jobs -q` → verde. Rode o de concorrência 5 vezes (`for i in 1 2 3 4 5; do uv run pytest tests/integration/jobs/test_reserve_concurrency.py -q || break; done`) → as 5 passam.
Se falhar: `database is locked` → confira `busy_timeout` (T07) e o evento `begin`.

**Passo 5 — Concluir, falhar e estender lease (arquivo: `jobs/queue.py`; ~50 min)**
`complete(session, job_id, worker_id, result, *, now)` → `succeeded`, `finished_at`, `progress=1`; `extend_lease(session, job_id, worker_id, *, now, lease_seconds)`; `update_progress(session, job_id, worker_id, progress, message)`. Todas exigem `lease_owner == worker_id`; senão `DomainError("jobs.lease_lost", …, 409)`. (A falha com retry vem na T13b.)
Teste: outro worker tentando `complete` → `lease_lost`.
**Verifique:** testes verdes.

**Passo 6 — Ceifador (arquivo: `jobs/reaper.py`; ~40 min)**
`reap_expired(session, *, now) -> int`: jobs `leased` com `lease_expires_at < now` voltam a `queued` (limpa `lease_owner`/`lease_expires_at`, **mantém** `attempts`); se `attempts >= max_attempts` vão para `dead` com `error={"code": "jobs.lease_expired"}`.
Teste com datas fixas: lease expirado com `attempts=1,max=3` → `queued`; com `attempts=3,max=3` → `dead`; lease válido → intacto.
**Fechamento:** gate do backend · marcar `- [x] **F0-T13a**` · commit: `feat(jobs): fila no SQLite com reserva atômica, lease e ceifador`.

---

### F0-T13b · Retries com backoff e jitter, `dead`, `job_events`
**Branch:** `feat/f0-t13b-job-retries` · **Tempo:** ~3 h (4 passos) · **Depende de:** F0-T13a
**Leia antes:** `docs/ARQUITETURA.md` §4.3 (Retries, Ceifador), `docs/MODELO-DADOS.md` (`job_events`).

**Passo 1 — Política de retry, função pura (arquivo: `jobs/retry.py`; ~45 min)**
```python
@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_seconds: float = 30
    factor: float = 2
    max_seconds: float = 3600

def compute_delay(attempt: int, policy: RetryPolicy, rng: random.Random) -> float:
    ceiling = min(policy.max_seconds, policy.base_seconds * policy.factor ** (attempt - 1))
    return ceiling / 2 + rng.uniform(0, ceiling / 2)      # "equal jitter"
```
Exemplo (base 30, fator 2): tetos das tentativas 1..4 = 30, 60, 120, 240 s; o atraso fica entre metade do teto e o teto. Teste com `random.Random(1)`: `15 <= compute_delay(1, p, rng) <= 30`; `compute_delay(20, p, rng) <= 3600`.
**Verifique:** testes unitários passam.

**Passo 2 — Erros e política por tipo (arquivos: `jobs/errors.py`, `jobs/policies.py`; ~30 min)**
`RetryableError(Exception)` e `PermanentError(Exception)` com atributo `code`. `POLICIES: dict[str, RetryPolicy]` com `get_policy(job_type)` (padrão se não houver). Regra: `PermanentError` (validação, orçamento) → job `failed` sem retry; `RetryableError` e exceções desconhecidas → retry.
**Verifique:** `uv run mypy` verde.

**Passo 3 — `job_events` (arquivos: `db/models/job_event.py`, `jobs/events.py`, migração; ~50 min)**
Campos: `job_id` (FK, cascade), `at`, `level` (`info|warning|error`), `message`, `data` (`JSON`). `record_event(session, job_id, level, message, data=None, *, now)`. Expurgo: `purge_old_events(session, *, now, days=30)`. Registre eventos em `enqueue` (T13a), `reserve`, `complete`, `reap` e nas falhas.
Teste: após `enqueue`+`reserve`+`complete` há 3 eventos na ordem; `purge` apaga o de 31 dias e mantém o de 29.
**Verifique:** testes de eventos passam; migração ida e volta ok.

**Passo 4 — `fail_job` (arquivo: `jobs/queue.py`; ~50 min)**
`fail_job(session, job_id, worker_id, exc, *, now, rng)`: `PermanentError` → `failed`; senão, se `attempts < max_attempts` → `queued` com `run_after = now + delay` e `error` preenchido; senão → `dead`. Grava evento de nível `error`/`warning`.
Teste em tabela: (Permanent, attempts 1) → `failed`; (Retryable, attempts 1/3) → `queued` e `run_after > now`; (Retryable, attempts 3/3) → `dead`.
**Fechamento:** gate do backend · marcar `- [x] **F0-T13b**` · commit: `feat(jobs): retries com backoff e jitter, estado dead e job_events`.

---

### F0-T14 · Rate limiter (token bucket por `rate_key`)
**Branch:** `feat/f0-t14-rate-limiter` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T13a
**Leia antes:** `docs/ARQUITETURA.md` §4.3 (Rate limiting), `docs/MODELO-DADOS.md` (`rate_buckets`).
**Resultado observável:** 11 jobs com a mesma `rate_key` (limite 10 por minuto) → o 11º recebe `run_after` ~6 s à frente **sem** gastar tentativa.

**Passo 1 — Modelo `RateBucket` e migração (arquivo: `db/models/rate_bucket.py`; ~30 min)**
Campos: `rate_key` (PK, texto), `limits` (`JSON`), `tokens_minute` (`Numeric`), `refilled_at`, `day_used`, `day_resets_at`, `penalty_until` (nulo). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Algoritmo puro (arquivo: `jobs/ratelimit.py`; ~90 min)**
```python
@dataclass(frozen=True)
class Limits:
    rpm: int | None = None
    rpd: int | None = None
    concurrency: int | None = None
    reset_tz: str = "America/Los_Angeles"   # o dia do free tier do Gemini vira à meia-noite do Pacífico

@dataclass
class BucketState:
    tokens: float
    refilled_at: datetime
    day_used: int
    day_resets_at: datetime

@dataclass(frozen=True)
class Decision:
    allowed: bool
    wait_seconds: float = 0.0
    reason: str | None = None   # "rpm" | "rpd" | "penalty"

def try_acquire(state: BucketState, limits: Limits, now: datetime) -> Decision: ...  # muta o state se allowed
```
Regras: reabastece `tokens += elapsed/60 * rpm` (teto `rpm`); `allowed` consome 1 ficha e soma 1 em `day_used`; sem ficha → `wait_seconds = (1 - tokens) * 60 / rpm`; `day_used >= rpd` → `reason="rpd"` e `wait_seconds` até `day_resets_at`; passado `day_resets_at`, zera `day_used` e avança a meia-noite no fuso.
Casos de teste (relógio explícito):
- `rpm=10`, bucket cheio em t0: 10 chamadas permitidas; a 11ª → `allowed=False`, `wait_seconds ≈ 6.0`; em t0+6 s → permitida.
- `rpd=3`: a 4ª → `reason="rpd"`; depois de `day_resets_at` → permitida e `day_used == 1`.
- Sem limites (`Limits()`) → sempre permitido.
**Verifique:** `uv run pytest tests/unit/jobs/test_ratelimit.py -q` → verde.

**Passo 3 — Persistência (arquivo: `jobs/ratelimit.py`; ~50 min)**
`class RateLimiter` com `async def acquire(session, rate_key, limits, *, now) -> Decision`: carrega/cria a linha de `rate_buckets`, chama `try_acquire`, grava o estado. Roda **dentro da transação** de quem reserva (a T14 passo 4).
Teste: duas chamadas em sessões diferentes veem o mesmo estado; reabrir o engine (simulando reinício) mantém `day_used`.
**Verifique:** testes de integração passam.

**Passo 4 — Integrar na reserva (arquivo: `jobs/queue.py`; ~90 min)**
Troque a reserva de uma instrução por: (1) `SELECT` até 20 candidatos (mesma ordenação); (2) para cada um: sem `rate_key` → tenta reservar; com `rate_key` → `acquire`; se `allowed`, reserva; senão grava `run_after = now + wait_seconds` (o job continua `queued`) e segue para o próximo; (3) a reserva real é `UPDATE … WHERE id = :id AND status = 'queued' RETURNING` (rowcount 0 = outro worker venceu; tente o próximo). A tentativa (`attempts`) só sobe quando de fato reserva.
`concurrency`: conte os jobs `leased` com a mesma `rate_key` e recuse quando `>= limits.concurrency`.
Teste: `rpm=2` + 3 jobs → 2 reservados, o 3º com `run_after` futuro e `attempts == 0`; `concurrency=1` + 2 jobs → o 2º só é reservado depois do `complete` do 1º. O **teste de concorrência da T13a precisa continuar verde.**
**Verifique:** `uv run pytest tests/integration/jobs -q` → tudo verde.

**Passo 5 — Backoff adaptativo em 429 (arquivo: `jobs/ratelimit.py`; ~40 min)**
`on_rate_limited(session, rate_key, retry_after_seconds, *, now)`: grava `penalty_until = now + retry_after` e reduz o `rpm` efetivo à metade por 10 min (guarde `limits_effective` no JSON ou recompute a partir de `penalty_until`). Durante a penalidade `try_acquire` devolve `reason="penalty"` com a espera restante.
Teste: após `on_rate_limited(..., 30)`, `acquire` em `now+10 s` → `penalty`, espera ≈ 20 s.
**Verifique:** teste passa.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F0-T14**` · commit: `feat(jobs): rate limiter por token bucket com RPD persistido e backoff em 429`.

---

### F0-T15 · Runtime do worker + agendador no processo da API
**Branch:** `feat/f0-t15-worker-runtime` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T13b, F0-T14
**Leia antes:** `docs/ARQUITETURA.md` §4.5. Context7: APScheduler (`AsyncIOScheduler`, versão 3.x).
**Resultado observável:** com a API de pé, `POST /api/v1/system/test-job` cria um job que o worker executa e conclui.

**Passo 1 — Registro de handlers e contexto (arquivo: `jobs/registry.py`; ~40 min)**
```python
class JobHandler(Protocol):
    async def __call__(self, ctx: "JobContext", payload: dict[str, Any]) -> dict[str, Any] | None: ...

HANDLERS: dict[str, JobHandler] = {}
def job_handler(job_type: str):   # decorador
    ...
@dataclass
class JobContext:
    job: Job
    session_factory: async_sessionmaker[AsyncSession]
    async def progress(self, value: float, message: str | None = None) -> None: ...
```
Handlers de teste (só carregados quando `deploy_profile == "dev"` ou nos testes): `test.echo` (devolve o payload) e `test.sleep` (dorme `payload["seconds"]`, reportando progresso).
**Verifique:** teste unitário: registrar dois handlers com o mesmo tipo → erro claro.

**Passo 2 — Loop do worker (arquivo: `jobs/worker.py`; ~120 min)**
```python
class Worker:
    def __init__(self, session_factory, *, worker_id="inline:main",
                 capabilities=frozenset({Capability.IO, Capability.FFMPEG}), concurrency=2,
                 poll_seconds=1.0, lease_seconds=60): ...
    async def run(self) -> None: ...          # laço até stop()
    async def stop(self, *, grace_seconds: float = 30) -> None: ...
```
Por iteração: se há slot livre, `reserve`; se achou, cria uma `asyncio.Task` que (a) executa o handler com `asyncio.timeout(...)`, (b) roda uma tarefa de *heartbeat* que chama `extend_lease` a cada `lease_seconds/3`, (c) em sucesso chama `complete`, em exceção chama `fail_job` (classificando `PermanentError`/`RetryableError`). Sem job → `await asyncio.sleep(poll_seconds)`. Use `worker_id` com prefixo do backend (`inline:`), que a Fila (T19) usa para mostrar o backend. Sessões curtas: abra uma `async with session_factory()` por operação, nunca uma sessão para a vida inteira.
**Verifique:** teste de integração: enfileirar 3 `test.echo`, `Worker.run()` numa task, esperar (com `asyncio.wait_for` e laço de consulta, máx. 5 s) até `succeeded`, `stop()` → 3 jobs `succeeded`, nenhum `leased`.

**Passo 3 — Parada graciosa (arquivo: `jobs/worker.py`; ~50 min)**
`stop()`: para de reservar, espera as tarefas em andamento até `grace_seconds`; as que não terminarem têm o lease liberado (`status=queued`, `lease_owner=NULL`, e **devolve a tentativa**: `attempts - 1`). Teste: `test.sleep` de 10 s + `stop(grace_seconds=0.2)` → o job volta a `queued` com `attempts == 0`.
**Verifique:** teste passa.

**Passo 4 — Agendador (arquivos: `scheduler/runner.py`; ~50 min)**
```bash
uv add "apscheduler>=3.10,<4"
```
```python
def build_scheduler(session_factory) -> AsyncIOScheduler:
    sched = AsyncIOScheduler(timezone="UTC")
    sched.add_job(run_reaper, "interval", seconds=30, args=[session_factory], id="reaper", coalesce=True, max_instances=1)
    sched.add_job(run_purge, "cron", hour=3, args=[session_factory], id="purge_job_events")
    return sched
```
Teste: `run_reaper` chamado diretamente com um lease expirado → job volta a `queued` (não teste o agendamento do APScheduler).
**Verifique:** teste passa.

**Passo 5 — Lifespan da API (arquivo: `api/main.py`; ~50 min)**
No `create_app`, `lifespan` assíncrono: cria engine/session factory (guardados em `app.state`), inicia o `Worker` e o agendador, e ao sair chama `worker.stop()` e `scheduler.shutdown(wait=False)` e `engine.dispose()`. Variável `AUTOCHANNEL_RUN_WORKER` (padrão `1`; os testes de API definem `0`). Fornecer `SessionDep` (dependência) a partir de `app.state`.
**Verifique:** `uv run pytest -q` → toda a suíte existente continua verde com `AUTOCHANNEL_RUN_WORKER=0` no `conftest.py`.

**Passo 6 — Job de teste pela API (arquivo: `api/v1/system.py`; ~40 min)**
`POST /api/v1/system/test-job` (**só em `deploy_profile == "dev"`**; senão 404): corpo `{"count": 3, "seconds": 2}`; enfileira `count` jobs `test.sleep` com `rate_key="test:demo"` e cria o limite `rpm=2` para essa chave no primeiro uso; responde `202 {"job_ids": [...]}`. É o jogo de demonstração do critério de aceite da F0 (a UI da Fila o dispara na T19).
Teste de API: `count=3` → 202 com 3 ids; fora de `dev` → 404.
**Fechamento:** gate do backend · marcar `- [x] **F0-T15**` · commit: `feat(jobs): runtime do worker e agendador no processo da API`.

---

### F0-T16 · `EventBus` em memória + SSE
**Branch:** `feat/f0-t16-sse` · **Tempo:** ~4 h (5 passos) · **Depende de:** F0-T09, F0-T15
**Leia antes:** `docs/ARQUITETURA.md` §4.3 (Eventos), `.claude/rules/api-conventions.md` (SSE).

**Passo 1 — `EventBus` (arquivo: `api/events.py`; ~50 min)**
```python
class Event(BaseModel):
    id: int
    type: str                  # "job.updated", "production.updated"...
    project_id: UUID | None
    data: dict[str, Any]
    at: datetime

class EventBus:
    def publish(self, type: str, data: dict, project_id: UUID | None = None) -> None: ...   # não bloqueia
    def subscribe(self, project_id: UUID | None = None) -> "Subscription": ...
```
Cada assinante tem uma `asyncio.Queue(maxsize=100)`; se encher, descarta o evento **mais antigo**. O barramento mantém um *ring buffer* dos últimos 200 eventos (para `Last-Event-ID`). `project_id=None` na assinatura recebe tudo; com valor, recebe os do projeto e os sem projeto.
Testes: publicar 3 e receber 3 na ordem; filtro por projeto; fila cheia descarta o mais antigo; `unsubscribe` remove o assinante.
**Verifique:** `uv run pytest tests/unit/api/test_events.py -q` → verde.

**Passo 2 — Endpoint SSE (arquivo: `api/v1/events.py`; ~70 min)**
`GET /api/v1/events?project_id=…` → `StreamingResponse(media_type="text/event-stream")`, cabeçalhos `Cache-Control: no-cache` e `X-Accel-Buffering: no`. Formato de cada evento:
```
id: 42
event: job.updated
data: {"job_id": "…", "status": "leased", "progress": 0.4}

```
(linha em branco no fim). A cada 15 s sem eventos envie o comentário `: ping`. Respeite `Last-Event-ID` (reenvia do buffer o que for maior). Ao desconectar (`CancelledError`), cancele a assinatura.
**Verifique:** teste com `httpx.AsyncClient(transport=ASGITransport(app))` e `client.stream("GET", …)`: publica um evento e lê a linha `event: job.updated`.

**Passo 3 — Worker publica eventos (arquivos: `jobs/worker.py`, `api/main.py`; ~40 min)**
O `Worker` recebe o `EventBus` e publica `job.updated` a cada transição (`leased`, progresso, `succeeded`, `failed`, `dead`, retry) com `{"job_id", "type", "status", "progress", "project_id"}`.
**Verifique:** teste: rodar um `test.echo` com um assinante ligado → recebe ao menos `leased` e `succeeded`.

**Passo 4 — Segurança do SSE (arquivo: `tests/integration/api/test_security.py`; ~30 min)**
Troque a "rota de teste" da T09 pelo endpoint real: `Origin` hostil → 403; sem token → 401; com token e Origin local → 200 `text/event-stream`.
**Verifique:** testes de segurança passam.

**Passo 5 — Desconexão sem vazamento (~20 min)**
Teste: abrir o stream, cancelar a leitura, afirmar `bus.subscriber_count == 0` depois de `await asyncio.sleep(0.1)`.
**Fechamento:** gate do backend · marcar `- [x] **F0-T16**` · commit: `feat(api): EventBus em memória e SSE com validação de Origin e token`.

---

### F0-T17a · Shell da UI: layout, sidebar, projeto, tema, cliente da API
**Branch:** `feat/f0-t17a-ui-shell` · **Tempo:** ~7 h (7 passos) · **Depende de:** F0-T04, F0-T07, F0-T08, F0-T09
**Leia antes:** `docs/FRONTEND.md` §3 a §8, `docs/UI-UX.md` §2 (sitemap) e §3.
**Resultado observável:** a SPA abre com sidebar, seletor de projeto e alternância Claro/Escuro/Sistema, falando com a API (via proxy do Vite) com tipos gerados.

> Nesta tarefa a ficha **acrescenta** `F0-T07` e `F0-T09` às dependências (o tema é salvo no usuário e a API exige token).

**Passo 1 — Backend: `GET/PATCH /api/v1/me` (arquivos: `api/v1/me.py`, teste; ~50 min)**
Devolve e atualiza `name`, `theme` (`light|dark|system`), `locale` do usuário único. Teste: `PATCH {"theme": "dark"}` → `GET` reflete; valor inválido → 422.
**Verifique:** `uv run pytest tests/integration/api -q -k me` → verde (gate do backend no fim do passo).

**Passo 2 — Cliente gerado do OpenAPI (arquivos: `frontend/package.json`, `src/api/client.ts`; ~50 min)**
```bash
cd frontend
pnpm add openapi-fetch openapi-react-query @tanstack/react-query
pnpm add -D openapi-typescript
```
Scripts: `"gen:api": "cd ../backend && uv run python -m autochannel.api.export_openapi ../frontend/openapi.json && cd ../frontend && openapi-typescript openapi.json -o src/api/schema.d.ts"`. `src/api/client.ts`:
```ts
import createFetchClient from "openapi-fetch";
import createClient from "openapi-react-query";
import type { paths } from "./schema";

const fetchClient = createFetchClient<paths>({ baseUrl: "", credentials: "include" });
export const api = createClient(fetchClient);
```
Justificativa para o PR: pacotes pequenos, MIT, tipos e hooks do TanStack Query gerados do contrato (`docs/FRONTEND.md` §8).
**Verifique:** `pnpm gen:api` → cria `openapi.json` e `src/api/schema.d.ts`; `pnpm typecheck` verde. Não edite o `schema.d.ts`.

**Passo 3 — Providers, rotas e tema (arquivos: `src/app/providers.tsx`, `src/app/router.tsx`, `src/app/theme.tsx`, `index.html`; ~80 min)**
`QueryClientProvider` + `RouterProvider` (`createBrowserRouter`). Rotas do sitemap da UI-UX §2 como **placeholders** (`<EmptyState title="Em breve" />`): `/`, `/projects`, `/projects/new`, `/p/:slug/dashboard`, `/p/:slug/pipeline`, `/queue`, `/settings/*`. Tema: `ThemeProvider` com `mode: "light" | "dark" | "system"`, aplica a classe `dark` em `<html>` e escuta `prefers-color-scheme`. Script **inline** no `index.html` (antes do React) para evitar o *flash*:
```html
<script>
  try {
    var m = localStorage.getItem("ac-theme") || "system";
    var dark = m === "dark" || (m === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", dark);
  } catch (e) {}
</script>
```
O `localStorage` aqui é só **dica de cache** para o *flash*; a fonte da verdade é `PATCH /api/v1/me` (passo 1). Documente isso num comentário.
**Verifique:** alternar o tema no app não recarrega a página; recarregar mantém o tema sem *flash* visível.

**Passo 4 — Layout: sidebar e topbar (arquivos: `src/app/Layout.tsx`, `Sidebar.tsx`, `Topbar.tsx`; ~90 min)**
Grade de `docs/FRONTEND.md` §6: ≥1280 px sidebar expandida; 768–1279 px só ícones; <768 px barra inferior com 5 itens. Itens iniciais: Esteira, Ideias, Calendário, Fila, Configurações. Topbar: seletor de projeto (passo 5), botão de tema (`☀/☾`, três opções) e botões `?` e `⏻` **desabilitados com `title`** ("Disponível em breve") até as T26 e T27. Todos os textos vêm de `src/locales/pt-BR.json` via `t()`. Elementos interativos nativos, foco visível, `aria-label` nos ícones.
**Verifique:** `pnpm dev` e redimensione a janela nos 3 pontos de quebra; `pnpm lint` sem avisos de a11y.

**Passo 5 — Seletor de projeto e tela de token de dev (arquivos: `src/features/projects/ProjectSwitcher.tsx`, `src/app/DevTokenGate.tsx`; ~70 min)**
`ProjectSwitcher` usa `api.useQuery("get", "/api/v1/projects")`; o projeto escolhido vem da URL (`/p/:slug/…`); ao trocar, navega preservando a seção. Aplica `--accent` do projeto (`accent_color`) em `document.documentElement.style`. `DevTokenGate` (só quando `import.meta.env.DEV`): se qualquer chamada devolver 401 `security.missing_token`, mostra um campo "Cole o token impresso no log do backend", chama `POST /api/v1/session/bootstrap` e recarrega.
**Verifique:** com o compose de pé, abrir `http://127.0.0.1:5173`, colar o token do `docker compose logs app` → a lista de projetos carrega.

**Passo 6 — Componentes compartilhados mínimos (arquivos: `src/components/EmptyState.tsx`, `StatusBadge.tsx`; ~40 min)**
`EmptyState` (texto + **uma** ação) e `StatusBadge` (cor por estado **mais** ícone e texto; nunca só cor). Testes com Testing Library e `jest-axe` (`pnpm add -D jest-axe @types/jest-axe`).
**Verifique:** `pnpm test` → verde.

**Passo 7 — Testes do shell e fechamento (arquivos: `*.test.tsx`; ~50 min)**
Testes: (a) alternar o tema aplica/remove `dark` em `document.documentElement` e chama `PATCH /api/v1/me` (mock do `fetch`); (b) a sidebar navega entre rotas; (c) sem a11y violations (`axe`).
**Fechamento:** gates do backend e do frontend · `pnpm gen:api` sem diferença no `git status` · atualizar `docs/FRONTEND.md` §3 para listar `src/api/` · atualizar a linha da tarefa no plano (dependências: F0-T04, F0-T07, F0-T08, F0-T09) · marcar `- [x] **F0-T17a**` · commit: `feat(frontend): shell da UI, tema, seletor de projeto e cliente OpenAPI`. Peça revisão ao agente `ui-reviewer`.

---

### F0-T17b · Onboarding (sem login)
**Branch:** `feat/f0-t17b-onboarding` · **Tempo:** ~5 h (5 passos) · **Depende de:** F0-T17a, F0-T10, F0-T11
**Leia antes:** `docs/UI-UX.md` (fluxo de onboarding), `docs/FRONTEND.md` §9.
**Resultado observável:** num banco novo, abrir o app leva ao assistente de 3 passos; ao final há uma credencial Gemini (com `last4`), a voz padrão e o primeiro projeto.

**Passo 1 — Backend: estado do onboarding (arquivo: `api/v1/system.py`; ~30 min)**
`GET /api/v1/system/onboarding` → `{"has_gemini_key": bool, "project_count": int, "completed": bool}` (`completed = has_gemini_key and project_count > 0`). Teste com banco vazio → `completed=false`.
**Verifique:** teste passa.

**Passo 2 — Casca do assistente (arquivos: `src/features/onboarding/OnboardingPage.tsx`, `Stepper.tsx`; ~60 min)**
Rota `/onboarding`, passos "Chave do Gemini" → "Voz" → "Primeiro projeto", com `Stepper` acessível (`aria-current="step"`). Guarda de rota: se `completed` for falso, qualquer rota redireciona para `/onboarding`; se verdadeiro, `/onboarding` redireciona para `/`.
**Verifique:** teste de componente: com `completed=false` o app mostra o passo 1.

**Passo 3 — Passo "Chave do Gemini" (arquivo: `StepGemini.tsx`; ~60 min)**
Campo `type="password"` (`autoComplete="off"`), botão "Salvar" → `POST /api/v1/credentials` `{provider:"gemini", kind:"api_key", label:"Principal", secret}`. Depois de salvar, **limpe o estado** do campo e mostre `••••last4`. Link "Como obter a chave" (`rel="noopener noreferrer"`). Sem teste de conexão ainda (`// TODO(F1-T01): testar a chave com o adaptador`).
**Verifique:** teste: digitar a chave de teste e salvar → o campo some e aparece `••••0000`; o valor não fica em nenhum texto do DOM.

**Passo 4 — Passo "Voz" (arquivo: `StepVoice.tsx`; ~40 min)**
Escolha `Edge-TTS (padrão)` ou `Piper (local)`; salva em `PUT /api/v1/settings/voice` `{"provider": "edge"}`. Texto explicando que o Piper baixa a voz sob demanda depois.
**Verifique:** teste: escolher Piper envia `{"provider":"piper"}`.

**Passo 5 — Passo "Primeiro projeto" e fechamento (arquivo: `StepProject.tsx`; ~70 min)**
Formulário (`react-hook-form` + `zod`: `pnpm add react-hook-form zod @hookform/resolvers`): nome, nicho, idioma (`pt-BR`), fuso (`America/Sao_Paulo`); mostra o `slug` derivado. `POST /api/v1/projects`; ao concluir, redireciona para `/p/<slug>/pipeline`. Erros `problem+json` aparecem com o `title` (nunca o `detail` bruto).
**Fechamento:** gate do frontend e do backend · `# TODO(F0-T27)` do capítulo do manual · marcar `- [x] **F0-T17b**` · commit: `feat(onboarding): assistente de primeiro uso (chave, voz, projeto)`.

---

### F0-T18a · Configurações globais (telas por namespace e campos secretos)
**Branch:** `feat/f0-t18a-settings-ui` · **Tempo:** ~6 h (5 passos) · **Depende de:** F0-T11, F0-T12, F0-T17a
**Leia antes:** `docs/FRONTEND.md` §7 (`SecretField`), `docs/UI-UX.md` §2 (`/settings/*`).

**Passo 1 — `SecretField` (arquivos: `src/components/SecretField.tsx`, teste; ~70 min)**
Props: `{ label, last4?: string, onReplace(value: string): Promise<void>, onTest?(): Promise<void> }`. Estados: sem segredo (mostra "Não configurado" + campo), com segredo (`••••{last4}` + botões **Substituir** e **Testar conexão**). O campo é `type="password"`; depois de `onReplace`, limpa. **Nunca** recebe o valor do servidor. Teste de a11y (`axe`) + "valor digitado não permanece no DOM depois de salvar".
**Verifique:** `pnpm test -- SecretField` → verde.

**Passo 2 — Backend: teste de credencial (arquivo: `api/credentials/router.py`; ~40 min)**
`POST /api/v1/credentials/{id}/test` → consulta um registro `TESTERS: dict[str, CredentialTester]` (vazio por enquanto) e devolve `{"status": "unsupported"}` se o provedor não tem testador (os adaptadores da F1 registram o deles). Teste: provedor `gemini` → `unsupported`.
**Verifique:** teste de API passa.

**Passo 3 — Tela de provedores e chaves (arquivos: `src/features/settings/ProvidersPage.tsx`; ~70 min)**
Rota `/settings/providers`: uma `SecretField` por provedor global (`gemini`, `openai_compat`, `pexels`), listando via `GET /api/v1/credentials`. "Testar conexão" mostra "Teste disponível quando o provedor for implementado" se `unsupported`.
**Verifique:** teste com `fetch` mockado: lista com 1 credencial → mostra `••••0000`.

**Passo 4 — Telas por namespace (arquivos: `src/features/settings/NamespaceForm.tsx`, páginas `ai`, `voice`, `render`, `storage`; ~110 min)**
Rotas `/settings/models` (namespace `ai`), `/settings/voices` (`voice`), `/settings/render` (`render`), `/settings/storage` (`storage`). Cada página: formulário (`react-hook-form` + `zod`) preenchido com `GET /api/v1/settings/{namespace}?resolved=true`, botão Salvar → `PUT`. Erros 422 (`errors[]`) aparecem junto ao campo. Aviso `aria-live="polite"` "Salvo".
**Verifique:** teste: alterar `temperature` e salvar envia `PUT` com `{"temperature": 0.5}`.

**Passo 5 — Aparência (arquivo: `src/features/settings/AppearancePage.tsx`; ~30 min)**
`/settings/appearance`: o seletor Claro/Escuro/Sistema do tema (reutiliza o `ThemeProvider`).
**Fechamento:** gate do frontend e do backend · `# TODO(F0-T27)` manual · marcar `- [x] **F0-T18a**` · commit: `feat(settings): telas de provedores, modelos, voz, render, storage e aparência`.

---

### F0-T18b · Configurações do projeto (herança e sobrescrita)
**Branch:** `feat/f0-t18b-project-settings` · **Tempo:** ~4 h (4 passos) · **Depende de:** F0-T18a
**Leia antes:** `docs/UI-UX.md` §1 (Herança explícita), `docs/FRONTEND.md` §7 (`InheritedField`).

**Passo 1 — `InheritedField` (arquivos: `src/components/InheritedField.tsx`, teste; ~70 min)**
Props: `{ label, origin: "system"|"global"|"project"|"production", overridden: boolean, onOverride(), onRestore(), children }`. Mostra o selo `Herdado do global` quando `!overridden`, com botão **Sobrescrever**; quando `overridden`, botão **Restaurar herança**. O controle (`children`) fica desabilitado enquanto herdado.
**Verifique:** teste: clicar em Sobrescrever habilita o campo; Restaurar volta a desabilitar.

**Passo 2 — Formulário do projeto (arquivo: `src/features/settings/ProjectNamespaceForm.tsx`; ~90 min)**
Lê `?resolved=true` (valores + `origins`). Um campo está "sobrescrito" se `origins[campo] === "project"`. Estado local `overrides: Record<string, unknown>`; **Sobrescrever** copia o valor atual para `overrides`; **Restaurar** remove a chave. Salvar → `PUT /api/v1/projects/{id}/settings/{namespace}` com **só** `overrides` (a semântica do PUT da T12 substitui a camada inteira).
Exemplo: global `temperature=0.5`; usuário sobrescreve `model="x"` → `PUT` com `{"model": "x"}`; o campo `temperature` continua com o selo "Herdado do global".
**Verifique:** teste do cenário acima.

**Passo 3 — Rotas (arquivo: `src/app/router.tsx`; ~40 min)**
`/p/:slug/settings/general` (dados do projeto: nome, nicho, idioma, fuso, via `PATCH /projects/{id}`), `/p/:slug/settings/voice`, `/ai`, `/video`, `/schedule` usando o formulário do passo 2. Namespaces sem escopo de projeto não aparecem.
**Verifique:** navegar por cada rota sem erro no console.

**Passo 4 — Fechamento (~20 min)**
Gate do frontend · marcar `- [x] **F0-T18b**` · commit: `feat(settings): configurações do projeto com herança e sobrescrita por campo`.

---

### F0-T19 · Tela da Fila
**Branch:** `feat/f0-t19-queue-ui` · **Tempo:** ~6 h (6 passos) · **Depende de:** F0-T16, F0-T17a
**Leia antes:** `docs/UI-UX.md` (`/queue`), `docs/FRONTEND.md` §7 (`DataTable`, `JobProgress`) e §8 (SSE).

**Passo 1 — Backend: listar jobs (arquivo: `api/v1/jobs.py`; ~70 min)**
`GET /api/v1/jobs?status=&type=&capability=&backend=&project_id=&limit=&cursor=` (`Page[JobOut]`, ordenada por `created_at` desc). O `backend` é **derivado** de `lease_owner`: prefixo `inline:`, `agent:` ou `lambda:` (sem coluna nova). `JobOut` traz `id, type, status, priority, attempts, max_attempts, rate_key, required_capability, backend, progress, progress_message, run_after, error, created_at`.
**Verifique:** teste de API: filtrar `status=queued` e `capability=ffmpeg`.

**Passo 2 — Backend: buckets (arquivo: `api/v1/jobs.py`; ~30 min)**
`GET /api/v1/rate-buckets` → `[{"rate_key", "limits", "tokens_available", "day_used", "day_limit", "penalty_until"}]`.
**Verifique:** teste de API passa; `pnpm gen:api` atualiza o cliente.

**Passo 3 — `DataTable` genérica (arquivos: `src/components/DataTable.tsx`, teste; ~90 min)**
Props: `columns`, `rows`, `onSortChange`, `emptyState`. Cabeçalhos clicáveis (botões) com `aria-sort`, linhas densas, `StatusBadge` para status, rolagem horizontal no mobile (vira lista de cartões <768 px).
**Verifique:** teste: clicar no cabeçalho dispara `onSortChange`.

**Passo 4 — Página da Fila (arquivos: `src/features/queue/QueuePage.tsx`, `JobsTable.tsx`, `BucketsPanel.tsx`; ~90 min)**
Filtros por status, capacidade e backend guardados na URL (`?status=…`). Tabela com `JobProgress` (barra + `aria-live="polite"`). Painel de buckets (rpm, uso diário). Botão **"Gerar jobs de teste"** (só quando o backend responde ao `POST /api/v1/system/test-job`) para demonstrar o rate limit.
**Verifique:** teste com dados mockados: filtro `capability=ffmpeg` esconde linhas `io`.

**Passo 5 — Tempo real via SSE (arquivos: `src/hooks/useEventStream.ts`, teste; ~60 min)**
Hook que abre `EventSource("/api/v1/events")`, e a cada `job.updated` chama `queryClient.invalidateQueries({ queryKey: ["get", "/api/v1/jobs"] })` (a chave exata depende do `openapi-react-query`; confira com o devtools). Reconecta sozinho. **Sem polling.** Fecha a conexão ao desmontar.
**Verifique:** teste com `EventSource` falso: emitir `job.updated` → a consulta é invalidada.

**Passo 6 — Fechamento (~20 min)**
Gate do frontend e do backend · teste manual: com o compose de pé, clicar em "Gerar jobs de teste" e ver a tabela e a barra de progresso mudarem **sem recarregar**, com o 3º job esperando o rate limit · `# TODO(F0-T27)` manual · marcar `- [x] **F0-T19**` · commit: `feat(queue): tela da Fila com filtros, buckets e atualização por SSE`.

---

### F0-T20 · `usage_records` + `budgets` com freio automático
**Branch:** `feat/f0-t20-usage-budgets` · **Tempo:** ~5 h (5 passos) · **Depende de:** F0-T10, F0-T13a
**Leia antes:** `docs/MODELO-DADOS.md` (`usage_records`, `budgets`).

**Passo 1 — Modelos e migração (arquivos: `db/models/usage.py`, `db/models/budget.py`; ~60 min)**
Campos exatos do modelo de dados. `budgets`: `UNIQUE(project_id, provider, period)`; como `provider` pode ser nulo, o teto do projeto inteiro é protegido no serviço (passo 3). Ambos herdam `ProjectScopedMixin`. Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Registrar uso e calcular gasto (arquivo: `usage/service.py`; ~60 min)**
`record_usage(session, project_id, provider, metric, quantity, cost_usd, job_id, occurred_on)`; `spent_usd(session, project_id, provider|None, month: date)` soma o mês do `occurred_on`. O gasto **não** é armazenado em `budgets`.
Teste: 3 registros de `veo` (1,00; 2,50; 0,60) em novembro e 1 de outubro → `spent_usd(..., "veo", 2026-11)` = 4,10.
**Verifique:** testes passam.

**Passo 3 — Decisão do freio (arquivo: `usage/budget.py`; ~70 min)**
```python
@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    pct_used: float
    alert: bool
    reason: str | None

async def check_budget(session, project_id, provider, estimated_cost_usd, *, today: date) -> BudgetDecision
```
Regras: considera o teto do `provider` e o do projeto (o mais restritivo vale); `block_paid` bloqueia só operação com custo > 0; `notify_only` sempre permite e marca `alert`. Exemplo: teto 5,00, gasto 4,10, `alert_pct=80`, estimativa 1,00 → `allowed=False` (5,10 > 5,00), `alert=True`, `reason="budget.exceeded"`; estimativa 0,50 → `allowed=True`, `alert=True`; estimativa 0 → sempre `allowed=True`.
**Verifique:** os 3 casos passam.

**Passo 4 — Freio no worker (arquivos: `jobs/context.py`, `jobs/errors.py`; ~50 min)**
`JobContext.require_budget(provider, estimated_cost_usd)` chama `check_budget` e, se bloqueado, levanta `PermanentError(code="budget.exceeded")` (o job vai a `failed`, sem retry). Teste: handler de teste que pede 1,00 com teto estourado → job `failed` com `error.code == "budget.exceeded"`.
**Verifique:** teste de integração passa.

**Passo 5 — API (arquivo: `api/usage/router.py`; ~50 min)**
`GET/PUT /api/v1/projects/{project_id}/budgets` (upsert por `provider`), `GET /api/v1/projects/{project_id}/usage/summary?month=2026-11` → `{"by_provider": [{"provider", "spent_usd", "limit_usd", "pct_used"}], "total_spent_usd": …}`.
**Fechamento:** gate do backend · `# TODO(F0-T21)` · marcar `- [x] **F0-T20**` · commit: `feat(usage): registros de uso, orçamentos e freio automático`.

---

### F0-T21 · `audit_logs`
**Branch:** `feat/f0-t21-audit` · **Tempo:** ~3 h (4 passos) · **Depende de:** F0-T07, F0-T10
**Leia antes:** `docs/MODELO-DADOS.md` (`audit_logs`), `docs/ARQUITETURA.md` §6.

**Passo 1 — Modelo e migração (arquivo: `db/models/audit_log.py`; ~30 min)**
Campos: `actor_type` (`user|system|agent`), `actor_id`, `project_id` (nulo, **sem FK em cascata**: o log da exclusão do projeto precisa sobreviver a ele), `action`, `entity`, `entity_id`, `before` e `after` (`JSON`), `ip`, `at`.
**Verifique:** migração ida e volta.

**Passo 2 — Serviço com redação de segredos (arquivo: `audit/service.py`; ~60 min)**
```python
SENSITIVE = re.compile(r"(secret|token|password|payload|api_?key|dek)", re.I)
def redact(value: Any) -> Any: ...   # recursivo em dict/list; chaves que casam viram "***"
async def record(session, *, actor_type, actor_id, project_id, action, entity, entity_id, before=None, after=None, ip=None, now) -> None
```
Teste: `redact({"label": "x", "secret": "abc", "nested": {"api_key": "k"}})` → `{"label": "x", "secret": "***", "nested": {"api_key": "***"}}`.
**Verifique:** teste unitário passa.

**Passo 3 — Pontos de auditoria (arquivos: serviços/rotas das T10, T11, T12; ~60 min)**
Ações (string): `project.create|update|archive|restore|delete`, `credential.store|replace|delete` (só metadados: provider, label, `last4`), `settings.put|delete`. Troque os `# TODO(F0-T21)` deixados nas tarefas anteriores. Cada operação grava **1** linha na mesma transação.
Teste: para cada ação, executar e afirmar 1 linha de auditoria com `action` certo e, nas credenciais, o texto canário **ausente** de `before`/`after`.
**Verifique:** testes passam.

**Passo 4 — Consulta (arquivo: `api/v1/audit.py`; ~30 min)**
`GET /api/v1/audit-logs?project_id=&action=&limit=&cursor=` (paginada). Teste de filtro por `action`.
**Fechamento:** gate do backend · marcar `- [x] **F0-T21**` · commit: `feat(audit): audit_logs com redação de segredos nas operações sensíveis`.
