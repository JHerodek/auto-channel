# F5, Omnichannel (parte 3): correções da revisão de 25/11/2026

> Leia primeiro [README.md](README.md) e as regras de [F5-1](F5-1-publishers.md) (nunca publicar de verdade; só `MockTransport`/cassetes sem segredo). Tarefas: F5-T14 a F5-T26.

## Origem

Cinco revisões independentes (publishers, cota e pipeline, segurança, UI e manual, conformidade) examinaram a F5 em 25/11/2026. Os adaptadores e a UI passam em `ruff`, `mypy` e nos testes, mas **a publicação em Instagram e Facebook não é alcançável pelo pipeline** e há falhas de idempotência, de rastreio de estado e de conformidade.

**Como ler os achados:**
- **Verificado:** o revisor líder conferiu o código (itens de P0: Instagram/Facebook fora do pipeline, `status()` sem chamador, `publish.upload` sem `rate_key`, porta do OAuth, ausência de rótulo de IA).
- **Relatado:** apontado por um agente, não reproduzido. **Cada tarefa começa por um teste que falha**; se o teste passar, o achado é falso: registre e pule (regra "bug corrigido = teste que falhava antes").
- **Não verificado:** limites, escopos e políticas das plataformas. Nenhuma fonte oficial foi aberta (domínios bloqueados na sessão). Só a F5-T26 resolve, e é ação do usuário.

**Ordem sugerida:** T14 → T15 → T17 → T16 → T18 → T19 → T20 → T21 → T22 → T23 → T24 → T25 → T26 (T26 é da Etapa final).

---

### F5-T14 · Ligar Instagram e Facebook ao pipeline de publicação
**Branch:** `fix/f5-t14-wire-meta-publishers` · **Tempo:** ~5 h (5 passos) · **Depende de:** F5-T05, F5-T07
**Leia antes:** `pipeline/publish.py` (`FORMAT`, `TOKEN_PLATFORMS`, `_access_token`), `publishers/registry.py`, `publishers/instagram/auth.py`, `publishers/facebook/auth.py`, `api/distribution/router.py`.
**Resultado observável:** com a Meta simulada, agendar um Reel no Instagram e no Facebook pela matriz chega a `published`, sem `publish.no_token_provider`.

**Passo 1 — Teste que falha (arquivo: `tests/integration/pipeline/test_publish_meta.py`; ~40 min)**
Conta `instagram` e conta `facebook` com credenciais fake; `schedule` pela matriz; rode o job `publish.upload` com a Meta simulada (`MockTransport`). Hoje deve falhar com `publish.no_token_provider` (Verificado em `publish.py:108-111`).
**Verifique:** `uv run pytest tests/integration/pipeline/test_publish_meta.py -q` → falha com `no_token_provider`.

**Passo 2 — Registrar o Instagram (arquivo: `publishers/registry.py`; ~25 min)**
Adicione `_instagram()` preguiçoso como `_tiktok()`. O construtor exige `login_type` e `ig_user_id`: a fábrica recebe esses dados da conta (passo 3), não de constantes.
**Verifique:** `uv run pytest tests/unit/publishers/test_registry.py -q` → verde, com teste de que `instagram` e `facebook` resolvem.

**Passo 3 — Fábrica de contexto por conta (arquivo: `pipeline/publish_accounts.py`; ~90 min)**
Função que, dado `SocialAccount`, devolve `(publisher, token_provider)`: lê `login_type` e `ig_user_id` (Instagram) ou `page_id` (Facebook) de `account.extra`; renova token com `needs_renewal`/`renew_long_lived` (`instagram/auth.py`) e o `PageToken` (`facebook/auth.py`). Substitui `TOKEN_PLATFORMS` por esta fábrica (sem `if platform ==` espalhado). Segredo vem do cofre; nunca em log.
**Verifique:** teste unitário: conta sem `login_type` → `PermanentError("instagram.login_type_missing")`.

**Passo 4 — `FORMAT` por plataforma (arquivo: `pipeline/publish.py`; ~60 min)**
Remova o `FORMAT = "long"` fixo: o formato vem da publicação (Short para TikTok, Reels, Facebook Reels). Confira que o render e o SEO certos são escolhidos.
**Verifique:** teste: TikTok usa o render vertical e o SEO do TikTok.

**Passo 5 — Fallback de URL pública (arquivo: `pipeline/publish_accounts.py`; ~45 min)**
Ligue `publish.temp_url.enabled` e o `TunnelProvider` ao Instagram. Com a configuração desligada, o resumable é o único caminho. Sem túnel real (Etapa final), use o `FakeTunnelProvider`.
**Verifique:** `uv run pytest tests/integration/pipeline/test_publish_meta.py -q` → verde.
**Resultado da execução (25/11/2026):**
- Feito: registro do Instagram com fábrica por conta (`registry.get_for_account`, `capabilities(platform)`); `publishers/meta_tokens.py` (token do Instagram com renovação e do Facebook, do cofre); `pipeline/publish.py` despacha token por plataforma (`_token_providers`) e escolhe o publicador pela conta (`publisher_for_account`). Testes: `test_meta_tokens.py`, `test_registry_meta.py`, `test_publish_token_providers.py`.
- Passo 4 (`FORMAT` por plataforma): **sem mudança**. O `FORMAT = "long"` só vale para o fluxo legado `publish.schedule`, que é do YouTube por desenho. A matriz já usa o formato da própria publicação.
- Passo 5 (túnel): **adiado para a Etapa final**. Não existe `TunnelProvider` real (escolha do `cloudflared` é ação do usuário); o Instagram segue só com o upload resumable.
- **Limite conhecido:** o formato do cofre da Meta (`{"access_token", "expires_at"}`) e a credencial `meta_app` só passam a ser gravados pelo fluxo de conexão (OAuth de Meta), que não existe ainda (ver F5-T21 passo 5 e F5-T03). Sem ele, o Instagram e o Facebook só funcionam em teste.
**Fechamento:** gate de backend · commit: `fix(publish): liga Instagram e Facebook ao pipeline de publicação`.

---

### F5-T15 · `rate_key` nos uploads e acompanhamento por `status()`
**Branch:** `fix/f5-t15-rate-key-and-poll` · **Tempo:** ~5 h (4 passos) · **Depende de:** F5-T10, F5-T14
**Leia antes:** `jobs/ratelimit.py` (`limits_for`), `api/distribution/router.py:269,559`, `domain/production.py:83`, `publishers/base.py` (`status`).
**Resultado observável:** todo envio passa pelo token bucket, e o TikTok sai de `private_unaudited` com URL preenchida ou vai a `failed`.

**Passo 1 — `rate_key` (arquivos: `api/distribution/router.py`, `domain/production.py`, `jobs/ratelimit.py`; ~90 min)**
`publish.upload` hoje é enfileirado sem `rate_key` (**Verificado**). Derive `rate_key = f"{platform}:{account_id}"` em **todos** os pontos que enfileiram (agendar, tentar de novo, `start_publish`). Registre os limites em `limits_for` (valores de T26; até lá, conservadores).
**Verifique:** teste: duas publicações da mesma conta em paralelo respeitam o bucket (relógio congelado).

**Passo 2 — Job `publish.poll` (arquivo: `pipeline/publish_poll.py`; ~120 min)**
`status()` dos três publishers não tem chamador (**Verificado**). Crie `publish.poll` com `rate_key` e `run_after`: chama `publisher.status(...)`, preenche `url` e `status` da `Publication`, reenfileira enquanto processa e marca `failed` com mensagem em pt-BR. Enfileirado ao fim do `publish.upload` das redes que processam em segundo plano (TikTok, Meta).
**Verifique:** teste com TikTok simulado: `PROCESSING` → `PROCESSING` → `PUBLISH_COMPLETE` preenche a URL; `FAILED` marca `failed`.

**Passo 3 — Limite de tentativas (mesmo arquivo; ~40 min)**
Teto de tempo do acompanhamento (ex.: 30 min): estoura → `failed` com "o processamento demorou demais", sem loop infinito.
**Verifique:** teste com relógio injetado.

**Passo 4 — `status()` do Instagram (arquivo: `publishers/instagram/publisher.py`; ~50 min)**
Hoje consulta `status_code` sobre o media id, campo que só existe no contêiner (Relatado). Aceite os dois ids ou grave o `container_id` no estado. Veja também T20.
**Verifique:** `uv run pytest tests/unit/publishers/instagram -q` → verde.
**Resultado da execução (25/11/2026):**
- Feito: `upload_rate_key` e `poll_rate_key` em `publishers/registry.py`, com limites por rede (`LIMITS`, valores conservadores, `# TODO(F5-T26)`); `rate_key` no agendamento e no "tentar de novo" do router; `Capabilities.polls_status`, `RemoteStatus.url`; job `publish.poll` em `pipeline/publish_poll.py`, enfileirado na mesma transação do resultado do envio (TikTok e Facebook). Teste: `test_publish_poll.py` (6 casos, com mutação conferida).
- Passo 4 (`status()` do Instagram): **movido para a F5-T20**, que já corrige o `external_id` (as duas coisas dependem de gravar o `media_id`). O Instagram espera `FINISHED` dentro do próprio envio, então não usa `polls_status`.
- Fora do escopo: o envio legado do YouTube (`start_publish` pela máquina de estados) segue sem `rate_key`; a cota dele é do QuotaMeter.
- O TikTok ainda devolve a URL vazia: o campo do link na resposta de status **não foi verificado** (F5-T26). O job aceita `RemoteStatus.url` quando a rede devolver.
**Fechamento:** gate de backend · commit: `fix(publish): rate_key nos envios e job de acompanhamento por status()`.

---

### F5-T16 · Rótulo de IA e legendas completas nas redes sem YouTube
**Branch:** `fix/f5-t16-ai-label-captions` · **Tempo:** ~5 h (5 passos) · **Depende de:** F5-T02, F5-T14
**Leia antes:** `pipeline/seo.py:182-184,250-259,317-331`, `pipeline/publish.py:290-292`, `pipeline/seo_rules.py`, `providers/llm/prompts/seeds/seo_*.json`. **Ação do usuário/T26:** os campos oficiais de divulgação de IA (TikTok e Meta) **não foram verificados**; o código nasce com a divulgação configurável e testada com fakes.
**Resultado observável:** conteúdo sintético leva o rótulo na rede (ou é recusado no `validate()`), e a legenda leva aviso, atribuição e hashtags.

**Passo 1 — Testes que falham (arquivos: `tests/unit/pipeline/test_seo_caption.py`, `tests/unit/publishers/test_ai_label.py`; ~50 min)**
(a) Legenda do TikTok contém hashtags, aviso do nicho e atribuição do banco de mídia. (b) `synthetic_content=True` sem rótulo aplicável → `validate()` devolve `ai_label_required`. (c) Sem SEO do YouTube, `synthetic_content` **não** vira `False` em silêncio.
**Verifique:** os três falham hoje.

**Passo 2 — Resposta explícita de conteúdo sintético (arquivo: `pipeline/seo.py`; ~45 min)**
Sem resposta de revisão, a publicação fica bloqueada com `publish.synthetic_undeclared` (sem padrão `False`). A decisão fica registrada na revisão humana.
**Verifique:** teste (c) verde.

**Passo 3 — Legenda montada (arquivo: `pipeline/seo.py`; ~70 min)**
Use `assemble_description` (variante curta) também para TikTok, Instagram e Facebook: aviso do nicho, atribuição, aviso de afiliado, depois hashtags, tudo dentro do limite da rede (por UTF-16 no TikTok). Corta primeiro as hashtags, nunca o aviso obrigatório.
**Verifique:** teste (a) verde; teste do corte por limite.

**Passo 4 — Rótulo por rede (arquivos: `publishers/{tiktok,instagram,facebook}/publisher.py`; ~80 min)**
Propriedade `ai_label_field` em `Capabilities`; o publisher envia o campo quando `synthetic_content` for verdadeiro. Se a rede não tiver parâmetro de API, acrescente aviso textual obrigatório à legenda. **Não invente nomes de campo:** deixe `# TODO(F5-T26)` no nome até a verificação oficial.
**Verifique:** teste (b) verde.

**Passo 5 — Guardrails dos prompts (arquivos: `seo_tiktok.json`, `seo_instagram.json`, `seo_facebook.json`; ~35 min)**
Acrescente o guardrail de saúde ("sem promessas de cura") hoje só presente no YouTube, e reveja o pedido de "pergunta para comentários" do Instagram. Confirme que `pipeline/guardrails.py` roda sobre estas legendas.
**Verifique:** `uv run pytest tests/unit/pipeline -q` → verde.
**Resultado da execução (25/11/2026):**
- Feito: `assemble_caption` (aviso do nicho, atribuição, aviso de afiliado e hashtags dentro do limite da rede; blocos obrigatórios nunca cortados, hashtags saem primeiro e não se repetem se já estão no texto); `with_ai_notice` e `ai_notice` (aviso de IA no idioma do projeto, idempotente); `publish.py` lê a declaração de IA da versão atual das respostas de conformidade e acrescenta o aviso à legenda das redes sem YouTube. Testes: `test_seo_caption.py` e um caso novo em `test_publish_tiktok_private.py` (mutação conferida).
- **Decisão:** o rótulo vai como **texto na legenda**, no fim, porque o campo nativo de divulgação de IA de cada rede **não foi verificado** (F5-T26). Quando a T26 confirmar os campos, o publisher passa a enviá-los além do texto. Um aviso no fim da legenda pode ficar abaixo da dobra no TikTok; avalie na T26.
- Passo 2 (padrão `False`): **achado mitigado, sem mudança no gate.** A rota de agendamento já bloqueia sem `synthetic_reviewed` (`compliance_report`, `router.py:144`; regra em `domain/compliance.py:152`). Mudei a fonte da declaração no envio, de "SEO da rede, possivelmente velho" para "respostas de conformidade atuais".
- Passo 5 (guardrails): **achado falso.** Os prompts de TikTok, Instagram e Facebook já dizem "Não prometa cura, resultado garantido nem diagnóstico". O pedido de "pergunta para comentários" do Instagram ficou como está, a avaliar na T26 contra a política da Meta.
- Pendente: `validate()` de cada rede não recusa por falta de campo nativo (não há campo conferido). Um caso de legenda grande demais com o aviso já é recusado pelo limite de tamanho existente.
**Fechamento:** gate de backend · commit: `fix(seo): rótulo de IA e legendas completas nas redes`.

---

### F5-T17 · Porta efetiva do OAuth no desktop
**Branch:** `fix/f5-t17-oauth-port` · **Tempo:** ~2 h (3 passos) · **Depende de:** F5-T03
**Leia antes:** `api/main.py:155-165`, `server.py:19-50`, `desktop/src/main/sidecar/supervisor.ts`, `docs/adr/0013-oauth-relay.md`.
**Resultado observável:** o `redirect_uri` e a porta do `state` usam a porta em que o servidor escuta de fato.

**Passo 1 — Teste que falha (arquivo: `tests/integration/api/test_oauth_port.py`; ~35 min)**
Suba `create_app` com a porta efetiva diferente de 8000 e leia `app.state.oauth_base_url` e `oauth_port`. Hoje saem com 8000 (**Verificado** que o código usa a porta padrão 8000; o fluxo no desktop não foi executado).
**Verifique:** falha com `8000`.

**Passo 2 — Corrigir (arquivos: `server.py`, `api/main.py`; ~45 min)**
Passe a porta efetiva do `serve(port=…)` a `create_app` (ou exporte `AUTOCHANNEL_PORT` também fora do `--reload`). Corrija o comentário "na porta efetiva".
**Verifique:** o teste do passo 1 passa.

**Passo 3 — Desktop (arquivo: `desktop/src/main/sidecar/env.ts`; ~30 min)**
Confira que o supervisor e o backend concordam na porta; teste de fumaça com porta aleatória.
**Verifique:** `pnpm test` em `desktop/` → verde.
**Fechamento:** gates de backend e desktop · commit: `fix(oauth): redirect e relay usam a porta efetiva do servidor`.

---

### F5-T18 · Falhas permanentes sem estado preso e reserva de cota sem duplicar
**Branch:** `fix/f5-t18-permanent-failure-state` · **Tempo:** ~4 h (4 passos) · **Depende de:** F5-T10
**Leia antes:** `pipeline/publish.py:223-380`, `api/distribution/router.py` (`retry_publication`, `cancel_publication`).
**Resultado observável:** nenhum `PermanentError` deixa a publicação em `queued`; retries não gastam cota em dobro.

**Passo 1 — Testes que falham (arquivo: `tests/integration/pipeline/test_publish_failures.py`; ~50 min)**
`publish.no_render`, `publish.no_seo`, `publish.schedule_in_past`, `publish.no_kek`, `quota.invalid_decision`: a publicação deve acabar `failed` com mensagem em pt-BR. O trecho do envio já marca `failed` (`:378`, Verificado); os **pré-checks** só estão como Relatado.
**Verifique:** quais falham hoje (registre os que passam como falso achado).

**Passo 2 — Wrapper do handler (arquivo: `pipeline/publish.py`; ~70 min)**
Capture `PermanentError` no handler `publish.upload` e chame `_mark(failed)` mais `_announce`, em todos os caminhos.
**Verifique:** passo 1 verde; "tentar de novo" funciona sobre `failed`.

**Passo 3 — Reserva idempotente (mesmo arquivo; ~70 min)**
Marque `upload_state={"quota_reserved": true}` na mesma transação da reserva; retry não reserva de novo (inclui a cota de `thumbnails.set`). Hoje três retries gastam 4800 unidades fantasma (Relatado).
**Verifique:** teste: três falhas transitórias antes do `upload_state` → uma só reserva em `usage_records`.

**Passo 4 — Agendamento atrasado (arquivo: `publishers/facebook/publisher.py:89-91`; ~40 min)**
Janela de agendamento revalidada no job: em vez de `PermanentError`, reagende ou publique agora, conforme a regra de T10.
**Verifique:** teste com job atrasado.
**Resultado da execução (25/11/2026):**
- Passos 1 a 3: `upload_publication` envolve o envio e marca `failed` em qualquer `PermanentError` (só se a publicação ainda está `queued` ou `uploading`, então não desfaz envio nem cancelamento); `quota_reserved` no `upload_state` (fora do estado de retomada do publicador) evita reservar a cota do YouTube a cada retry transitório, e `_mark(failed)` o libera para o "tentar de novo". Os achados eram reais: 4 dos 5 testes novos falham no código antigo (`test_publish_failures.py`).
- Passo 4: o Facebook agora sobe um agendamento mais perto que o mínimo da Meta até esse mínimo (+60 s de folga), em vez de falhar de vez; nunca antecipa. Mais longe que 75 dias e horário sem fuso continuam recusados. Testes atualizados em `test_facebook_publisher.py`.
**Fechamento:** gate de backend · commit: `fix(publish): falha permanente marca failed e reserva de cota idempotente`.

---

### F5-T19 · Estado da Produção no fluxo multi-rede
**Branch:** `fix/f5-t19-multi-network-state` · **Tempo:** ~4 h (4 passos) · **Depende de:** F5-T14
**Leia antes:** `domain/production.py`, `pipeline/publish.py:193-203,416-427`, `api/distribution/router.py` (`_create_publication`), `docs/ARQUITETURA.md` (máquina de estados).
**Resultado observável:** a Produção só vira `PUBLISHED` quando todas as publicações da matriz terminam, e todas as transições passam pela `ProductionStateMachine`.

**Passo 1 — Decida a regra (arquivo: `docs/ARQUITETURA.md`; ~40 min)**
Pare e pergunte ao usuário se a regra proposta serve: **publicada = todas as publicações da matriz em estado final (published ou failed definitivo)**; parcialmente publicada fica em `PUBLISHING`. Se for decisão, registre ADR.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Testes que falham (arquivo: `tests/integration/pipeline/test_multi_network_state.py`; ~60 min)**
Cenário A: produção em REVIEW agendada pela matriz deve ir a SCHEDULED/PUBLISHING. Cenário B: YouTube + TikTok, o TikTok concluir primeiro **não** marca PUBLISHED. Hoje o `DomainError` é suprimido (`:426`, Relatado).
**Verifique:** os dois falham.

**Passo 3 — Evento via máquina (arquivos: `domain/production.py`, `api/distribution/router.py`, `pipeline/publish.py`; ~110 min)**
`start_publish` no primeiro agendamento e `published` só ao fechar a matriz, ambos pela máquina, na mesma transação que enfileira os jobs. Remova a supressão silenciosa do `DomainError`.
**Verifique:** passo 2 verde; testes de transição válida e inválida.

**Passo 4 — Fechamento (~20 min)**
Atualize `docs/MODELO-DADOS.md` e o manual se algo visível mudar.
**Resultado da execução (25/11/2026):**
- Regra adotada (a proposta do passo 1; sem resposta específica do usuário, que pediu para fazer tudo): `PUBLISHING` ao agendar, `PUBLISHED` só com toda a matriz em estado final e ao menos um envio. Registrada em `docs/ARQUITETURA.md` §4.2; não virou ADR por não ser uma decisão estrutural nova.
- Feito: evento `start_distribution` na máquina de estados; `pipeline/distribution_state.py` (`start_distribution`, `close_if_done`) chamado pelo router ao agendar e ao cancelar, pelo fim do `publish.upload` e pela falha tardia do `publish.poll`. O `DomainError` deixou de ser engolido: a elegibilidade é checada antes. Testes: `test_distribution_state.py` (cenário B e mutação conferida), transições em `test_production_machine.py`, e o estado após agendar em `test_distribution.py`.
- Limite: tentar de novo uma publicação depois de a produção já estar `PUBLISHED` não a reabre.
**Verifique:** `python scripts/check_docs.py` → consistente · commit: `fix(domain): estado da produção só fecha com toda a matriz de distribuição`.

---

### F5-T20 · Idempotência e retomada dos publishers
**Branch:** `fix/f5-t20-publisher-resume` · **Tempo:** ~7 h (6 passos) · **Depende de:** F5-T14, F5-T15
**Leia antes:** `publishers/instagram/publisher.py`, `publishers/facebook/publisher.py`, `publishers/tiktok/publisher.py`, `publishers/tiktok/chunks.py`. Todos os achados abaixo são **Relatados** (exceto onde indicado): comece sempre pelo teste.

**Passo 1 — Instagram: não reenviar bytes (~70 min)**
Teste: `_wait_finished` esgota as tentativas, o retry não pode reenviar o upload (`bytes_sent == tamanho` → pula `_upload_bytes`). Teste do cenário `media_publish` com 429/5xx depois de `publishing=True`.
**Verifique:** `uv run pytest tests/unit/publishers/instagram -q` → verde.

**Passo 2 — Instagram: URL pública com estado e `external_id` único (~70 min)**
Grave `container_id` e `publishing` também no caminho da URL pública (sem isso, um retry duplica o Reel). Grave `media_id` e devolva-o sempre (hoje ora o contêiner, ora o media id). Valide IDs com `^\d+$` antes de montar URLs (o Facebook já faz). Use `open_public_url` (confinada ao storage), não `OneFileServer(path)` direto.
**Verifique:** testes de duplicata e de ID inválido.

**Passo 3 — Facebook: marcador de `finish` (~60 min)**
Grave `finishing=True` antes do `finish`; no retry, consulte `status()` do `video_id` antes de reenviar e pule o upload se `bytes_sent == tamanho`.
**Verifique:** teste de retry após falha de rede no `finish`.

**Passo 4 — TikTok: última parte e erros (~60 min)**
Última parte com 200/206 conta como completa. Códigos `spam_risk_too_many_posts` e `rate_limit_exceeded` viram `RetryableError`. Traduza as mensagens para pt-BR; mensagens cruas do TikTok e da Meta vão só ao log.
**Verifique:** `uv run pytest tests/unit/publishers/tiktok -q` → verde.

**Passo 5 — Respostas inesperadas (~45 min)**
Substitua `data["publish_id"]`, `body["id"]`, `body["uri"]`, `body["video_id"]`, `body["upload_url"]` por validação que levanta `PermanentError("<plataforma>.response")`.
**Verifique:** teste com corpo 200 sem os campos.

**Passo 6 — Envio por stream (~80 min)**
Instagram e Facebook carregam até 1 GB em memória (`read_bytes`). Envie por gerador assíncrono em blocos (com `to_thread`) e `Content-Length` explícito.
**Verifique:** teste que mede que o envio não materializa o arquivo inteiro.
**Resultado da execução (25/11/2026, por agente independente, commit `3e3a1fd`):** todos os achados da ficha eram reais (testes novos falhavam antes). Testes de cobertura que já passavam: Instagram 4/17/613 e 190, TikTok dois 403. Extra: o `ValueError` de `plan_chunks` (mais de 1000 partes) escapava cru do `upload()` e agora é `PermanentError("tiktok.file_too_large")`. Mensagens cruas do TikTok e da Meta vão só ao log.
- Limites que ficaram: (a) Instagram com resposta de `media_publish` perdida: o contêiner já aparece `PUBLISHED`, mas o `media_id` não é conhecido; o adaptador devolve o `container_id` como `external_id` (`TODO(F5-T26)`); (b) Facebook com `finishing` e status diferente de `ready` repete o `finish`, e a semântica de repetir o `finish` na Meta **não foi verificada**; (c) `_stream_file` e `_require_numeric_id` estão duplicados entre Instagram e Facebook.
- Ligação feita depois: a raiz do storage chega ao Instagram por `PublicationInput.storage_root`, preenchida pelo pipeline, para a URL pública só servir arquivos do storage.
**Fechamento:** gate de backend · testes que faltam (Instagram `processing_timeout`, 4/17/613, 190; TikTok dois 403 e 1000+ partes) · commit: `fix(publishers): retomada idempotente e envio por stream`.

---

### F5-T21 · Endurecimento de segurança do OAuth e da URL temporária
**Branch:** `fix/f5-t21-oauth-hardening` · **Tempo:** ~5 h (5 passos) · **Depende de:** F5-T17
**Leia antes:** relatório de segurança da revisão (sem achados Críticos ou Altos), `publishers/temp_url.py`, `api/oauth/youtube.py`, `api/oauth/relay.py`.

**Passo 1 — `temp_url` (arquivo: `publishers/temp_url.py`; ~80 min)**
`Range` com número gigante: regex `\d{1,19}` e `ValueError` → 416 (teste com 5000 dígitos). Encerrar o token pela soma de bytes entregues, não por um GET isolado; `completed` só depois de entrega confirmada.
**Verifique:** `uv run pytest tests/unit/publishers/test_temp_url.py -q` → verde.

**Passo 2 — Callback do YouTube (arquivo: `api/oauth/youtube.py`; ~50 min)**
Repita `platform` e `expires_at >= now` no `WHERE` do `UPDATE` atômico (como o relay) e envie `Cache-Control: no-store` nas páginas de retorno.
**Verifique:** teste com `state` expirado entre a checagem e o `UPDATE`.

**Passo 3 — `repr` de segredos (arquivos: `publishers/youtube/auth.py`, `publishers/tiktok/auth.py`, `publishers/instagram/auth.py`; ~30 min)**
`field(repr=False)` em access token, refresh token, `client_secret`, `app_secret`. Teste: `repr()` não contém o segredo.
**Verifique:** `uv run pytest tests/unit/publishers -q` → verde.

**Passo 4 — PKCE da Meta e ADR-013 (arquivos: `instagram/auth.py`, `facebook/auth.py`, `docs/adr/0013-oauth-relay.md`; ~60 min)**
Contradição confirmada por dois revisores: o ADR §4 afirma PKCE, o código não usa (`oauth.py:15`). **Se a Meta aceitar PKCE, use; senão corrija o ADR** e documente que a proteção é `state` mais `app_secret`. Corrija também a frase "o relay não registra log" (§3). A aceitação de PKCE pela Meta **não foi verificada**: marque "Incerto" na matriz do ADR até a T26.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 5 — Fluxos que faltam (arquivo: `api/oauth/`; ~60 min)**
As rotas de início de TikTok, Meta e X não existem e `oauth_flows = {}` deixa o relay sempre em 409. Se a conexão dessas redes fica para a Etapa final, **registre isso no plano** (não deixe implícito) e adicione teste que garante a resposta 409 clara.
**Verifique:** gate de backend.
**Resultado da execução (25/11/2026, por agente independente, commit `4d0c9a2`):** `temp_url` (Range sem número gigante, encerramento pela união de intervalos entregues e só após o `send` voltar sem erro), callback do YouTube (`platform` e `expires_at` no `UPDATE` atômico, `no-store`), `repr(False)` nos segredos (o `PageToken` do Facebook já tinha: achado falso naquele caso), ADR-013 §3 e §4 corrigidos (PKCE só TikTok e Google; "Incerto" para a Meta; o GitHub Pages pode registrar acessos) e teste de 409 claro para as redes sem fluxo.
- **Mutação conferida depois (25/11/2026):** removido o predicado `expires_at` do `UPDATE` do YouTube, o teste `test_state_that_expires_between_check_and_update_is_not_spent` falha; restaurado, os 26 testes do OAuth do YouTube passam.
- **Pendência explícita (passo 5):** as rotas de início do OAuth de TikTok, Meta e X **não existem**; o relay responde 409 para elas e as redes só se conectam na Etapa final (F5-T03, T04, T05, T08). Até lá, TikTok, Instagram e Facebook só funcionam em teste.
**Fechamento:** commit: `fix(security): endurece relay, URL temporária e segredos em repr`.

---

### F5-T22 · Cota e banco: instante de uso, lock e unificação
**Branch:** `refactor/f5-t22-quota-and-lock` · **Tempo:** ~6 h (4 passos) · **Depende de:** F5-T18
**Leia antes:** `publishers/quota.py:133-141,221-236`, `pipeline/publish.py:231-347`, `db/engine.py`, `api/distribution/router.py` (`_quota`, `_create_publication`), `db/models/publication.py`.

**Passo 1 — Instante de uso (arquivos: modelo `Publication`, migração; ~90 min)**
`account_uses` usa `updated_at`, reescrito em `save_state` e em outros fluxos: a janela móvel de 24 h do Instagram conta a menos (Relatado por dois revisores). Crie a coluna `quota_consumed_at`, gravada uma vez. Use a skill `/migration`.
**Verifique:** teste de janela móvel com relógio injetado; `uv run alembic upgrade head`.

**Passo 2 — Lock fora da rede (arquivo: `pipeline/publish.py`; ~110 min)**
O `BEGIN IMMEDIATE` fica aberto durante refresh de token e `ffprobe`. Leia os insumos e feche a sessão, faça token e `ffprobe` fora de transação, abra uma sessão curta só para checar a cota e marcar `uploading`.
**Verifique:** teste com refresh lento simulado: outra escrita não recebe `database is locked`.

**Passo 3 — Uma só regra de janela (arquivos: `publishers/quota.py`, `api/distribution/router.py`; ~70 min)**
Extraia `quota.usage_snapshot(rule, uses, now)` e use no `_quota` do router, removendo a duplicação de `check_instants` (generalização da F1-T24b sem duplicar).
**Verifique:** os testes de cota existentes continuam verdes.

**Passo 4 — Escopo por projeto e corrida (~60 min)**
Acrescente `project_id` nas consultas que hoje confiam na validação anterior (`session.get` em `publish.py:155,232,242` e o `Publication` por `production_id` no router). Trate o `IntegrityError` de `_create_publication` como 409 `publication.exists`. Decida se a cota do YouTube exibida a um projeto inclui outros projetos (cliente OAuth global): documente no ADR ou mostre só o total.
**Resultado da execução (25/11/2026):**
- Passo 1: coluna `publications.quota_consumed_at` (migração `e5a1f7c3b9d2`), gravada uma vez ao iniciar um envio novo; `account_uses` lê `coalesce(quota_consumed_at, updated_at)`, então linhas antigas continuam valendo. Testes em `test_account_uses.py`.
- Passo 2: `upload_publication` em três fases: (1) lê os insumos e solta o lock (`rollback`); (2) token em sessão própria, `ffprobe` e validação sem transação; (3) sessão curta que confere que a publicação não foi cancelada ou enviada no intervalo (`queued` e `uploading` passam; `uploading` é o que fica de uma tentativa que morreu), reserva a cota e marca `uploading`. Testes em `test_publish_lock.py`; ambos falham no código antigo.
- **Limite:** o refresh do token (YouTube, TikTok, Meta) ainda segura o lock de escrita dentro da sessão dedicada do token, porque os provedores leem o cofre, fazem o HTTP e gravam na mesma transação. Soltá-lo ali exigiria mudar os provedores, que outros fluxos (comentários, analytics, receita) chamam em sessões compartilhadas: um `rollback` descartaria escritas pendentes deles. Fica como follow-up; o timeout do HTTP é de 30 s, contra 5 s do `busy_timeout`. **Resolvido para o envio e o acompanhamento na F5-T28.**
- Passo 3: `quota.usage_snapshot` é a fonte única da janela; `check_instants` e a tela Publicações leem dela (teste de coerência entre as duas).
- Passo 4: `project_id` nas consultas de `Publication` do router; produção e conta precisam ser do projeto da publicação no envio; `insert_publication` converte o `IntegrityError` em 409 `publication.exists` (teste com linha duplicada). A cota do YouTube exibida a um projeto continua sendo a da instalação inteira (cliente OAuth global): **decisão de produto: manter** (usuário, 25/11/2026), documentada em ARQUITETURA §QuotaMeter e no manual.
**Verifique:** gate de backend · commit: `refactor(quota): instante de uso próprio, lock curto e regra de janela única`.

---

### F5-T23 · TikTok: `creator_info`, privacidade e estado de auditoria na API
**Etapa final:** esta tarefa foi para a Etapa final do plano (depende da T26, que exige acesso à documentação das redes).
**Branch:** `feat/f5-t23-tiktok-creator-info` · **Tempo:** ~4 h (4 passos) · **Depende de:** F5-T15
**Leia antes:** `publishers/tiktok/publisher.py:31,117`, `pipeline/publish.py:59,128,393-404`, `api/distribution/router.py` (`AccountOut`), `docs/plano/F5-1-publishers.md` T04 passo 3. **O endpoint e os campos oficiais não foram verificados** (T26): implemente atrás do fake e deixe `# TODO(F5-T26)`.

**Passo 1 — Consulta ao criador (~80 min)**
Antes do `init`, consulte `creator_info` e use `privacy_level_options` para escolher o nível. Sem auditoria, mantenha `SELF_ONLY`. Envie `disable_comment`, `disable_duet` e `disable_stitch` conforme a configuração.
**Verifique:** teste com o TikTok simulado: opções sem `PUBLIC_TO_EVERYONE` → `SELF_ONLY`.

**Passo 2 — Escolha na UI (arquivos: `AccountsPanel.tsx`, `PublicationActions.tsx`, `pt-BR.json`; ~80 min)**
Depois da auditoria, o usuário escolhe a privacidade por publicação (hoje é uma decisão pendente do plano, "Privacidade dos posts no TikTok").
**Verifique:** `pnpm test` → verde.

**Passo 3 — Aviso só quando faltar auditoria (arquivos: `api/distribution/router.py`, `frontend/src/api/schema.d.ts`, `AccountsPanel.tsx`; ~50 min)**
Exponha `audited` em `AccountOut`, regenere o schema OpenAPI e condicione o aviso `SELF_ONLY` a isso (hoje aparece para toda conta TikTok). Use `role="status"` e repita o aviso na hora de agendar.
**Verifique:** `pnpm typecheck && pnpm test` → verde.

**Passo 4 — Alternativa antes da auditoria (~30 min)**
Avalie o envio para a caixa de entrada do TikTok (`video.upload`, revisão manual), mais coerente com a revisão humana do projeto. Registre a decisão no guia; não implemente sem aprovação.
**Verifique:** `python scripts/check_docs.py` → consistente.
**Status em 25/11/2026: NÃO executada, bloqueada pela F5-T26.** Dois motivos:
- O endpoint e os campos de `creator_info` (e `privacy_level_options`) **não foram verificados** (as páginas oficiais estão bloqueadas na rede da sessão); implementar o passo 1 seria inventar o contrato.
- O passo 3 sozinho **piora a tela**: expor `audited` e esconder o aviso `SELF_ONLY` sem o passo 1 deixaria a tela dizendo "conta auditada" com os posts ainda saindo privados, porque o publicador envia sempre `SELF_ONLY`. Os três passos precisam sair juntos.
Depois da T26 (com os campos confirmados), a ordem é: passo 1 (backend), passo 3 (`audited` na API e o aviso condicional), passo 2 (a escolha por publicação, que também pede uma coluna `privacy` em `publications`, o campo no corpo do agendamento e o schema gerado) e passo 4.
**Fechamento:** gates de backend e frontend · commit: `feat(tiktok): creator_info, privacidade e estado de auditoria`.

---

### F5-T24 · Ajustes da tela Publicações
**Branch:** `fix/f5-t24-publications-ui` · **Tempo:** ~5 h (5 passos) · **Depende de:** F5-T11
**Leia antes:** `frontend/src/features/distribution/`, `docs/UI-UX.md`, `docs/FRONTEND.md`, `components/Skeleton`.

**Passo 1 — Paginação (arquivo: `PublicationsPage.tsx`; ~70 min)**
A lista pede `limit: 50` e ignora `next_cursor`: itens antigos ficam inacessíveis. Use "Carregar mais" ou `useInfiniteQuery`, com o filtro na chave.
**Verifique:** teste com 120 itens: o último é alcançável.

**Passo 2 — Estados (arquivos: `PublicationsPage.tsx`, `AccountsPanel.tsx`; ~60 min)**
`Skeleton` no carregamento; estado vazio com filtro com texto próprio ("Nenhuma publicação com esses filtros") e botão "Limpar filtros"; `UnavailableCard` mostra o `reason` quando seguro.
**Verifique:** testes dos três estados.

**Passo 3 — Feedback e foco (arquivo: `PublicationActions.tsx`; ~60 min)**
Toast de sucesso ao cancelar e ao tentar de novo (chave em `locales`). Motivo do botão desabilitado em `title` ou na célula de status, sem repetir parágrafo por linha; foco visível com cor e offset por token.
**Verifique:** teste de acessibilidade (`jest-axe` se já usado no projeto) e dos toasts.

**Passo 4 — Chaves e filtros (arquivos: `shared.ts`, `PublicationsPage.tsx`; ~50 min)**
Invalidação com `project_id` na chave. Derive as opções de status e rede do schema gerado em vez de listas fixas.
**Verifique:** `pnpm typecheck && pnpm lint && pnpm test` → verde.

**Passo 5 — Fechamento (~20 min)**
**Resultado da execução (25/11/2026, por agente independente, commit `386e90c`):** paginação com `useInfiniteQuery` próprio (o `api.useInfiniteQuery` manda `cursor=0` na primeira página e o backend responderia 400), `Skeleton`, vazio com filtro e "Limpar filtros", `reason` no `UnavailableCard`, toasts, motivo do botão em `title` e `sr-only`, foco por token, chaves com `project_id`. 130 arquivos e 670 testes passando, cobertura 86,44%.
- **Não cumprido como pedido:** derivar status e rede do schema gerado é inviável, porque o backend tipa `status` e `platform` como `string` sem enum. Ficaram como constantes únicas e comentadas; derivar de verdade exige o backend expor `Literal` ou enum.
- **Não verificado:** Playwright nos temas claro e escuro (passo 5) não foi executado; o foco, o `title` e o skeleton não foram vistos no navegador. Também não há teste `vitest-axe` para `distribution`.
Playwright nos temas claro e escuro da tela · atualize o manual se algo visível mudou · commit: `fix(distribution): paginação, estados e feedback da tela Publicações`.

---

### F5-T25 · Documentação e manual: contradições e passo a passo por rede
**Branch:** `docs/f5-t25-docs-fixes` · **Tempo:** ~3 h (4 passos) · **Depende de:** F5-T13
**Leia antes:** `docs/manual/publicacoes.md`, `docs/manual/conectar-redes.md`, `docs/guias/conectar-plataformas.md`, `docs/adr/0013-oauth-relay.md`.

**Passo 1 — Cancelamento (arquivo: `docs/manual/publicacoes.md`; ~25 min)**
O manual diz que dá para cancelar publicações "agendadas na rede", mas o backend só cancela as "na fila" (409 nos demais). Corrija e remeta "Agendada na rede" ao painel da própria rede.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Passo a passo de publicar por rede (arquivo: `docs/manual/publicacoes.md`; ~70 min)**
A F5-T13 pede "conectar e publicar em cada plataforma", mas o manual traz requisitos, não o passo a passo de publicar. Atualize `conectar-redes.md`: o TikTok já tem adaptador (o texto diz "em desenvolvimento"). Confira a string "cota esgotada; reagendado para …" do manual contra a mensagem real do backend.
**Verifique:** `grep -rn "reagendado" backend/src docs/manual` → texto e mensagem coincidem.

**Passo 3 — Guia e ADR (arquivos: `docs/guias/conectar-plataformas.md`, `docs/adr/0013-oauth-relay.md`; ~40 min)**
Remova "Verificado em: [PREENCHER]" e as frases "conferido em 24/11/2026" que não puderem ser reproduzidas; deixe cada número como **Não verificado** com data. Alinhe o ADR-013 à T21.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 4 — Atualizar o plano (arquivo: `docs/PLANO-DESENVOLVIMENTO.md`; ~25 min)**
Marque `- [x]` só nas tarefas T14 a T24 que de fato fecharam, e diga no relatório o que ficou pendente.
**Resultado da execução (25/11/2026):**
- Passo 1: o manual dizia que dá para cancelar publicações "agendadas na rede"; o backend só cancela as na fila (409 nos demais). Corrigido, com a remissão ao painel da rede.
- Passo 2: o capítulo `publicacoes.md` ganhou "Publicar em cada rede, passo a passo" (matriz, conformidade, legenda com o aviso de IA, particularidades por rede). A mensagem de cota do manual passou a ser a real do backend ("cota diária esgotada; reagendado para …"; o "agendamento perdido" já batia). `conectar-redes.md` deixou de dizer "em desenvolvimento": o envio está pronto e testado com serviços simulados, mas a conexão com contas reais não foi liberada.
- Passo 3: a linha 63 do guia, que afirmava conferência em 24/11/2026, agora diz que a revisão de 25/11/2026 não conseguiu reconferir. O "Verificado em: [PREENCHER]" do topo **foi mantido de propósito**: é a seção do Google Cloud, que é ação do usuário (F0-T22).
- Passo 4: marcadas T14 a T22 e T24 e T25; a T23 e a T26 ficam abertas.
**Verifique:** `python scripts/check_docs.py` → consistente · commit: `docs(manual): correções de publicações e conexão com as redes`.

---

### F5-T26 · Verificação oficial de limites, escopos e regras (Etapa final, ação do usuário)
**Branch:** `docs/f5-t26-official-verification` · **Tempo:** ~3 h · **Depende de:** F5-T16, F5-T23
**Leia antes:** "Ações do usuário na Fase 5" no plano. **Pré-requisito:** liberar na rede da sessão os domínios `developers.tiktok.com`, `developers.facebook.com` e `docs.x.com`; sem isso o agente não abre as páginas (as três falharam com `ENOTFOUND` na revisão).
**Resultado observável:** cada número e regra abaixo tem **data e link oficial**, ou fica registrado como "Incerto". Nunca complete com palpite.

**Passo 1 — Tabela de verificação (arquivo: `docs/guias/conectar-plataformas.md`; ~90 min)**
Confira e registre, um por linha:
- cotas: TikTok 15/dia, Instagram 25 em 24 h, Facebook 10/dia, 6 req/min no `init` do TikTok;
- limites de duração, tamanho e legenda de cada rede, e as partes do upload do TikTok (5 a 64 MB, 1 a 1000);
- versão vigente da Graph API (hoje `v21.0`) e o código de erro 200 da Meta;
- escopos mínimos (TikTok `video.publish`, Instagram e Facebook, incluindo `pages_read_engagement`);
- campos de divulgação de conteúdo gerado por IA (TikTok e Meta);
- `creator_info` e `privacy_level_options` do TikTok;
- formato do `code_challenge` do TikTok (S256);
- aceitação de PKCE pela Meta;
- proporção vertical obrigatória no TikTok.
**Verifique:** nenhuma linha sem data e link, ou sem "Incerto".

**Passo 2 — Aplicar no código (~70 min)**
Para cada divergência, corrija a constante (`quota.py`, `chunks.py`, `*/publisher.py`, `GRAPH_VERSION`) e os `# TODO(F5-T26)` deixados por T16, T23 e T15. Centralize `GRAPH_VERSION` numa só constante.
**Verifique:** `grep -rn "TODO(F5-T26)" backend/src` → nenhum resultado; gate de backend.

**Passo 3 — Revisão (~20 min)**
Peça nova revisão ao `platform-compliance` com acesso às fontes · marque `- [x] **F5-T26**` · commit: `docs(guias): verificação oficial de limites e escopos das redes`.

---

## Tarefas novas da revisão (T27 a T29)

> Decididas com o usuário em 25/11/2026. São código testado com serviços simulados; a conexão com contas reais continua na Etapa final (F5-T03, F5-T08).

### F5-T27 · Rotas de início do OAuth de TikTok, Instagram e Facebook
**Branch:** `feat/f5-t27-oauth-start` · **Tempo:** ~1,5 d (5 passos) · **Depende de:** F5-T03, F5-T04, F5-T05, F5-T07
**Leia antes:** `api/oauth/relay.py` (callback genérico, `state` `<porta>.<nonce>`, consumo atômico), `api/oauth/youtube.py` (início e callback do YouTube, como modelo), `publishers/oauth.py` (porta `OAuthFlow`), `publishers/{tiktok,instagram,facebook}/auth.py`, `publishers/{tiktok,meta}_tokens.py`, `db/models/oauth_state.py`, `docs/adr/0013-oauth-relay.md`, `docs/guias/conectar-plataformas.md`.
**Resultado observável:** com os serviços das redes simulados, `POST /projects/{id}/oauth/{rede}/start` devolve a URL de autorização; o callback do relay conclui a conexão: a credencial vai cifrada ao cofre e a conta aparece em `social_accounts`. Hoje o relay responde 409 para essas redes porque `app.state.oauth_flows` está vazio.

**Passo 1 — Início da autorização (`api/oauth/start.py`; ~90 min).** `POST /api/v1/projects/{project_id}/oauth/{platform}/start` (tiktok, instagram, facebook; X fica fora). Cria o `OAuthState` (`<porta>.<nonce>`, nonce de 256 bits, TTL de 10 min, `code_verifier` de PKCE só onde a rede usa), monta a URL com o `build_authorize_url` da rede e o `redirect_uri` do relay HTTPS (configuração, nunca o loopback direto), e devolve `{authorization_url}`. A porta vem da porta efetiva do servidor (F5-T17). A rota é de projeto: usa `get_project_context`.
**Verifique:** teste com `TestClient`: o `state` gravado tem a porta certa, a URL leva `state` e `redirect_uri`, rede desconhecida dá 404 e X dá 409.

**Passo 2 — Fluxo do TikTok (`publishers/tiktok/flow.py`; ~90 min).** `TikTokFlow.complete`: troca o `code` com `exchange_code` (PKCE), grava o refresh token no cofre (`oauth_token`), cria ou atualiza a `SocialAccount` (`external_account_id` = `open_id`, `scopes`, `status="connected"`). Mensagem curta em pt-BR, sem a resposta bruta do TikTok.
**Verifique:** teste de integração com `MockTransport`: após o callback há 1 credencial cifrada (nunca o token em claro no banco) e 1 conta.

**Passo 3 — Fluxo da Meta (`publishers/meta/flow.py`; ~120 min).** Instagram e Facebook: troca do `code`, token de longa duração, e a escolha da Página ou do perfil (`list_pages`/`choose_page` no Facebook; `login_type` e `ig_user_id` no Instagram, em `account.extra`). Grava `{"access_token","expires_at"}` no formato de `meta_tokens`, com o app (`meta_app`) do projeto ou global; sem app, 409 `meta.app_not_configured`. Se houver mais de uma Página, o `start` recebe o `page_id` escolhido (guardado no pedido, com migração se precisar de coluna).
**Verifique:** teste com a Meta simulada: Facebook grava o token da Página; Instagram grava `login_type` e `ig_user_id`; o token lido por `meta_tokens` funciona.

**Passo 4 — Registro e desconexão (`api/main.py`, `api/oauth/start.py`; ~50 min).** Registra os fluxos em `app.state.oauth_flows` (hoje `{}`). Rota de desconexão por rede, no padrão do YouTube: apaga o segredo do cofre, marca a conta `disconnected`, revoga na rede onde houver endpoint e não falha se a revogação falhar.
**Verifique:** teste: o relay deixa de responder 409; desconectar apaga a credencial e a publicação pendente dessa conta falha com `publish.account_disconnected`.

**Passo 5 — Segurança e documentação (~40 min).** Testes: `state` de outra rede, expirado ou reusado é recusado; o código nunca aparece em log; `redirect_uri` fora da configuração é recusado. Atualize o guia (seção da rede) e o ADR-013 (matriz continua "Incerto" até a Etapa final).
**Verifique:** gate de backend; `python scripts/check_docs.py` → consistente.
**Fechamento:** commit: `feat(oauth): rotas de início e fluxos de TikTok, Instagram e Facebook`.
**Limite:** nada disto fala com a rede real; a matriz de redirect e o primeiro uso com conta real são da Etapa final.

**Resultado da execução (25/11/2026, por agente independente, commit `96be6a8`):**
- Feito: `POST /projects/{id}/oauth/{rede}/start` (tiktok, instagram, facebook; X 409; Instagram exige `login_type`), `POST …/oauth/{rede}/actions/disconnect`, `TikTokFlow` e `InstagramFlow`/`FacebookFlow`, `publishers/oauth_account.py` (grava a conta e o segredo no cofre), `build_flows` registrado em `app.state.oauth_flows` (o relay deixa de responder 409), coluna `oauth_states.extra` (migração `f6b2c8d4e0a3`, guarda o `login_type`), configuração `AUTOCHANNEL_OAUTH_RELAY_URL` (só HTTPS; sem ela 409 `oauth.relay_not_configured`, checado antes de gastar um pedido). ~30 testes em `test_oauth_start.py`; mutação conferida no teste de `state` de outra rede.
- **Desvio de processo:** o agente escreveu o código antes dos testes (compensou com a mutação). Os testes do relay e do login foram ajustados porque afirmavam o 409 "sem fluxo".
- **Não verificado, marcado `TODO(F5-T26)`:** endpoint de troca de código do Business Login do Instagram e o formato da resposta; campo `instagram_business_account` em `/me/accounts`; troca de código do Facebook (inferida); nome do perfil do TikTok (a conta aparece como "Conta TikTok"); revogação remota ao desconectar; escopos das contas Meta ficam vazios. Nada disto foi exercitado com rede real.
- **Decisão de produto pendente:** o Facebook conecta **todas as Páginas** que a Meta devolver em `/me/accounts`, sem escolha de `page_id`.
- Validação local: `ruff`, `mypy` limpos; testes de OAuth, login e migrações passando (79).

---

### F5-T28 · Soltar o lock de escrita do SQLite no refresh de token
**Branch:** `refactor/f5-t28-token-lock` · **Tempo:** ~1 d (4 passos) · **Depende de:** F5-T22
**Leia antes:** `db/engine.py` (`BEGIN IMMEDIATE` em toda transação), `publishers/youtube/tokens.py`, `publishers/tiktok/tokens.py`, `publishers/meta_tokens.py`, `pipeline/publish.py` (`_access_token`), e os chamadores de `access_token_for` (`pipeline/engagement.py`, `pipeline/analytics.py`, `pipeline/revenue.py`, `pipeline/youtube_account_data.py`).
**Resultado observável:** durante o HTTP do refresh, outro escritor (outro job, a API) grava sem esperar o `busy_timeout` de 5 s.

**Passo 1 — Teste que falha.** Um provedor de token simulado com um HTTP lento (espera um evento) enquanto outro escritor grava com outra sessão; hoje a segunda gravação estoura com `database is locked`. Um teste por provedor (YouTube, TikTok, Meta).
**Passo 2 — Padrão ler, soltar, HTTP, gravar.** Em cada provedor: lê o cofre e a conta para valores simples (credencial, projeto, id), **termina a leitura soltando a transação sem descartar escritas de quem chamou**, faz o HTTP, e só depois grava (revogação da conta, refresh rotacionado do TikTok) numa transação curta. Como os outros fluxos chamam estas funções em sessões compartilhadas, a abordagem precisa de um parâmetro explícito (por exemplo, uma fábrica de sessão curta para o cofre) em vez de `rollback` na sessão recebida.
**Passo 3 — Chamadores.** Migre o `pipeline/publish.py` primeiro; os demais ficam compatíveis (sem mudança de comportamento) e o teste de cada um continua verde.
**Passo 4 — Fechamento.** Atualize o limite registrado na ficha da F5-T22. Gate de backend. Commit: `refactor(tokens): refresh de token sem segurar o lock de escrita`.

**Resultado da execução (25/11/2026):**
- Em vez de `rollback` na sessão recebida (que descartaria escritas pendentes dos outros fluxos), os provedores ganharam um modo **opcional** `session_factory`. Nele: leitura do cofre numa sessão curta que fecha, HTTP sem sessão aberta, gravação (refresh rotacionado do TikTok, token renovado do Instagram, revogação da conta) noutra sessão curta. Sem a fábrica o comportamento é o de antes.
- `publishers/account_ref.py` (`AccountRef`, `TokenAccount`, `ref_of`) carrega os dados da conta sem depender de uma sessão aberta. `pipeline/publish.py::_access_token` aceita `session=None` (modo novo) e é usado pelo envio e pelo `publish.poll`.
- Testes em `test_token_lock.py`: YouTube, TikTok (inclui o refresh rotacionado gravado) e Instagram (renovação e revogação), cada um com um HTTP simulado que grava por outra sessão durante o refresh; um teste de contraste mostra que passar a própria sessão ainda segura o lock (`database is locked`), como esperado. Suíte completa com FFmpeg real: 2168 passando.
- **Decisão (25/11/2026): não migrar os chamadores restantes** (`engagement`, `analytics`, `revenue`, `strategy/keywords`, `strategy/monetization`). Neles o token é lido no meio da mesma transação que reserva cota e grava o resultado; soltar o lock exigiria reescrever a transação de cada job, com risco para a idempotência da reserva de cota. São jobs em segundo plano e de baixa frequência (diários), então o custo e o risco superam o ganho. Reavaliar se algum deles passar a competir com o envio por `database is locked` (sintoma: `OperationalError` no log do worker).

---

### F5-T29 · Tela: conectar e desconectar TikTok, Instagram e Facebook
**Branch:** `feat/f5-t29-connect-ui` · **Tempo:** ~1 d (4 passos) · **Depende de:** F5-T27
**Leia antes:** `frontend/src/features/` das Configurações do projeto (Contas conectadas, onde hoje há "Conectar o YouTube"), `docs/UI-UX.md`, `docs/FRONTEND.md`, `docs/manual/conectar-redes.md`.
**Resultado observável:** em Configurações do Projeto › Contas conectadas há **Conectar** e **Desconectar** para TikTok, Instagram e Facebook, com o estado da conexão.
**Passo 1:** botão **Conectar** chama `POST …/oauth/{rede}/start` e abre a URL no navegador; a tela acompanha o estado (SSE ou nova consulta ao voltar). **Passo 2:** estados (conectando, conectada, expirando, revogada, erro) com texto e ícone, nunca só cor. **Passo 3:** **Desconectar** com confirmação. **Passo 4:** manual (`conectar-redes.md`) deixa de dizer que nenhuma conta pode ser conectada, se a T27 estiver na `main`; testes de comportamento; `pnpm lint && pnpm typecheck && pnpm test`.
**Fechamento:** commit: `feat(settings): conectar e desconectar TikTok, Instagram e Facebook`.

**Resultado da execução (25/11/2026, agente independente, commit `635e013`):**
- Feito: `features/publishing/NetworkConnectionCard.tsx` e `useNetworkConnection.ts`; `ConnectedAccounts.tsx` mostra o YouTube mais os cartões de TikTok, Instagram e Facebook (o X não aparece). Estado em texto com ícone (`aria-live`), **Conectar** só abre a URL se for https e de um host esperado da rede (TikTok `www.tiktok.com`, Facebook `www.facebook.com`, Instagram `www.instagram.com` ou `www.facebook.com`), seletor do tipo de login do Instagram (sem escolha, nem chama o backend), polling de 2 s com timeout de 5 min e **Tentar de novo**, mensagens específicas para `relay_not_configured` e app não configurado, **Desconectar** com confirmação, **Reconectar** quando expirando, revogada ou com erro. Manual atualizado.
- Testes: 41 casos novos em `NetworkConnectionCard.test.tsx` (inclui axe e a ausência de segredos na tela). Verificado por mim: `pnpm lint` e `pnpm typecheck` limpos, **133 arquivos e 721 testes passando**.
- **Não feito / não verificado:** Playwright e a tela no navegador (foco, `title` e skeleton nos dois temas); OAuth com contas reais (Etapa final). Os textos `accounts.instagram.loginType.*.hint` são neutros e não escolhem um tipo de login padrão (a nota do spike F5-T05 diz que o app não escolhe): **revisar o texto**.
- O texto de confirmação de desconexão diz que o app só apaga o acesso local e que a revogação na rede é manual (o backend tem `TODO(F5-T26)` para a revogação remota).


---

## Correções adicionais da revisão (T30 a T32)

> Itens levantados no fechamento da revisão e feitos a pedido do usuário em 25/11/2026.

### F5-T30 · `status` e `platform` como valores fechados na API
**Branch:** `refactor/f5-t30-closed-values` · **Depende de:** F5-T24
**Problema:** o backend tipava `status` e `platform` como `string`, então o schema gerado não tinha enum e a tela mantinha listas fixas duplicadas.
**Feito (backend):** `NetworkPlatform`, `PublicationStatus` e `AccountStatus` (`Literal`) em `domain/distribution.py`, usados em `PublicationRowOut`, `AccountOut`, `UnavailableOut` e nos filtros de `GET /publications` (valor desconhecido agora dá 422, não lista vazia). Testes: filtros inválidos e o `app.openapi()` expondo os enums (`test_publications_ui.py`).
**Feito (frontend, agente independente, commit `40395b1`):** `Platform` e `PublicationStatus` derivados de `components['schemas']['PublicationRowOut']`; cada valor tem um `as const satisfies Record<Union, string>` com a chave do rótulo (os textos ficam em `pt-BR.json`), então um valor novo do backend quebra o typecheck até ganhar rótulo. Filtro vindo da URL que não é do schema (`?platform=myspace`) é ignorado (`parsePlatform`, `parseStatus`). Testes: opções derivadas, filtro inválido e acessibilidade (axe) da tela Publicações.

### F5-T31 · "Tentar de novo" reabre a produção já publicada
**Branch:** `fix/f5-t31-reopen-production` · **Depende de:** F5-T19
**Problema:** tentar de novo uma publicação depois de a produção já estar `PUBLISHED` deixava a produção como publicada com uma publicação na fila.
**Feito:** evento `reopen_distribution` (`PUBLISHED` → `PUBLISHING`, sem jobs) e `distribution_state.reopen_if_closed`, chamado pelo `retry`; o fim do envio a fecha de novo. Testes: a máquina de estados, a API (produção `PUBLISHED` volta a `PUBLISHING`; produção em outro estado não muda) e mutação conferida. ARQUITETURA §4.2 atualizada.

### F5-T32 · Unificar o que Instagram e Facebook duplicavam
**Branch:** `refactor/f5-t32-meta-common` · **Depende de:** F5-T20
**Feito:** `publishers/meta/common.py` (`require_numeric_id`, `stream_file`, `STREAM_BLOCK_BYTES`) no lugar das cópias em cada publisher; teste direto do módulo.
**Defeito achado no caminho:** a validação dos ids da Graph usava `\d`, que no Python aceita dígitos Unicode (por exemplo `١٢٣`); agora é `[0-9]`. O mesmo ajuste no `Range` do `temp_url`. Não permitia travessia de caminho, mas contrariava a regra "só dígitos".

---

### F5-T33 · Escolher a Página do Facebook no app
**Branch:** `feat/f5-t33-facebook-page-choice` · **Depende de:** F5-T27, F5-T29
**Decisão do usuário (25/11/2026):** em vez de conectar todas as Páginas que a Meta devolve, o app lista as Páginas depois do consentimento e conecta só a escolhida.
**Problema:** hoje o `FacebookFlow` cria uma conta (com o token da Página) para **cada** Página de `/me/accounts`; todas viram contas publicáveis na matriz e o app guarda o token de todas.
**Desenho:**
1. `FacebookFlow.complete` troca o código e lista as Páginas, mas **não cria conta**. Guarda a lista (com o token de cada Página) **cifrada no cofre** como um segredo pendente do projeto, com validade curta (10 min, dentro do payload), e devolve a mensagem "Escolha a Página no app".
2. `GET /projects/{id}/oauth/facebook/pending-pages` devolve só `{page_id, name}` (nunca token); sem pendência ou expirada, 409 `oauth.no_pending_selection`.
3. `POST /projects/{id}/oauth/facebook/select-page` com `{page_id}` cria a conta a partir do token daquela Página e **apaga o segredo pendente** (inclusive os tokens das outras Páginas); `page_id` fora da lista, 422. A pendência expirada é apagada.
4. Frontend: depois de conectar, o cartão do Facebook mostra a lista de Páginas (seleção por rádio) com **Conectar esta Página**; **Cancelar** apaga a pendência. Textos em pt-BR, estados com texto e ícone, acessível.
**Testes:** o fluxo com a Meta simulada (nenhuma conta criada antes da escolha; escolher cria uma só e apaga o pendente; id fora da lista é recusado; pendência expirada; isolamento por projeto; segredo nunca na resposta nem no log), e o componente (lista, escolha, cancelar, expirada).
**Limite:** continua sem rede real; o `/me/accounts` e os campos usados são os mesmos já marcados `TODO(F5-T26)`.

**Resultado da execução (25/11/2026, agente independente, commits `7200dcd`, `b0f0ed5`, `3d71953`):**
- Backend: `publishers/meta/pending_pages.py` (`store_pending`, `load_pending`, `clear_pending`; provedor `facebook_pending_pages` no cofre, escopo do projeto, validade de 10 min conferida ao ler, `repr=False` nos tokens). `FacebookFlow.complete` não cria mais conta: guarda as Páginas e pede a escolha no app; sem Páginas, `oauth.no_facebook_page`. Rotas `GET …/oauth/facebook/pending-pages` (sem token; 409 `oauth.no_pending_selection`), `POST …/select-page` (cria a conta de uma Página, apaga a pendência com os tokens das outras; 422 `oauth.page_not_pending`) e `POST …/cancel-selection` (idempotente). 12 testes em `test_oauth_facebook_selection.py`; o teste antigo "conecta todas as Páginas" foi adaptado. Mutação de segurança conferida (sem o filtro de projeto, o teste de isolamento falha).
- Frontend: lista de Páginas (`fieldset` com rádio), **Conectar esta Página** e **Cancelar**, estado de escolha expirada, erros; 6 testes novos incluindo axe.
- Verificado por mim na árvore integrada: backend (api, publishers, db, unit) **1839 testes passando**, frontend **796 testes em 138 arquivos passando**, `ruff`, `mypy`, `check_docs` e o schema OpenAPI sem drift.
- **Limites:** (a) a pendência é um registro no cofre e aparece em `GET /projects/{id}/credentials` (rótulo "Páginas do Facebook pendentes", sem payload); escondê-la exigiria mexer em `api/credentials`; (b) uma pendência expirada que ninguém consulta fica cifrada no cofre até a próxima leitura ou nova conexão; (c) **não verificado** com a Meta real que `/me/accounts` se restringe às Páginas liberadas no diálogo (`TODO(F5-T26)`); (d) o Instagram continua conectando todos os perfis; (e) a tela não foi vista no navegador.


---

## Incidente de integração (25/11/2026): duas cabeças de migração em `main`

- **O que aconteceu:** o #95 (F5, `quota_consumed_at`, revisão `e5a1f7c3b9d2`) e o #98 (F4, backfill de `publications.published_at`, revisão `e5a9c3b7d1f2`) criaram migrações **em paralelo** a partir de `d41e8a5c7b92`. Cada uma passou sozinha; juntas deixaram o `main` com **duas cabeças**, e `alembic upgrade head` falha com "Multiple head revisions". Como o app migra o banco ao subir, o `main` não iniciava com um banco novo. O CI desligado (sem cota do Actions) não podia pegar isso.
- **Correção:** migração de fusão `776d4c5cf4e4` (sem mudança de schema), conferida aplicando todo o histórico do zero até ela.
- **Prevenção:** `tests/unit/test_single_migration_head.py` falha com a mensagem do comando de fusão se houver mais de uma cabeça (conferido: com a fusão removida, o teste falha).
- Na mesma integração: `youtube/tokens.py` precisou juntar a revogação com a purga de dados da API do Google do #98 (`_revoke_and_purge`, nos dois modos de sessão), e um teste do #98 tinha um erro de `mypy` (`read.metrics`), corrigido.
