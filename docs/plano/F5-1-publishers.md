# F5, Omnichannel (parte 1): Publisher generalizado, SEO por plataforma, relay OAuth e publishers

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F5-T01 a F5-T07. Pressupõe a **F1 concluída**, em especial o publisher do YouTube ([F1-4](F1-4-publicacao-e-ui.md): `publishers/base.py`, `publishers/quota.py`, `get_access_token`, `social_accounts`, `publications`).
>
> **Regras desta parte (inegociáveis):**
> - **Nunca publicar de verdade.** Todos os testes usam `httpx.MockTransport` ou cassetes **sem segredo** (filtre `Authorization`, `access_token`, `client_secret`, `code` e `upload_url` reais). O teste real só existe como `@pytest.mark.live`, fora da suíte, e só roda se o usuário pedir, com a conta dele.
> - **Upload direto do arquivo local** é a regra (ADR-014). URL pública temporária só como *fallback* (T06).
> - Cada publisher implementa a porta `Publisher`, tem um `Fake…` e é escolhido pelo `ProviderRegistry`/mapa de publishers, nunca por `if platform == …` espalhado.
> - Peça revisão ao `platform-compliance` (T01–T07) e ao `security-auditor` (T03 e todo código que toca token ou relay).
> - **APIs de plataformas mudam.** Os campos abaixo foram conferidos em **17/11/2026** nas páginas oficiais citadas. Antes de codar cada publisher, **reconfirme** a página oficial (ou o Context7) e, se divergir, vale a documentação; pare e pergunte se a mudança for estrutural. Onde a ficha diz **SPIKE**, a documentação é incerta e o passo é descobrir e registrar, não implementar.

---

### F5-T01 · Porta `Publisher` generalizada + matriz de distribuição + `publications` por plataforma
**Branch:** `feat/f5-t01-publisher-port` · **Tempo:** ~6 h (6 passos) · **Depende de:** F1-T24b
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (tabela por plataforma), `docs/MODELO-DADOS.md` (`social_accounts`, `publications`), `backend/src/autochannel/publishers/base.py` e `pipeline/publish.py` (F1-T24a).
**Resultado observável:** o mesmo job `publish.upload` envia por qualquer plataforma registrada, escolhida pela linha da publicação; a matriz de distribuição diz **o que vai para onde**.

**Passo 1 — Porta completa (arquivo: `publishers/base.py`; ~50 min)**
Estenda a porta mínima da F1 **sem quebrar o YouTube**:
```python
@dataclass(frozen=True)
class Capabilities:
    native_schedule: bool        # YouTube, Facebook: True
    max_video_bytes: int
    max_duration_s: int
    formats: frozenset[str]      # {"long", "short", "reel", "post"}
    needs_public_url_fallback: bool = False

class Publisher(Protocol):
    platform: str
    capabilities: Capabilities
    async def validate(self, pub: PublicationInput) -> list[str]: ...   # problemas, sem rede
    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult: ...
    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus: ...   # processamento remoto
```
`validate` roda **antes** de gastar cota/rede (duração, tamanho, formato). `status` serve às plataformas em que o vídeo "processa" depois do upload (TikTok, Instagram).
**Verifique:** `uv run mypy` → sem erros; `uv run pytest tests/unit/publishers -q` → os testes do YouTube da F1 continuam verdes.

**Passo 2 — `FakePublisher` e registro (arquivos: `publishers/fake.py`, `publishers/registry.py`; ~50 min)**
`FakePublisher(platform="tiktok", capabilities=…)` guarda as chamadas e devolve `UploadResult(external_id="fake-1", url="https://example.invalid/fake-1")`. `PublisherRegistry.get(platform) -> Publisher` por mapa de fábricas (`youtube`, `tiktok`, `instagram`, `facebook`, `x`, `fake`); plataforma sem adaptador → `DomainError("publisher.not_available", …, 409)`. O mapa **não** importa módulos de rede no import (carregamento preguiçoso).
Teste: `get("fake")` devolve o fake; `get("x")` sem adaptador → 409.
**Verifique:** `uv run pytest tests/unit/publishers/test_registry.py -q` → verde.

**Passo 3 — Matriz de distribuição, função pura (arquivo: `domain/distribution.py`; ~80 min)**
```python
def plan_distribution(production, renders, accounts) -> list[PublicationPlan]
```
Regras: a produção rende **1 publicação por (conta × formato)**. Formato por plataforma e variante de render:

| Plataforma | Formato | Variante de render | Exige |
|---|---|---|---|
| youtube | `long` | `long_16x9` | conta conectada |
| youtube | `short` | `short_9x16` (F3-T01) | conta conectada e render vertical pronto |
| tiktok | `short` | `short_9x16` | idem |
| instagram | `reel` | `short_9x16` | idem |
| facebook | `reel` | `short_9x16` | idem |
| x | `post` | `short_9x16` ou `long_16x9` | idem (e adaptador ativo, F5-T09) |

Conta com `status` ≠ `connected` ou sem o render exigido gera um item `blocked` com o motivo (pt-BR). Teste em tabela: produção só com render longo + contas YouTube e TikTok → YouTube `long` ok e TikTok `blocked` ("falta o render vertical").
**Verifique:** `uv run pytest tests/unit/domain/test_distribution.py -q` → verde.

**Passo 4 — API da matriz (arquivo: `api/distribution/router.py`; ~70 min)**
`GET /projects/{project_id}/productions/{id}/distribution` → matriz com `blocked`; `POST …/distribution/actions/schedule` com `[{"social_account_id", "format", "scheduled_at"}]` cria as `publications` (`UNIQUE(production_id, social_account_id, format)`: repetir → 409 `publication.exists`), cada uma com **seu** SEO (T02) e checagem de conformidade (F1-T22). Auditoria.
Teste de API: agendar YouTube `long` + TikTok `short` → 2 publicações; repetir → 409.
**Verifique:** `uv run pytest tests/integration/api/test_distribution.py -q` → verde.

**Passo 5 — `publish.upload` despacha pelo registro (arquivo: `pipeline/publish.py`; ~70 min)**
O handler lê `publications.platform`, pega o `Publisher` no registro, chama `validate` (falha → `PermanentError` com a lista), reserva cota (T08), `upload`, grava `external_id`, `url`, `status`. Plataformas **sem** agendamento nativo (`native_schedule=False`): `publish.schedule` enfileira `publish.upload` com `run_after = scheduled_at` (o **agendador do app publica**, ARQUITETURA §5.5) e a UI avisa "o app precisa estar aberto no horário". **Idempotente:** `external_id` já preenchido → não envia de novo.
Teste com `FakePublisher`: 2 plataformas na mesma produção rodam independentes (falha em uma não derruba a outra); reexecutar não duplica.
**Verifique:** `uv run pytest tests/integration/pipeline/test_publish_multi.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · `# TODO(F5-T10)` onde a cota por plataforma entra · revisão do `platform-compliance` · marcar `- [x] **F5-T01**` · commit: `feat(publishers): porta Publisher generalizada, matriz de distribuição e despacho por plataforma`.
Se falhar (geral): o teste do YouTube da F1 quebrou → você mudou a assinatura de `upload`; restaure e acrescente só métodos novos.

---

### F5-T02 · SEO por plataforma
**Branch:** `feat/f5-t02-platform-seo` · **Tempo:** ~5 h (5 passos) · **Depende de:** F5-T01
**Leia antes:** `docs/MODELO-DADOS.md` (`seo_metadata`, `prompt_templates`), `pipeline/seo.py` e `pipeline/seo_rules.py` (F1-T21), skill `prompt-engineering`.

**Passo 1 — Limites por plataforma, função pura (arquivo: `pipeline/seo_rules.py`; ~70 min)**
Generalize `validate_youtube_seo` para `validate_seo(platform, meta)` com uma tabela de regras. **Reconfirme cada limite na página oficial no dia** e registre "Verificado em <data>" ao lado (os valores mudam):

| Plataforma | Regras iniciais (a reconfirmar) |
|---|---|
| youtube | as da F1-T21 (título ≤ 100, descrição ≤ 5000 bytes, tags ≤ 500 caracteres, 3 hashtags) |
| tiktok | legenda (`title`) com hashtags dentro do texto; limite de caracteres da legenda conforme a referência atual de Direct Post |
| instagram | legenda ≤ 2200 caracteres, até 30 hashtags (recomendado 3 a 5) |
| facebook | descrição do vídeo/Reel; sem limite curto relevante; sem hashtags em excesso |
| x | texto ≤ 280 caracteres (conta gratuita; confirme o limite do plano) |

Exemplo: legenda de Instagram com 2300 caracteres → `["caption_too_long"]`; 31 hashtags → `["too_many_hashtags"]`.
**Verifique:** `uv run pytest tests/unit/pipeline/test_seo_rules.py -q` → verde (os casos do YouTube continuam passando).

**Passo 2 — Templates de prompt por plataforma (arquivos: `providers/llm/prompts/seeds/seo_tiktok.json`, `seo_instagram.json`; ~80 min)**
Seeds `seo_tiktok`, `seo_instagram`, `seo_facebook`, `seo_x` no formato dos seeds da F1-T03 (`kind` já previsto em `prompt_templates`). Cada um com `output_schema` próprio (ex.: `{"caption": str, "hashtags": [str]}`), tom curto, gancho na 1ª linha, **sem** promessas de cura (reaproveite as regras do guardrail do nicho no `system_prompt`). Use a skill `prompt-engineering`.
**Verifique:** teste que renderiza todas as seeds com variáveis de exemplo e valida os esquemas.

**Passo 3 — Job `seo.generate` por plataforma (arquivo: `pipeline/seo.py`; ~90 min)**
Payload ganha `platform` (padrão `youtube`). Gera a partir do **mesmo roteiro**, mas com o template e as regras da plataforma; `validate_seo` com **1 nova tentativa**; grava `seo_metadata` (`platform`, `version`). `synthetic_content` e `made_for_kids` herdam das respostas de conformidade já dadas (F1-T22); **não** pergunte de novo.
Teste com `FakeLLMProvider`: instagram com 2300 caracteres na 1ª → corrigido na 2ª.
**Verifique:** `uv run pytest tests/integration/pipeline/test_seo_platforms.py -q` → verde.

**Passo 4 — API e conformidade por plataforma (arquivos: `api/productions/seo.py`, `domain/compliance.py`; ~60 min)**
`GET/PUT /productions/{id}/seo?platform=tiktok`. A conformidade ganha o item `seo_limits` **por plataforma**; plataforma com SEO inválido só bloqueia **a sua** publicação, não as outras.
**Verifique:** teste: TikTok inválido bloqueia o TikTok e mantém o YouTube liberado.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · atualizar `docs/conformidade/politicas-plataformas.md` com a data de verificação dos limites · marcar `- [x] **F5-T02**` · commit: `feat(seo): metadados e limites por plataforma`.

---

### F5-T03 · SPIKE OAuth (ADR-013): relay HTTPS estático para o loopback
**Branch:** `feat/f5-t03-oauth-relay-spike` · **Tempo:** ~7 h (6 passos) · **Depende de:** F0-T23, F1-T23
**Leia antes:** ADR-013 (`docs/ARQUITETURA.md` §9), §5.5 e §6 (OAuth), `site/` (F0-T23), `publishers/youtube/auth.py` (PKCE e `state` da F1-T23). **Peça revisão ao `security-auditor`.**
**Resultado observável:** uma página estática em HTTPS (GitHub Pages) recebe o redirect da plataforma e **repassa** `code` e `state` ao loopback do app, sem servidor e sem guardar nada. Decisão registrada num ADR.

> **Por que existe:** TikTok, Meta e X exigem `redirect_uri` **HTTPS** registrado (loopback `http://127.0.0.1` não serve em todos). O relay estático é o salto: plataforma → `https://<usuario>.github.io/…/oauth/` → `http://127.0.0.1:<porta>/api/v1/oauth/<plataforma>/callback`.
> **Ação do usuário:** registrar apps nos consoles de TikTok, Meta e X e informar quais `redirect_uri` cada console aceitou. O executor não acessa contas.

**Passo 1 — Desenho do relay e do `state` com porta (arquivo: `docs/adr/0013-oauth-relay.md`; ~60 min)**
Documente: o `state` carrega `<porta>.<nonce>` (ex.: `49213.k3Jx…`); a página do relay lê `code` e `state` da URL, extrai a porta (validada: inteiro 1024–65535), e redireciona para `http://127.0.0.1:<porta>/api/v1/oauth/<plataforma>/callback?code=…&state=…` com `location.replace`. **Riscos a mitigar:** redirecionar para porta arbitrária **só** para `127.0.0.1` (nunca outro host), plataforma e caminho vindos de uma **lista fixa** no JavaScript, sem logs, sem analytics, sem armazenar nada; o `code` sozinho é inútil sem o `code_verifier` PKCE que fica no app.
**Verifique:** `python scripts/check_docs.py` → consistente (o ADR é citado; se criar um número novo, **pare e pergunte** onde registrá-lo na tabela de ADRs).

**Passo 2 — Página do relay (arquivo: `site/oauth/index.html`; ~70 min)**
Substitui a página reservada da F0-T23. JavaScript mínimo, sem dependências, `Content-Security-Policy` por `<meta>` (`default-src 'none'; script-src 'unsafe-inline'`), `Referrer-Policy: no-referrer`. Lógica:
```js
const p = new URLSearchParams(location.search);
const [port] = (p.get("state") || "").split(".");
const platform = location.pathname.split("/").filter(Boolean).pop();   // /oauth/tiktok
const ALLOWED = ["tiktok", "instagram", "facebook", "x"];
if (!ALLOWED.includes(platform) || !/^\d{4,5}$/.test(port) || +port < 1024 || +port > 65535) { showError(); }
else location.replace(`http://127.0.0.1:${port}/api/v1/oauth/${platform}/callback?${p.toString()}`);
```
Use rotas `site/oauth/tiktok/index.html` etc. (uma por plataforma, mesmo conteúdo) para cada `redirect_uri` ser exato.
**Verifique:** teste de unidade do JS com Node (`node --test site/oauth/relay.test.mjs`): porta inválida (`80`, `abc`, `99999`) → erro; plataforma `evil` → erro; caso feliz → URL final igual ao esperado e **sempre** `127.0.0.1`.

**Passo 3 — Callback genérico no app (arquivos: `api/oauth/callback.py`, `publishers/oauth.py`; ~100 min)**
Generalize o fluxo da F1-T23: `OAuthFlow` (porta) com `build_auth_url`, `exchange_code`, `refresh`; registro por plataforma. Rota `GET /api/v1/oauth/{platform}/callback` (acrescente **cada** rota ao `EXEMPT` da F0-T09; protegida por `state` de uso único + PKCE). O `state` gerado pelo app é `f"{porta}.{nonce}"`.
Teste com `MockTransport`: `state` com porta diferente da do servidor → 400; `state` reutilizado → 400.
**Verifique:** `uv run pytest tests/integration/api/test_oauth_callback.py -q` → verde.

**Passo 4 — Matriz de regras de redirect (arquivo: `docs/adr/0013-oauth-relay.md`; ação do usuário; ~90 min)**
Preencha a tabela **depois** de o usuário registrar os apps. Perguntas que cada console responde (reconfirme na documentação oficial; **SPIKE**):

| Plataforma | O que validar | Onde |
|---|---|---|
| TikTok | aceita `redirect_uri` HTTPS de GitHub Pages? exige domínio verificado? PKCE obrigatório? | TikTok for Developers › Login Kit |
| Meta (Instagram/Facebook) | aceita Pages? precisa de **app review** para os escopos de publicação? qual tipo de login (Business Login for Instagram ou Facebook Login for Business)? | Meta for Developers |
| X | OAuth 2.0 PKCE aceita a `redirect_uri` HTTPS? escopo `media.write`? | X Developer Console |

Para cada linha, registre **Sim/Não/Incerto**, a data e o link da página que confirmou. **Não invente:** "Incerto" é resposta válida e abre uma pergunta ao usuário.
**Ação do usuário:** informar os resultados; o executor transcreve.
**Verifique:** a tabela não tem células vazias.

**Passo 5 — Decisão e plano B (arquivo: `docs/adr/0013-oauth-relay.md`; ~40 min)**
Registre por plataforma: **relay** (se o console aceitar) ou **plano B** (ex.: dispositivo/`device code`, ou colar o código manualmente no app, ou plataforma adiada). A decisão altera **o escopo das tarefas T04, T05, T07 e T09**; liste o impacto e **pare e pergunte** ao usuário antes de seguir se alguma plataforma ficou sem caminho.
**Verifique:** o ADR tem a seção "Decisão" preenchida por plataforma.

**Passo 6 — Fechamento (~15 min)**
Gates (backend, `node --test`) · revisão do `security-auditor` · marcar `- [x] **F5-T03**` somente quando as decisões estiverem registradas · commit: `feat(oauth): relay HTTPS estático para o loopback e decisão por plataforma`.

---

### F5-T04 · Publisher TikTok (`FILE_UPLOAD` em partes)
**Branch:** `feat/f5-t04-tiktok` · **Tempo:** ~7 h (6 passos) · **Depende de:** F5-T01, F3-T01 (a validação com conta real fica para a Etapa final)
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (TikTok), ADR-014. Documentação oficial (verificada em **17/11/2026**): [Media Transfer Guide](https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide), [Direct Post (referência)](https://developers.tiktok.com/doc/content-posting-api-reference-direct-post), [Upload Video (referência)](https://developers.tiktok.com/doc/content-posting-api-reference-upload-video).
**Resultado observável:** com o TikTok simulado, um MP4 vertical é enviado em partes e a publicação acompanha o processamento.

> **Fatos conferidos (reconfirme):** o init é `POST https://open.tiktokapis.com/v2/post/publish/video/init/`; com `source_info.source = "FILE_UPLOAD"` ele devolve `upload_url`; cada parte é um `PUT` no `upload_url` com `Content-Type`, `Content-Length` e `Content-Range`; `total_chunk_count = floor(video_size / chunk_size)`, mínimo 1 e máximo 1000; partes em ordem; `403` = `upload_url` expirado, `404` = tarefa de upload inexistente. **Divergência na documentação:** a referência de Direct Post marca só `video_size` como obrigatório, a de Upload marca `video_size`, `chunk_size` e `total_chunk_count`. **Envie os três sempre.** Limites de tamanho de parte citados só por blogs de terceiros (5 a 64 MB): **SPIKE** — confirme no Media Transfer Guide antes de fixar o tamanho.
> **Sem auditoria do app, só `SELF_ONLY`:** posts de apps não auditados ficam privados (`privacy_level`); a UI avisa isso.

**Passo 1 — Partição em partes, função pura (arquivo: `publishers/tiktok/chunks.py`; ~50 min)**
```python
def plan_chunks(video_size: int, chunk_size: int) -> list[tuple[int, int]]:
    """Devolve [(inicio, fim_inclusivo), ...]. A ÚLTIMA parte absorve o resto da divisão."""
```
Exemplo da própria documentação: `video_size=50_000_123`, `chunk_size=10_000_000` → **5** partes: as 4 primeiras de 10.000.000 bytes e a última com 10.000.123 (`total_chunk_count = floor(50_000_123 / 10_000_000) = 5`). Arquivo menor que `chunk_size` → 1 parte com tudo. Mais de 1000 partes → `ValueError` (aumente `chunk_size`).
Testes: o exemplo; `video_size == chunk_size`; arquivo de 1 byte; 1001 partes → erro; as faixas são contíguas e cobrem o arquivo inteiro (propriedade).
**Verifique:** `uv run pytest tests/unit/publishers/tiktok/test_chunks.py -q` → verde.

**Passo 2 — OAuth do TikTok (arquivo: `publishers/tiktok/auth.py`; ~90 min)**
Implemente `OAuthFlow` (T03): URL de autorização do Login Kit com `client_key` (o TikTok chama `client_key`, não `client_id` — **confirme**), `scope` mínimo (`video.upload`; `video.publish` só para Direct Post), `redirect_uri` do relay, PKCE e `state`; troca do código; renovação com `refresh_token`. Guarde como credencial `tiktok` (cifrada) e crie `social_accounts` (`platform="tiktok"`, `capabilities={"native_schedule": false, "public_post": false}` até a auditoria). **Escopos e endpoints exatos vêm da página oficial no dia; registre o link.**
Testes com `MockTransport`: troca ok; `invalid_grant` → conta `revoked`.
**Verifique:** `uv run pytest tests/integration/publishers/tiktok/test_auth.py -q` → verde.

**Passo 3 — `TikTokPublisher.upload` (arquivo: `publishers/tiktok/publisher.py`; ~140 min)**
Fluxo: (1) `POST …/video/init/` com `{"post_info": {"title": "<legenda>", "privacy_level": "SELF_ONLY", …}, "source_info": {"source": "FILE_UPLOAD", "video_size": N, "chunk_size": C, "total_chunk_count": K}}`; (2) grava `upload_state` (`publish_id`, `upload_url`, `bytes_sent`) **antes** de enviar; (3) `PUT upload_url` por parte, com `Content-Range: bytes {ini}-{fim}/{N}` e `Content-Length` **igual ao tamanho real da parte** (divergência → 400); (4) a resposta da última parte é 201; (5) `status()` consulta o `publish_id` até `PUBLISH_COMPLETE`/falha. **Retomada:** `upload_url` expirado (403) → refaz o init uma vez. `privacy_level` vem das opções que o init devolve para a conta (**consulte o endpoint de informações do criador antes**; **SPIKE**: confirme o nome atual do endpoint).
Testes com `MockTransport` simulando o servidor: (a) 5 partes → 5 `PUT` com `Content-Range` corretos; (b) falha na parte 3 → retoma da 3; (c) 403 no `PUT` → novo init; (d) `Content-Length` de cada parte confere com o corpo; (e) **nenhuma** chamada a host fora de `open.tiktokapis.com`/o `upload_url` simulado.
**Verifique:** `uv run pytest tests/unit/publishers/tiktok -q` → verde.

**Passo 4 — Limites e validação (arquivo: `publishers/tiktok/publisher.py`; ~40 min)**
`validate`: vertical (9:16), duração e tamanho dentro dos limites atuais (**reconfirme** na documentação; registre a data), legenda dentro do limite do T02. Teste: vídeo 16:9 → `["aspect_not_vertical"]`.
**Verifique:** teste passa.

**Passo 5 — Aviso `SELF_ONLY` e estado (arquivo: `pipeline/publish.py`; ~40 min)**
Sem auditoria do app, a publicação termina com `status="published"` mas o texto "**privado (SELF_ONLY) até a auditoria do TikTok**" e a conta recebe o aviso. Teste: o `last_error`/aviso aparece e **não** marca como pública.
**Verifique:** teste de integração passa.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · **grep de segredos** (`grep -rniE "client_secret|access_token" tests | grep -v "test-"` revisado) · revisão do `platform-compliance` e do `security-auditor` · marcar `- [x] **F5-T04**` · commit: `feat(tiktok): publisher com upload em partes (FILE_UPLOAD)`.
Se falhar: `400` simulado por `Content-Length` → a parte final tem tamanho maior que as outras; calcule o `Content-Length` do corpo real, não do `chunk_size`.

---

### F5-T05 · Publisher Instagram Reels (upload resumable)
**Branch:** `feat/f5-t05-instagram` · **Tempo:** ~7 h (6 passos) · **Depende de:** F5-T01, F3-T01 (a validação com conta real fica para a Etapa final)
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (Instagram), ADR-013. Documentação oficial (verificada em **17/11/2026**): [Content Publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/) e [Resumable uploads](https://developers.facebook.com/documentation/instagram-platform/content-publishing/resumable-uploads).
**Resultado observável:** com a Meta simulada, um Reel é criado (contêiner), recebe os bytes e é publicado.

> **Fatos conferidos (reconfirme):** (1) `POST https://graph.facebook.com/<versão>/<IG_USER_ID>/media` com `media_type=REELS` e `upload_type=resumable` devolve o **ID do contêiner** e uma **URI de upload**; (2) os bytes vão por `POST` ao host `rupload.facebook.com` (caminho `/ig-api-upload/<versão>/<container_id>`) com o token e o tamanho do arquivo em cabeçalhos; (3) `GET …/<container_id>?fields=status_code` indica quando está `FINISHED`; (4) `POST …/<IG_USER_ID>/media_publish` com `creation_id` publica. **SPIKE:** a página de resumable cita **Facebook Login for Business** como o tipo de login; a de publicação também lista **Business Login for Instagram**. **Não é possível resolver só pela leitura** — o resultado real só vem com a conta do usuário, e isso fica para a **Etapa final** (passo 1). A versão da Graph API muda: leia a versão atual na documentação.
> **Ação do usuário (Etapa final):** conta Instagram **Business ou Creator** ligada a uma Página do Facebook, app Meta criado, e (se exigido) app review. O executor não acessa contas e **nesta tarefa não precisa delas**: tudo roda com a Meta simulada.

**Passo 1 — Tipo de login parametrizado; o spike real fica para a Etapa final (arquivos: `publishers/instagram/auth.py`, `docs/guias/conectar-plataformas.md`; ~30 min)**
O tipo de login (**Facebook Login for Business** ou **Business Login for Instagram**) é um **parâmetro explícito** do adaptador (`login_type`), **sem valor padrão assumido**. Os testes (`MockTransport`) cobrem os dois tipos citados na documentação. Na seção "Instagram" do guia, deixe o roteiro do spike pronto (o usuário cria um contêiner `upload_type=resumable` **com cada tipo de login**, com a **própria** conta como testador, e registra qual funcionou, o erro do outro com o texto exato, a data e o link da documentação) e a linha "Resultado do spike: **pendente (Etapa final)**". Quando o spike rodar, o resultado define o `login_type` padrão; se **nenhum** funcionar, vale o fallback da T06 (URL pública temporária) e a decisão vai para o ADR-013 (T03).
**Verifique:** `uv run pytest tests/integration/publishers/instagram -q` → verde e a seção do guia tem "Resultado do spike: pendente (Etapa final)".

**Passo 2 — OAuth/Login da Meta (arquivo: `publishers/instagram/auth.py`; ~100 min)**
`OAuthFlow` conforme o `login_type` do passo 1, relay do T03, `state` com porta, escopos **mínimos** de publicação (**liste na página oficial no dia**). Token de longa duração: guarde `expires_at` e renove antes (a Meta usa troca de token, não `refresh_token`: **confirme** o endpoint). `social_accounts` (`platform="instagram"`, `external_account_id` = `IG_USER_ID`).
Testes `MockTransport`: troca de token; token expirando → renovação.
**Verifique:** `uv run pytest tests/integration/publishers/instagram/test_auth.py -q` → verde.

**Passo 3 — Criar contêiner e enviar bytes (arquivo: `publishers/instagram/publisher.py`; ~140 min)**
```python
# 1) contêiner
POST https://graph.facebook.com/{ver}/{ig_user_id}/media
     media_type=REELS&upload_type=resumable&caption=<legenda>&share_to_feed=true
# resposta: {"id": "<container_id>", "uri": "https://rupload.facebook.com/ig-api-upload/{ver}/<container_id>"}
# 2) bytes (um único POST do arquivo; cabeçalhos conforme a doc)
POST {uri}   Authorization: OAuth <token>   offset: 0   file_size: <N>   (corpo = bytes do MP4)
# 3) acompanhar
GET  https://graph.facebook.com/{ver}/<container_id>?fields=status_code   → IN_PROGRESS … FINISHED
# 4) publicar
POST https://graph.facebook.com/{ver}/{ig_user_id}/media_publish   creation_id=<container_id>
```
Grave `upload_state` (`container_id`, `uri`) após o passo 1 (retomada). `status()` faz o laço de `status_code` com *backoff* (`FINISHED` → publicar; `ERROR`/`EXPIRED` → falha com a mensagem). **Retomada:** consulte o progresso do upload (a doc descreve um GET no host `rupload` com o offset; **SPIKE** se o nome do cabeçalho mudou) e continue do offset.
Testes `MockTransport`: fluxo feliz (4 chamadas na ordem certa); `status_code=ERROR` → `PermanentError` com a mensagem; falha no passo 2 → retoma com o offset informado; **nenhum** host fora de `graph.facebook.com`/`rupload.facebook.com`.
**Verifique:** `uv run pytest tests/unit/publishers/instagram -q` → verde.

**Passo 4 — Validação e limites da Meta (arquivo: `publishers/instagram/publisher.py`; ~40 min)**
`validate`: duração (Reels: faixa atual na documentação; **reconfirme**), proporção 9:16, tamanho máximo, legenda ≤ 2200 caracteres. Limite de **publicações por dia** por conta (documentado pela Meta; **reconfirme o número**) entra no QuotaMeter (T10).
**Verifique:** testes em tabela de `validate`.

**Passo 5 — Mensagens de erro úteis (arquivo: `publishers/instagram/errors.py`; ~45 min)**
Mapeie os erros da Graph API (campo `error.code`/`error.error_subcode`) para texto pt-BR com a ação: token expirado → "reconecte o Instagram"; permissão faltando → "o app precisa de revisão da Meta"; limite de publicações → reagendar. Teste: um JSON de erro de exemplo vira a mensagem certa.
**Verifique:** testes passam.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `platform-compliance` e do `security-auditor` · marcar `- [x] **F5-T05**` · commit: `feat(instagram): publisher de Reels com upload resumable`.

---

### F5-T06 · Fallback de URL pública temporária (túnel de um único arquivo)
**Branch:** `feat/f5-t06-temp-public-url` · **Tempo:** ~6 h (5 passos) · **Depende de:** F5-T05
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (URL pública temporária), §6 (segurança). **Peça revisão ao `security-auditor`.**
**Resultado observável:** quando uma plataforma exige URL pública (Instagram sem resumable), o app expõe **um** arquivo por um endereço aleatório que expira após o download ou em 15 min.

> **Segurança primeiro:** este é o **único** ponto em que o app aceita tráfego de fora. Ele **nunca** expõe a API, só um arquivo por vez, com token aleatório na URL, rota própria **fora** do `127.0.0.1` principal (listener separado), e se encerra sozinho. Sem túnel configurado, o fallback fica **desligado** e a UI diz o porquê.
> **Etapa final:** qual túnel usar (Cloudflare Tunnel `cloudflared` rápido, outro) depende do que o usuário aceita instalar e abre tráfego real de rede. A escolha e o **adaptador real** ficam para a Etapa final (pergunte ao usuário antes). Aqui só existem a porta, o `FakeTunnelProvider` e o servidor de um arquivo. O executor **não** instala nada sozinho.

**Passo 1 — Porta do túnel (arquivo: `publishers/temp_url.py`; ~50 min)**
```python
class TunnelProvider(Protocol):
    async def open(self, local_port: int) -> str: ...      # devolve a URL base pública (https)
    async def close(self) -> None: ...
```
`FakeTunnelProvider` devolve `https://example.invalid` e registra `open/close`. O adaptador real (ex.: subprocess `cloudflared`) **não é escrito nesta tarefa**: entra na Etapa final, atrás da mesma porta e **desligado por padrão** (`publish.temp_url.enabled=false` no namespace de configuração). Até lá, sem túnel real, o fallback fica desligado e a UI diz o porquê.
**Verifique:** `uv run mypy` verde.

**Passo 2 — Servidor de um arquivo (arquivo: `publishers/temp_url.py`; ~110 min)**
Mini-servidor ASGI **separado** (outra porta, `127.0.0.1`; só o túnel o expõe) que serve **um** caminho `/<token>/<nome>` (`token = secrets.token_urlsafe(32)`); qualquer outro caminho → 404; método ≠ GET/HEAD → 405; suporta `Range`; **encerra** quando o download termina (resposta completa entregue) **ou** passam **15 min**, o que vier primeiro; a primeira requisição completa invalida o token (uso único, exceto reentregas por `Range` da mesma sessão em curso).
Testes: URL certa → 200 com os bytes; token errado → 404; após download completo → 404; após 15 min simulados (relógio injetado) → 404 e porta fechada; `Range` → 206.
**Verifique:** `uv run pytest tests/unit/publishers/test_temp_url.py -q` → verde.

**Passo 3 — Integração no Instagram (arquivo: `publishers/instagram/publisher.py`; ~70 min)**
Se o spike do T05 (Etapa final) mostrar que o resumable não está disponível (até lá, o ramo é exercitado só com `FakeTunnelProvider` e `MockTransport`): `upload` cria o contêiner com `video_url=<URL temporária>`, espera `FINISHED`, publica, **fecha o servidor e o túnel** (também em erro: `try/finally`). Teste com `FakeTunnelProvider` e `MockTransport`: o servidor sobe antes do `POST /media` e **fecha depois**, mesmo com falha.
**Verifique:** `uv run pytest tests/integration/publishers/instagram/test_fallback.py -q` → verde.

**Passo 4 — Salvaguardas (arquivo: `publishers/temp_url.py`; ~50 min)**
Somente arquivos **dentro do storage do app** (reuse `LocalStorage` e a validação de chave da F1-T11); nunca caminho arbitrário; nome de download sanitizado; limite de **1 arquivo ativo** por vez; log **sem** o token. Teste: caminho fora do storage → `DomainError`; dois pedidos simultâneos → o 2º espera/é recusado.
**Verifique:** testes passam.

**Passo 5 — Fechamento (~20 min)**
Gate do backend · revisão do `security-auditor` (obrigatória) · marcar `- [x] **F5-T06**` · commit: `feat(publishers): URL pública temporária de arquivo único como fallback`.

---

### F5-T07 · Publisher Facebook (Página: upload resumable, agendamento nativo)
**Branch:** `feat/f5-t07-facebook` · **Tempo:** ~6 h (5 passos) · **Depende de:** F5-T01 (a validação com conta real fica para a Etapa final)
**Leia antes:** `docs/ARQUITETURA.md` §5.5 (Facebook), documentação oficial da Meta para vídeo/Reels de **Página** (confirme a página atual: **SPIKE** — o nome dos endpoints de Reels e do upload em fases muda; um blog de terceiros cita limite de 30 publicações e troca de host, a conferir na fonte da Meta).
**Resultado observável:** com a Meta simulada, um vídeo/Reel é enviado a uma Página, com agendamento nativo quando pedido.

> **Ação do usuário (Etapa final):** Página do Facebook, app Meta (o mesmo da T05) e permissões de Página (app review, se exigido). Nesta tarefa nada disso é necessário: tudo roda com a Meta simulada.

**Passo 1 — Confirmar endpoints e permissões (arquivo: `docs/guias/conectar-plataformas.md`; ~50 min)**
Registre na seção "Facebook" (com **Verificado em <data>** e links oficiais): endpoint de upload de **vídeo** e de **Reel** da Página, formato do upload em fases (iniciar → enviar partes/arquivo → finalizar), parâmetros de agendamento (`published=false` + `scheduled_publish_time` no horizonte aceito), e as permissões de Página necessárias. Onde a documentação for ambígua, escreva **"SPIKE: incerto"** e o que o usuário deve testar.
**Verifique:** a seção existe e cada afirmação tem data e link.

**Passo 2 — OAuth e token de Página (arquivo: `publishers/facebook/auth.py`; ~70 min)**
Reaproveite o fluxo Meta do T05; após o login do usuário, obtenha o **token de Página** (publicar na Página exige o token da Página, não o do usuário — **confirme**) e guarde como credencial `meta` (cifrada). `social_accounts` (`platform="facebook"`, `external_account_id` = ID da Página, `capabilities={"native_schedule": true}`).
Teste `MockTransport`: da lista de Páginas retorna a escolhida e o token dela; token da Página **não** aparece em log.
**Verifique:** `uv run pytest tests/integration/publishers/facebook/test_auth.py -q` → verde.

**Passo 3 — Upload e agendamento (arquivo: `publishers/facebook/publisher.py`; ~120 min)**
Implemente o upload em fases conforme o passo 1 (iniciar sessão → enviar o arquivo/partes com `start_offset`/`end_offset` se a doc exigir → finalizar). Agendamento nativo: `published=false` e `scheduled_publish_time` (UNIX, UTC) dentro do intervalo permitido pela Meta (**reconfirme os limites mínimo e máximo**); `use_native_schedule=True` na publicação. `status()` consulta o processamento do vídeo.
Testes `MockTransport`: fases na ordem; agendamento envia `scheduled_publish_time` correto (UTC); horário fora do intervalo → `validate` acusa; falha na fase de envio retoma do offset.
**Verifique:** `uv run pytest tests/unit/publishers/facebook -q` → verde.

**Passo 4 — Erros e limites (arquivo: `publishers/facebook/errors.py`; ~40 min)**
Mapa de erros → mensagem pt-BR com ação (token de Página expirado, permissão faltando, limite diário de posts). Limite diário entra no QuotaMeter (T10).
**Verifique:** testes em tabela.

**Passo 5 — Fechamento (~20 min)**
Gate do backend · revisão do `platform-compliance` e do `security-auditor` · marcar `- [x] **F5-T07**` · commit: `feat(facebook): publisher de Página com upload resumable e agendamento nativo`.
