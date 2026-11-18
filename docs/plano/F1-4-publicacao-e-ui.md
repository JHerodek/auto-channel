# F1, MVP YouTube (parte 4): SEO, conformidade, YouTube, exportação, Estúdio, Esteira, disco, E2E e manual

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F1-T21 a F1-T32.
> **Regras desta parte:** nunca publicar de verdade (CLAUDE.md "Nunca"); o upload ao YouTube só é exercitado contra `httpx.MockTransport`. O teste real (`@pytest.mark.live`) só roda se o usuário pedir, com a conta dele. Peça revisão ao `platform-compliance` (T21–T24b) e ao `security-auditor` (T23).

---

### F1-T21 · `seo_metadata` + `seo.generate` (YouTube)
**Branch:** `feat/f1-t21-seo` · **Tempo:** ~4 h (5 passos) · **Depende de:** F1-T06
**Leia antes:** `docs/MODELO-DADOS.md` (`seo_metadata`).

**Passo 1 — Modelo e migração (arquivo: `db/models/seo_metadata.py`; ~40 min)**
Campos do modelo; `UNIQUE(production_id, platform, version)`. Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Limites do YouTube, função pura (arquivo: `pipeline/seo_rules.py`; ~60 min)**
`validate_youtube_seo(meta) -> list[str]` (lista de problemas): título ≤ **100** caracteres e não vazio; descrição ≤ **5000 bytes** (UTF-8, não caracteres); tags: soma dos tamanhos (com aspas nas que têm espaço) ≤ **500** caracteres; hashtags até 3 (mais de 15 invalidam todas no YouTube: limite aqui = 3); sem `<` ou `>` no título.
Exemplo: título de 101 caracteres → `["title_too_long"]`; descrição de 2.600 caracteres acentuados que passa de 5000 bytes → `["description_too_long"]`.
**Verifique:** `uv run pytest tests/unit/pipeline/test_seo_rules.py -q` → verde.

**Passo 3 — Capítulos a partir das fronteiras (arquivo: `pipeline/seo_chapters.py`; ~50 min)**
`build_chapters(sections) -> str`: linhas `0:00 Introdução`, `1:32 …` a partir das fronteiras do áudio mestre (início de cada seção). Regras do YouTube: o 1º capítulo em `0:00`, **mínimo 3**, cada um com **≥ 10 s**; se não cumprir, devolve `""` (sem capítulos). Formato `M:SS` (`H:MM:SS` ≥ 1 h).
Exemplo: seções começando em `[0, 45.2, 150.0, 400.9]` → `"0:00 …\n0:45 …\n2:30 …\n6:40 …"`.
**Verifique:** testes: o exemplo; 2 seções → `""`; seção de 6 s → `""`.

**Passo 4 — Job `seo.generate` (arquivo: `pipeline/seo.py`; ~80 min)**
`@job_handler("seo.generate")`: LLM com `seo_youtube` (`SeoOut`: `title`, `description_intro`, `tags`, `hashtags`, `category_hint`); monta a descrição = intro + capítulos + `disclaimer` do roteiro + (atribuições entram no T22) + hashtags; `validate_youtube_seo`: se falhar, **1 nova tentativa** com os problemas; grava `seo_metadata` (`platform="youtube"`, próxima `version`, `language` do projeto, `made_for_kids=False`, `synthetic_content` conforme T22). API `GET/PUT /productions/{id}/seo` (editar cria nova versão).
Teste com `FakeLLMProvider`: título longo na 1ª → corrigido na 2ª; `description` contém os capítulos.
**Verifique:** `uv run pytest tests/integration/pipeline/test_seo.py -q` → verde.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T21**` · commit: `feat(seo): metadados do YouTube com limites, capítulos e geração por IA`.

---

### F1-T22 · Conformidade mínima antes do primeiro upload
**Branch:** `feat/f1-t22-compliance` · **Tempo:** ~5 h (5 passos) · **Depende de:** F1-T13, F1-T21
**Leia antes:** `docs/ARQUITETURA.md` §5.4 (Conformidade), `docs/conformidade/politicas-plataformas.md`. **Verifique as políticas atuais do YouTube** (conteúdo alterado/sintético, crianças) pelo agente `platform-compliance` e registre a data.

**Passo 1 — Relatório de conformidade, função pura (arquivo: `domain/compliance.py`; ~90 min)**
```python
class CheckStatus(StrEnum): OK="ok"; WARN="warn"; FAIL="fail"

@dataclass(frozen=True)
class CheckItem:
    code: str
    status: CheckStatus
    message: str          # pt-BR, diz a causa e a ação

@dataclass(frozen=True)
class ComplianceReport:
    items: list[CheckItem]
    @property
    def blocking(self) -> bool: ...       # algum FAIL
```
Verificações (todas com `code` fixo):

| Código | FAIL quando | WARN quando |
|---|---|---|
| `synthetic_disclosure` | há cena de IA (`ai_image`/`ai_video`) e `synthetic_content` ≠ `True` | voz sintética sem revisão (`extra.synthetic_reviewed` ausente): o usuário decide e marca |
| `made_for_kids` | `extra.kids_reviewed` ausente (o usuário precisa responder "não é para crianças" ou "é") | — |
| `disclaimer` | o nicho exige (pacote de guardrails) e o texto não está na descrição | — |
| `stock_attribution` | há asset com `attribution_required` e falta a linha de crédito na descrição | — |
| `guardrails` | relatório do roteiro atual é `blocking` | relatório `warning` |
| `seo_limits` | `validate_youtube_seo` devolve problemas | — |

Testes em tabela: cada coluna "FAIL quando" gera `FAIL`; um conjunto completo e correto → todos `OK` e `blocking == False`.
**Verifique:** `uv run pytest tests/unit/domain/test_compliance.py -q` → verde.

**Passo 2 — Atribuições na descrição (arquivo: `pipeline/seo.py`; ~45 min)**
`build_attribution_block(assets) -> str`: "Vídeos: <autor> (Pexels)" para cada asset `attribution_required` (sem duplicar autor), ex.: `"Vídeos: Jane Doe, John Roe (Pexels)"`. O `seo.generate` (T21) anexa o bloco antes das hashtags. Teste com 2 assets do mesmo autor → 1 nome.
**Verifique:** teste passa.

**Passo 3 — Integração e bloqueio (arquivos: `domain/production_service.py`, `api/productions/router.py`; ~70 min)**
`GET /productions/{id}/compliance` devolve o relatório calculado na hora. As ações `schedule` e `export` exigem `blocking == False` (`DomainError("compliance.blocking", …, 409)` com `errors[]`). A aprovação final grava no `approvals.snapshot` o relatório e as versões de roteiro/render/thumbnail.
**Verifique:** teste: sem `kids_reviewed` → `schedule` 409; depois de marcar → 204.

**Passo 4 — Marcações do usuário (arquivo: `api/productions/compliance.py`; ~40 min)**
`PUT /productions/{id}/compliance/answers` com `{"synthetic_content": true, "synthetic_reviewed": true, "made_for_kids": false, "kids_reviewed": true}` → grava na versão atual do `seo_metadata` (nova versão). Auditoria.
**Verifique:** teste de API.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · revisão do `platform-compliance` · atualizar `docs/conformidade/politicas-plataformas.md` com a data de verificação · marcar `- [x] **F1-T22**` · commit: `feat(compliance): checagens mínimas antes do primeiro upload com bloqueio`.

---

### F1-T23 · OAuth do YouTube (loopback, PKCE) + `social_accounts`
**Branch:** `feat/f1-t23-youtube-oauth` · **Tempo:** ~7 h (6 passos) · **Depende de:** F0-T11 (a validação com conta real fica para a Etapa final)
**Leia antes:** ADR-013, `docs/ARQUITETURA.md` §5.5 e §6 (OAuth), `docs/guias/conectar-plataformas.md`. Documentação oficial do Google: OAuth 2.0 para apps instalados (loopback). **Peça revisão ao `security-auditor`.**
**Resultado observável:** no dev, "Conectar YouTube" abre o consentimento do Google; o retorno grava a conta (testado com Google simulado).

> **Atenção (segurança):** o retorno do Google chega ao navegador **do sistema**, que **não tem** o cookie do token da instância. Por isso a rota de callback é **isenta do token** (acrescente `/api/v1/oauth/youtube/callback` ao `EXEMPT` da F0-T09) e fica protegida pelo `state` aleatório de uso único + PKCE. Nenhuma outra rota é isentada.

**Passo 1 — Modelo `SocialAccount` e migração (arquivo: `db/models/social_account.py`; ~45 min)**
Campos do modelo (`social_accounts`). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — PKCE e `state` (arquivo: `publishers/youtube/auth.py`; ~70 min)**
```python
def new_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge
```
Armazene `state → {project_id, verifier, redirect_uri, created_at}` em memória do processo com **TTL de 10 min** e **uso único** (consumido no callback). Teste: o `challenge` do exemplo do RFC 7636 (`verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"` → `challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"`); `state` expirado ou reutilizado → `DomainError("oauth.invalid_state", …, 400)`.
**Verifique:** `uv run pytest tests/unit/publishers/youtube/test_pkce.py -q` → verde.

**Passo 3 — URL de autorização (arquivo: `publishers/youtube/auth.py`; ~50 min)**
`build_auth_url(client_id, redirect_uri, state, challenge)` → `https://accounts.google.com/o/oauth2/v2/auth` com `response_type=code`, `code_challenge_method=S256`, `access_type=offline`, `prompt=consent`, `include_granted_scopes=true` e **exatamente** os 4 escopos (`youtube.upload`, `youtube.force-ssl`, `yt-analytics.readonly`, `yt-analytics-monetary.readonly`, como URLs `https://www.googleapis.com/auth/…`). `redirect_uri = http://127.0.0.1:<porta>/api/v1/oauth/youtube/callback`.
**Verifique:** teste confere cada parâmetro e a lista de escopos (igual à do plano).

**Passo 4 — Endpoints e troca do código (arquivo: `api/oauth/youtube.py`; ~110 min)**
`POST /projects/{project_id}/platforms/youtube/connect` → `{"auth_url"}` (usa o cliente OAuth do projeto, se existir credencial `google_oauth_client` de projeto, senão a global). `GET /api/v1/oauth/youtube/callback?code=&state=`: consome o `state`; troca o código em `https://oauth2.googleapis.com/token` (`httpx`, `grant_type=authorization_code`, `code_verifier`); guarda o JSON do token como **credencial** `youtube` (`kind="oauth_token"`, cifrada, `scopes`, `expires_at`); consulta `channels.list?part=snippet&mine=true` e cria/atualiza `social_accounts` (`external_account_id`, `handle`, `display_name`, `status="connected"`, `capabilities={"native_schedule": true, "public_post": false}`); responde uma página HTML simples "Conectado. Pode fechar esta aba." (sem reflexão de parâmetros). Se o usuário negar (`error=access_denied`) → página de erro neutra, nada gravado.
Testes com `httpx.MockTransport` (Google simulado): fluxo feliz grava credencial e conta; `state` errado → 400; `access_denied` → nada gravado; o segredo `client_secret` e o token **não** aparecem em logs.
**Verifique:** `uv run pytest tests/integration/publishers/test_youtube_oauth.py -q` → verde.

**Passo 5 — Renovação do token (arquivo: `publishers/youtube/auth.py`; ~60 min)**
`async def get_access_token(account) -> str`: se `expires_at` < agora + 60 s, usa `grant_type=refresh_token`; atualiza a credencial. `invalid_grant` → `social_accounts.status="revoked"` e `PermanentError("youtube.token_revoked")` (a UI pede reconexão).
Testes: token válido não chama a rede; expirado renova uma vez; `invalid_grant` marca revogado.
**Verifique:** testes passam.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `security-auditor` · marcar `- [x] **F1-T23**` · commit: `feat(youtube): OAuth loopback com PKCE e contas sociais`.

---

### F1-T24a · Publisher YouTube: upload resumable, `publishAt`, thumbnail, conteúdo sintético
**Branch:** `feat/f1-t24a-youtube-upload` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T19, F1-T20, F1-T22, F1-T23
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (YouTube), ADR-014. Documentação oficial da YouTube Data API (`videos.insert`, uploads resumable, `thumbnails.set`).
**Resultado observável:** com o Google simulado, um MP4 é enviado em partes, retomado após falha, agendado e com thumbnail.

**Passo 1 — Modelo `Publication` e migração (arquivo: `db/models/publication.py`; ~50 min)**
Campos do modelo (`publications`, `UNIQUE(production_id, social_account_id, format)`) + `upload_state` (`JSON` nulo: `{"session_uri", "bytes_sent"}`; documente no `MODELO-DADOS.md`). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Porta `Publisher` mínima (arquivo: `publishers/base.py`; ~30 min)**
```python
class Publisher(Protocol):
    platform: str
    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult: ...
```
(A F5-T01 a generaliza; aqui só o necessário para o YouTube + `FakePublisher`.)
**Verifique:** `uv run mypy` verde.

**Passo 3 — Upload resumable (arquivo: `publishers/youtube/upload.py`; ~150 min)**
Protocolo (confirme na documentação oficial):
1. **Iniciar:** `POST https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status` com `Authorization: Bearer …`, `X-Upload-Content-Type: video/mp4`, `X-Upload-Content-Length: <bytes>` e corpo JSON:
```json
{"snippet": {"title": "…", "description": "…", "tags": ["…"], "categoryId": "22", "defaultLanguage": "pt-BR"},
 "status": {"privacyStatus": "private", "publishAt": "2026-12-01T15:00:00Z",
            "selfDeclaredMadeForKids": false, "containsSyntheticMedia": true}}
```
`publishAt` só vale com `privacyStatus="private"` e data **futura** em UTC (`Z`). A resposta traz o cabeçalho `Location` (URI da sessão): **grave em `upload_state`** antes de enviar bytes.
2. **Enviar em partes:** `PUT <session_uri>` com `Content-Range: bytes {ini}-{fim}/{total}`; cada parte **múltiplo de 256 KiB** (use 8 MiB; a última pode ser menor). Resposta `308` (com cabeçalho `Range: bytes=0-N`) = continue; `200/201` = concluído, corpo traz `id` do vídeo.
3. **Retomar:** após erro de rede/5xx, `PUT <session_uri>` com `Content-Range: bytes */{total}` e vazio → `308` informa o `Range` já recebido; continue dali. Sessão expirada (404/410) → reiniciar do zero.
Função pura de partição `plan_chunks(total, chunk=8 MiB)` com teste: `total=20 MiB` → partes `[0..8MiB-1]`, `[8MiB..16MiB-1]`, `[16MiB..20MiB-1]`; todas (menos a última) múltiplas de 256 KiB.
Testes com `httpx.MockTransport` simulando o servidor: (a) 3 partes e `200`; (b) queda na parte 2 → consulta `bytes */total` → retoma de onde o servidor diz; (c) 403 `quotaExceeded` → `QuotaExceeded` (T24b); (d) 401 → renova token uma vez.
**Verifique:** `uv run pytest tests/unit/publishers/youtube/test_upload.py -q` → verde.

**Passo 4 — Thumbnail e estado (arquivo: `publishers/youtube/upload.py`; ~50 min)**
`POST https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId=<id>` com `Content-Type: image/jpeg` e o JPEG (≤ 2 MB). Falha no thumbnail **não** invalida o vídeo: marca `publications.last_error` e segue (reexecutável).
**Verifique:** teste: thumbnail falha com 403 → vídeo continua `uploaded`, `last_error` preenchido.

**Passo 5 — Jobs `publish.schedule` e `publish.upload` (arquivos: `pipeline/publish.py`; ~110 min)**
`publish.schedule`: cria a `publications` (`status="queued"`, `scheduled_at`, `use_native_schedule=True`) com conformidade verificada e, **na hora certa**, evento `start_publish`. `publish.upload` (`required_capability="io"`, `rate_key="youtube:<cliente>"`): reserva cota (T24b), sobe o arquivo (`LocalStorage.local_path`), agenda com `publishAt` (se a auditoria da API **não** foi aprovada, o YouTube **trava o vídeo como privado**: grave `status="scheduled_remote"` e o aviso "sem auditoria: o vídeo ficará privado"; a opção de **exportar** (T25) continua disponível), grava `external_id`, `url` e `quota_units_used`, e aplica `published`/mantém `SCHEDULED` conforme o caso. **Idempotente:** se `external_id` já existe, não envia de novo.
Teste com `FakePublisher`/MockTransport: 1ª execução envia; reexecutar não duplica (1 só `videos.insert`).
**Verifique:** `uv run pytest tests/integration/pipeline/test_publish.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · **nenhum** teste chama a rede (`grep -rn "googleapis.com" tests | grep -v MockTransport` revisado) · revisão do `platform-compliance` · marcar `- [x] **F1-T24a**` · commit: `feat(youtube): publisher com upload resumable, agendamento e thumbnail`.

---

### F1-T24b · QuotaMeter genérico com as regras do YouTube
**Branch:** `feat/f1-t24b-quota-meter` · **Tempo:** ~3 h (4 passos) · **Depende de:** F1-T24a
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (cota de 10.000 unidades/dia).

**Passo 1 — Regras e cálculo, função pura (arquivo: `publishers/quota.py`; ~60 min)**
```python
@dataclass(frozen=True)
class QuotaRule:
    platform: str
    daily_limit: int
    costs: dict[str, int]
    reset_tz: str

YOUTUBE = QuotaRule("youtube", 10_000,
    {"videos.insert": 1600, "thumbnails.set": 50, "comments.insert": 50, "search.list": 100,
     "videos.list": 1, "commentThreads.list": 1}, "America/Los_Angeles")

def check(rule, used_today: int, operation: str, now: datetime) -> QuotaDecision
```
`QuotaDecision(allowed, units, next_available_at)`: sem espaço → `next_available_at` = próxima meia-noite do fuso `reset_tz`.
Exemplo: 6 uploads (`6 × 1600 = 9600`): o 7º (`+1600 = 11200 > 10000`) → `allowed=False`, `next_available_at` = 00:00 do Pacífico seguinte (convertido a UTC).
Testes: o exemplo; operação desconhecida → `ValueError`; virada de dia (horário de verão) com datas fixas.
**Verifique:** `uv run pytest tests/unit/publishers/test_quota.py -q` → verde.

**Passo 2 — Persistência (arquivo: `publishers/quota.py`; ~50 min)**
`used_today(session, project_cliente_key, now)`: soma de `usage_records` (`metric="quota_units"`, `provider="youtube"`) na **data do fuso do Pacífico** (atenção: `occurred_on` é a data do Pacífico, não UTC). `reserve(...)` registra o uso **na mesma transação** da decisão. A chave de cota é por **projeto do Google Cloud** (cliente OAuth): projetos que usam o cliente global compartilham a mesma cota.
Teste de integração: 6 reservas passam, a 7ª é negada.
**Verifique:** testes passam.

**Passo 3 — Reagendamento no `publish.upload` (arquivo: `pipeline/publish.py`; ~50 min)**
Sem cota: o job é **adiado** (`run_after = next_available_at`, **sem consumir tentativa**), a publicação ganha o aviso "cota diária esgotada; reagendado para <hora local>" e um evento `quota.exhausted` vai para o SSE. Se existe `publishAt` anterior a `next_available_at`, vira `last_error="agendamento perdido"` e pede ação do usuário (UI T26b).
**Verifique:** teste: com cota esgotada o job volta à fila com `run_after` futuro e `attempts == 0`.

**Passo 4 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T24b**` · commit: `feat(publishers): QuotaMeter genérico com regras do YouTube e reagendamento`.

---

### F1-T25 · Exportar produção para publicação manual (`EXPORTED`)
**Branch:** `feat/f1-t25-export` · **Tempo:** ~3 h (4 passos) · **Depende de:** F1-T19, F1-T20, F1-T21
**Leia antes:** `docs/ARQUITETURA.md` §5.6 item 5.

**Passo 1 — Nomes seguros no Windows (arquivo: `pipeline/export.py`; ~40 min)**
`safe_name(text, max_len=80)`: remove `<>:"/\|?*` e caracteres de controle, apara pontos/espaços finais, evita nomes reservados (`CON`, `PRN`, `AUX`, `NUL`, `COM1`…), mantém acentos. `safe_name('Como dormir: guia "completo"?')` → `"Como dormir guia completo"`.
**Verifique:** testes em tabela passam.

**Passo 2 — Pacote exportado (arquivo: `pipeline/export.py`; ~80 min)**
`@job_handler("export.package")`: cria `data/exports/<slug>/<AAAA-MM-DD>-<título>/` com `video.mp4` (cópia do render), `thumbnail.jpg` (a selecionada) e `metadados.txt` em pt-BR:
```
TÍTULO
Como dormir melhor

DESCRIÇÃO
…

TAGS
sono, descanso

HASHTAGS
#sono #saude

AGENDAMENTO SUGERIDO
Terça-feira, 12h–15h (horário de Brasília)

CONFORMIDADE
Conteúdo sintético: sim · Para crianças: não
```
Aplica `export` (→ `EXPORTED`) e grava o caminho em `renders` (ou em `approvals.snapshot`). Exige conformidade sem bloqueio (T22).
Teste: pasta criada com os 3 arquivos; o `.txt` contém o título; sem conformidade → 409.
**Verifique:** `uv run pytest tests/integration/pipeline/test_export.py -q` → verde.

**Passo 3 — API (arquivo: `api/productions/router.py`; ~30 min)**
`POST /productions/{id}/actions/export` → 202; `GET /productions/{id}/export` → `{"path": "...", "files": [...]}`. (O botão "Abrir pasta" vem com o Electron na F2; no dev, mostra o caminho.)
**Verifique:** teste de API.

**Passo 4 — Fechamento (~10 min)**
Gate do backend · marcar `- [x] **F1-T25**` · commit: `feat(export): pacote para publicação manual (MP4, thumbnail e metadados)`.

---

### F1-T26a · `approvals` + Estúdio: abas Roteiro e Narração, e player
**Branch:** `feat/f1-t26a-studio-script-voice` · **Tempo:** ~7 h (5 passos) · **Depende de:** F1-T19, F0-T17a
**Leia antes:** `docs/UI-UX.md` (Estúdio da Produção), `docs/FRONTEND.md` §7 e §8.

**Passo 1 — `approvals` (arquivos: `db/models/approval.py`, `api/approvals/router.py`; ~60 min)**
Modelo conforme o dado; `record_approval(session, production_id, stage, decision, user_id, comment, snapshot)` chamado pelos eventos de aprovação do T04 (mesma transação). `GET /productions/{id}/approvals`.
**Verifique:** teste: aprovar roteiro grava 1 linha com o `snapshot` da versão do script.

**Passo 2 — Casca do Estúdio (arquivos: `frontend/src/features/production/StudioPage.tsx`, `tabs.ts`; ~70 min)**
Rota `/p/:slug/productions/:id?tab=script|voice|storyboard|thumbnails|seo|compliance|history` (aba na URL, `useSearchParams`). Cabeçalho com título, `StatusBadge` do estado e ações permitidas conforme o estado (vindas do backend: campo `allowed_events` no `GET /productions/{id}`; acrescente-o ao T04 se faltar). Abas ainda sem tela mostram `EmptyState`.
**Verifique:** teste: trocar de aba atualiza `?tab=`; recarregar mantém.

**Passo 3 — Aba Roteiro (arquivo: `…/production/script/ScriptTab.tsx`; ~110 min)**
Lista de cenas (seção, narração editável, legenda, termo de busca), **relatório de guardrails** (cores **e** texto, findings clicáveis levam à cena), botões **Salvar nova versão** (`PUT script`), **Regenerar** (com confirmação), **Aprovar roteiro** (desabilitado com o motivo quando `blocking`). Histórico de versões em lista simples.
**Verifique:** testes: relatório `blocking` desabilita **Aprovar** e mostra o motivo; editar e salvar chama `PUT`.

**Passo 4 — Aba Narração e player (arquivos: `…/voice/VoiceTab.tsx`, `…/player/RenderPlayer.tsx`; ~110 min)**
Narração: perfil de voz usado, player por cena (`<audio controls>` com o endpoint de assets), botão **Regenerar narração** (job + `JobProgress`). Player do render final: `<video controls>` com `src` do asset (Range), duração, tamanho; mostra "Aguardando render" enquanto não existe.
**Verifique:** testes de componente; `jest-axe` sem violações.

**Passo 5 — Fechamento (~20 min)**
Gates do backend e do frontend · `# TODO(F1-T31)` manual · marcar `- [x] **F1-T26a**` · commit: `feat(studio): aprovações e abas Roteiro, Narração e player`. Peça revisão ao `ui-reviewer`.

---

### F1-T26b · Estúdio: abas SEO, Thumbnails, Conformidade e aprovação final
**Branch:** `feat/f1-t26b-studio-publish` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T26a, F1-T20, F1-T22

**Passo 1 — Aba SEO (arquivo: `…/seo/SeoTab.tsx`; ~80 min)**
Campos título/descrição/tags/hashtags com **contadores ao vivo** (título `n/100`, descrição `n/5000 bytes`, tags `n/500`) usando as mesmas regras do T21 (exponha-as num endpoint `POST /productions/{id}/seo/validate` para não duplicar a regra no frontend). Salvar → nova versão.
**Verifique:** teste: título com 101 caracteres mostra o erro e desabilita Salvar.

**Passo 2 — Aba Thumbnails (arquivo: `…/thumbnails/ThumbnailsTab.tsx`; ~60 min)**
Grade das 3 variantes (imagem do endpoint de assets), selecionar (`aria-pressed`), **Regenerar** (job).
**Verifique:** teste: selecionar chama o endpoint e marca a escolhida.

**Passo 3 — Aba Conformidade (arquivo: `…/compliance/ComplianceTab.tsx`; ~80 min)**
Lista de itens com ícone **e** texto (OK/Atenção/Bloqueio), perguntas do usuário (conteúdo sintético; é para crianças) → `PUT …/compliance/answers`, e a mensagem de cada `FAIL` com a ação sugerida.
**Verifique:** teste: responder "não é para crianças" remove o bloqueio `made_for_kids`.

**Passo 4 — Aprovação final (arquivo: `…/publish/FinalApproval.tsx`; ~90 min)**
Painel "Pronto para publicar": resumo (título, thumbnail, duração, conformidade), seleção **Agendar no YouTube** (data/hora no fuso do projeto; mostra a sugestão de horário do nicho) **ou** **Exportar para publicação manual**. Botões desabilitados com o motivo enquanto houver `blocking`. Aviso quando a auditoria da API não foi aprovada ("o vídeo ficará privado; prefira exportar"). Aviso de cota esgotada (evento `quota.exhausted`). `ConfirmDialog` antes de agendar.
**Verifique:** testes: com bloqueio, **Agendar** fica desabilitado e o motivo aparece; agendar envia `POST …/actions/schedule` com `scheduled_at` em UTC.

**Passo 5 — Fechamento (~20 min)**
Gates do backend e do frontend · `# TODO(F1-T31)` manual · marcar `- [x] **F1-T26b**` · commit: `feat(studio): abas SEO, Thumbnails, Conformidade e aprovação final`. Peça revisão ao `ui-reviewer`.

---

### F1-T27 · Esteira Kanban básica
**Branch:** `feat/f1-t27-kanban` · **Tempo:** ~6 h (4 passos) · **Depende de:** F1-T04, F0-T16, F0-T17a
**Leia antes:** `docs/ARQUITETURA.md` §4.2 (coluna do Kanban por estado), `docs/FRONTEND.md` §7 (`KanbanBoard`), `docs/UI-UX.md` (Esteira).

**Passo 1 — Agrupamento por coluna, função pura (arquivo: `frontend/src/features/pipeline/columns.ts`; ~40 min)**
Mapa estado → coluna: `Ideias` (IDEA, IDEA_APPROVED), `Roteiro` (SCRIPTING, SCRIPT_REVIEW), `Produção` (PRODUCING, STORYBOARD_REVIEW), `Revisão` (REVIEW), `Agendado` (SCHEDULED, PUBLISHING), `Publicado` (PUBLISHED, EXPORTED), `Atenção` (FAILED); `ARCHIVED` oculto.
**Verifique:** teste em tabela: cada estado cai na coluna certa.

**Passo 2 — Cartões e colunas (arquivos: `…/pipeline/KanbanBoard.tsx`, `ProductionCard.tsx`; ~120 min)**
Colunas com contagem; cartão com título, `StatusBadge`, **progresso do job** em andamento (`JobProgress`), tempo desde a última mudança e erro (se `FAILED`: o passo e **Tentar de novo**). **Sem arrastar** (dnd-kit entra na F3-T05). Ações rápidas por estado: Aprovar pauta, Abrir Estúdio, Tentar de novo, Arquivar. Teclado: setas movem o foco entre cartões; `Enter` abre.
**Verifique:** testes: cartão `FAILED` mostra **Tentar de novo** (chama `retry`); a ação de aprovar só aparece em `IDEA`.

**Passo 3 — Tempo real (arquivo: `…/pipeline/usePipelineEvents.ts`; ~50 min)**
`production.updated` e `job.updated` (SSE da F0-T16) invalidam as consultas da esteira; nada de polling. Rota `/p/:slug/pipeline` vira a **tela padrão** do projeto.
**Verifique:** teste com `EventSource` falso: evento `production.updated` move o cartão de coluna.

**Passo 4 — Fechamento (~15 min)**
Gate do frontend · `# TODO(F1-T31)` manual · marcar `- [x] **F1-T27**` · commit: `feat(pipeline): esteira Kanban básica com progresso via SSE`. Peça revisão ao `ui-reviewer`.

---

### F1-T28 · Gestão de disco: retenção, cota, tela de uso e limpeza
**Branch:** `feat/f1-t28-storage-retention` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T11, F1-T19
**Leia antes:** `docs/ARQUITETURA.md` §4.7 (tabela de retenção).

**Passo 1 — Política de limpeza, função pura (arquivo: `storage/retention.py`; ~110 min)**
`plan_cleanup(productions, assets, now, policy) -> list[AssetAction]` com as regras da tabela da §4.7:

| Situação | Ação |
|---|---|
| Produção `PUBLISHED`/`EXPORTED` | intermediários (`segment`, `ephemeral`, mezzanine, pôsteres) **hoje**; `render` após 7 dias |
| Sem atividade há 14 dias (fora de `PUBLISHED`) ou `FAILED` há 7 dias | intermediários e mídia baixada; mantém roteiro, narração e metadados |
| `ARCHIVED` | tudo, exceto metadados |
| Asset compartilhado por outra produção ativa | **nunca** apaga |

Testes em tabela com `now` fixo (ex.: produção `PUBLISHED` há 8 dias → apaga o `render`; há 3 dias → mantém o `render` e apaga segmentos; asset usado por duas produções, uma ativa → mantém).
**Verifique:** `uv run pytest tests/unit/storage/test_retention.py -q` → verde.

**Passo 2 — Job `storage.cleanup` (arquivo: `storage/cleanup.py`; ~70 min)**
Agendado **diariamente** (agendador da F0-T15). Aplica as ações: `storage.delete` + remove a linha ou marca `expires_at`; registra bytes liberados no resultado do job. Só atua em itens regeneráveis (nunca roteiro/narração/metadados). Teste de integração com arquivos reais pequenos.
**Verifique:** testes passam; após o job, os arquivos sumiram do disco **e** do banco.

**Passo 3 — Cota e uso (arquivo: `storage/usage.py`; ~60 min)**
`disk_usage(session)` → por projeto e por tipo (`SUM(size_bytes)`); cota global `storage.quota_gb` (padrão 20). Estados: `ok`, `alert` (≥ 80%), `full` (≥ 100%). Em `full`, `assets.resolve` e `render.segment` **adiam** o job (`run_after`) com a mensagem "disco cheio: libere espaço". Evento `storage.alert` no SSE.
**Verifique:** teste: com cota de 1 MB e 900 KB usados → `alert`; 1 MB → `full` e o job é adiado.

**Passo 4 — "Limpar cache de mídia" com prévia (arquivo: `api/storage/router.py`; ~50 min)**
`GET /api/v1/storage/usage`; `POST /api/v1/storage/actions/clean-cache?dry_run=true` → lista e soma o que seria liberado; sem `dry_run` executa. Auditoria (`storage.clean_cache`).
**Verifique:** teste: `dry_run` não apaga nada.

**Passo 5 — Tela Configurações › Armazenamento (arquivos: `frontend/src/features/settings/storage/*`; ~90 min)**
Barra de uso com cota, tabela por projeto e tipo, botão **Limpar cache de mídia** (mostra a prévia do espaço e pede confirmação). Rota `/settings/storage` (já existe a de configuração da T18a: **estenda**, não duplique).
**Verifique:** testes de componente; `pnpm lint && pnpm typecheck && pnpm test`.

**Passo 6 — Fechamento (~15 min)**
Gates do backend e do frontend · `# TODO(F1-T31)` manual · marcar `- [x] **F1-T28**` · commit: `feat(storage): retenção por estado, cota, limpeza diária e tela de uso`.

---

### F1-T29 · E2E do caminho feliz com fakes (ideia → enviado/exportado)
**Branch:** `feat/f1-t29-e2e-happy-path` · **Tempo:** ~7 h (5 passos) · **Depende de:** F1-T24b, F1-T25, F1-T26b, F1-T27
**Leia antes:** `.claude/rules/testing.md` (E2E), `docs/FRONTEND.md` §12.
**Resultado observável:** um teste executa **todo o pipeline** com `fake` em todos os provedores e FFmpeg real curto.

**Passo 1 — Perfil de teste com fakes (arquivo: `backend/tests/e2e/conftest.py`; ~70 min)**
App de teste com banco em arquivo temporário, **worker ligado** (`AUTOCHANNEL_RUN_WORKER=1`), `ai.provider="fake"` com um `FakeLLMProvider` programado (ideias, roteiro de 3 cenas válido, SEO, textos de thumbnail), `voice.provider="fake"`, `voice.aligner="fake"`, stock `fake` (clipes `testsrc2`), YouTube via `httpx.MockTransport`. Helper `wait_for(condition, timeout=60)` que consulta com *backoff* (nada de `sleep` fixo).
**Verifique:** teste de fumaça: o app sobe, `GET /healthz` 200 e o worker processa um `test.echo`.

**Passo 2 — Caminho feliz até a exportação (arquivo: `backend/tests/e2e/test_happy_path.py`; ~120 min)**
Sequência pela **API pública** (mesmos endpoints da UI): criar projeto → credenciais fake → gerar ideias → aprovar → (roteiro gerado) → aprovar roteiro → (voz, mídia, storyboard) → (áudio mestre, timeline, segmentos, montagem) → `REVIEW` → responder conformidade → exportar. Asserts: a produção passa por `IDEA → … → REVIEW → EXPORTED`; o MP4 existe, a duração do vídeo == do áudio (±1 quadro, via ffprobe); a pasta de exportação tem os 3 arquivos; **nenhuma** chamada de rede (um *socket guard* do `pytest` que falha em conexões externas: `pytest-socket` ou fixture própria).
**Verifique:** `uv run pytest tests/e2e/test_happy_path.py -q` → 1 passed (alvo < 3 min).

**Passo 3 — Variante com agendamento (arquivo: `backend/tests/e2e/test_schedule_youtube.py`; ~60 min)**
Mesmo caminho, mas com **agendar** (MockTransport do YouTube): confere `videos.insert` com `publishAt`, `containsSyntheticMedia`, `selfDeclaredMadeForKids`, `thumbnails.set`, e a produção em `SCHEDULED`; cota esgotada simulada → reagendamento.
**Verifique:** testes passam.

**Passo 4 — Playwright (arquivos: `frontend/e2e/happy-path.spec.ts`, `frontend/playwright.config.ts`; ~120 min)**
```bash
cd frontend && pnpm add -D @playwright/test && pnpm exec playwright install chromium
```
Backend de teste com fakes na porta fixa (script `frontend/e2e/start-backend.sh` ou `webServer` do Playwright). Fluxo na UI: onboarding → gerar e aprovar ideia → aprovar roteiro → ver o storyboard → esperar `REVIEW` → conformidade → **exportar**. Rode **nos temas claro e escuro** (`colorScheme` do projeto de teste) e confira `axe` nas telas principais.
**Verifique:** `pnpm e2e` → verde nos dois temas.

**Passo 5 — Fechamento (~20 min)**
Todos os gates (backend, frontend) · `pnpm e2e` · marcar `- [x] **F1-T29**` · commit: `test(e2e): caminho feliz da ideia à exportação e ao agendamento com fakes`. Critério de aceite da F1 (parte automatizável) cumprido: duração de áudio e vídeo ±1 quadro.

---

### F1-T31 · Manual: capítulos do MVP
**Branch:** `feat/f1-t31-manual-mvp` · **Tempo:** ~7 h (4 passos) · **Depende de:** F0-T27, F1-T29
**Leia antes:** `docs/ARQUITETURA.md` §6.1 (ADR-018), os capítulos existentes em `docs/manual/`, e todos os `# TODO(F1-T31)` deixados no código (`grep -rn "TODO(F1-T31)"`).

**Passo 1 — Capítulos (arquivos: `docs/manual/*.md`; ~240 min)**
Com front matter (`id`, `title`, `route`, `order`), pt-BR, linguagem de usuário (sem jargão), cada um com **o que é, passo a passo, o que pode dar errado**:
1. `primeiros-passos` (atualizar: chave do Gemini, voz, primeiro projeto);
2. `projetos-e-configuracoes` (herança de configuração, credenciais, orçamento);
3. `producao-roteiro-voz-storyboard` (ideias, aprovar pauta, roteiro e guardrails, narração, storyboard);
4. `publicacao-youtube` (conectar a conta, **auditoria da API**: por que o vídeo fica privado até aprovar, **exportação para publicação manual**, cota diária);
5. `solucao-de-problemas` (render falhou, voz não gera, disco cheio, token revogado) com a ação para cada erro;
6. `glossario` (Projeto, Produção, Cena, Segmento, Storyboard, Guardrail, Cota…).
Remova de `MANUAL_EXEMPT` (em `scripts/check_docs.py`) as rotas que agora têm capítulo.
**Verifique:** `python scripts/check_docs.py` → `documentação consistente`.

**Passo 2 — Capturas de tela (arquivos: `docs/manual/img/*.png`; ~90 min)**
Com o app de pé (fakes, `AUTOCHANNEL_PROVIDERS` de demonstração) tire capturas **nos dois temas** com o Playwright (`page.screenshot`) das telas citadas; nomeie `onboarding-claro.png`, `onboarding-escuro.png`…; use `<picture>` ou duas imagens com legenda. Nenhum dado pessoal ou chave visível.
**Verifique:** os links de imagem resolvem (`check_docs.py` valida).

**Passo 3 — Ajuda contextual (~40 min)**
Garanta que cada rota do sitemap já implementada abre o capítulo certo com `?`/`F1` (teste do T27 da F0 estendido com 3 rotas novas).
**Verifique:** `pnpm test` verde.

**Passo 4 — Fechamento (~15 min)**
`grep -rn "TODO(F1-T31)"` → **nenhum resultado** · `python scripts/check_docs.py` · marcar `- [x] **F1-T31**` · commit: `docs(manual): capítulos do MVP com capturas nos dois temas`.

---

### F1-T32 · Tour de primeiro uso + checklist "Primeiro vídeo"
**Branch:** `feat/f1-t32-tour-checklist` · **Tempo:** ~6 h (4 passos) · **Depende de:** F0-T27, F1-T27
**Leia antes:** `docs/ARQUITETURA.md` §6.1 (Primeiros passos), `docs/MODELO-DADOS.md` (`users.tour_completed_at`, `help_seen`).

**Passo 1 — Estado do checklist (arquivo: `api/v1/me.py`, `api/v1/onboarding.py`; ~60 min)**
`GET /api/v1/onboarding/checklist` → itens **derivados** do banco (nada duplicado): `gemini_key`, `project_created`, `idea_approved`, `script_approved`, `video_ready` (alguma produção em `REVIEW` ou além), `exported_or_scheduled`. `PATCH /me` aceita `tour_completed_at` e `help_seen`.
**Verifique:** teste: banco vazio → 0/6; após criar projeto → 2/6.

**Passo 2 — Tour (arquivos: `frontend/src/features/help/tour/*`; ~140 min)**
`pnpm add driver.js` (MIT, pequeno; **justifique no PR**). Passos do tour (3 a 5): sidebar, seletor de projeto, Esteira, Ideias, `?` ajuda. Textos em `pt-BR.json`. Abre sozinho **uma vez** (se `tour_completed_at` nulo), pode ser pulado e refeito em **Ajuda › Tour**. Respeita `prefers-reduced-motion`; operável por teclado; foco devolvido ao fechar.
**Verifique:** teste: tour com `tour_completed_at` preenchido não abre; "Refazer tour" abre.

**Passo 3 — Checklist na Visão Geral (arquivo: `frontend/src/features/overview/FirstVideoChecklist.tsx`; ~90 min)**
Cartão "Primeiro vídeo" com os 6 itens (ícone **e** texto), próximo passo destacado com link para a tela certa; some quando 6/6 (com opção de reabrir). Atualiza por SSE.
**Verifique:** testes de componente; `jest-axe`.

**Passo 4 — Fechamento (~15 min)**
Gates do backend e do frontend · capítulo do manual atualizado (`primeiros-passos`) · marcar `- [x] **F1-T32**` · commit: `feat(help): tour de primeiro uso e checklist Primeiro vídeo`.

---

### F1-T30 · Auditoria do YouTube: gravar o screencast do fluxo real e responder ao Google
**Tempo:** ~1,5 h (4 passos) · **Depende de:** F1-T24a, F0-T24 · **Executor:** usuário grava e envia; o executor prepara o roteiro
> **Etapa final do plano** (`docs/PLANO-DESENVOLVIMENTO.md`, trilha externa): não faz parte do fechamento da F1. A F1 termina com o publisher testado com fakes (F1-T24a, F1-T29) e a exportação manual (F1-T25).
> Esta tarefa usa a **conta e o canal reais** do usuário. O executor **não** publica nada.

**Passo 1 — Roteiro do screencast (arquivo: `docs/guias/conectar-plataformas.md`; ~30 min)**
Na seção "Auditoria da YouTube API", escreva o roteiro (pt-BR e inglês) do vídeo de demonstração: (1) tela de consentimento OAuth com os escopos; (2) o app conectando o canal; (3) gerar/aprovar uma produção; (4) o **upload agendado** pela API; (5) o resultado no YouTube Studio (privado/agendado); (6) como revogar o acesso. Duração alvo 3–5 min, sem dados pessoais visíveis.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Ação do usuário: gravar (~30 min)**
O usuário conecta o **próprio** canal (de testes, de preferência) e grava seguindo o roteiro. O executor **não** inicia upload real.

**Passo 3 — Ação do usuário: enviar (~15 min)**
O usuário publica o vídeo como "não listado" e responde ao e-mail/formulário da auditoria com o link e o texto pronto do guia.

**Passo 4 — Fechamento (~10 min)**
Registrar "Screencast enviado em AAAA-MM-DD" no guia e marcar `- [x] **F1-T30**` quando o usuário confirmar. A aprovação do Google depois disso é externa: acompanhe e anote no guia.
