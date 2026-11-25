# Modelo de dados (inicial)

> Status: v0.2. Banco: **SQLite em modo WAL** (ADR-002). Os tipos abaixo são **lógicos** e seguem as regras de portabilidade de ARQUITETURA §1.3: `JSONB`/`TEXT[]` → `JSON`, `UUID` → `Uuid`, `BYTEA` → `LargeBinary`, datas sempre em UTC. Todas as tabelas têm `id UUID` (v7, ordenável), `created_at` e `updated_at`, exceto onde indicado.
> Convenção: nomes em inglês, `snake_case`, plural. Toda tabela de domínio tem `project_id`, e as consultas da API são sempre filtradas por projeto.

## 1. Diagrama entidade-relacionamento

```mermaid
erDiagram
  PROJECTS ||--o{ SOCIAL_ACCOUNTS : conecta
  PROJECTS ||--|| BRAND_KITS : usa
  PROJECTS ||--o{ VOICE_PROFILES : define
  PROJECTS ||--o{ SERIES : organiza
  PROJECTS ||--o{ IDEAS : gera
  SERIES ||--o{ IDEAS : agrupa
  IDEAS ||--o| PRODUCTIONS : vira
  PRODUCTIONS ||--o{ SCRIPTS : versiona
  SCRIPTS ||--o{ SCENES : contem
  PRODUCTIONS ||--o{ VOICEOVERS : narra
  PRODUCTIONS ||--o{ TIMELINE_DRAFTS : edita
  TIMELINE_DRAFTS ||--o{ RENDERS : origina
  PRODUCTIONS ||--o{ AUDIO_MASTERS : mixa
  AUDIO_MASTERS ||--o{ RENDERS : sincroniza
  PRODUCTIONS ||--o{ RENDERS : renderiza
  RENDERS ||--o{ RENDER_SEGMENTS : compoe
  SCENES ||--o{ RENDER_SEGMENTS : origina
  PRODUCTIONS ||--o{ THUMBNAILS : tem
  PRODUCTIONS ||--o{ SEO_METADATA : tem
  PRODUCTIONS ||--o{ APPROVALS : recebe
  PRODUCTIONS ||--o{ PUBLICATIONS : distribui
  SOCIAL_ACCOUNTS ||--o{ PUBLICATIONS : publica_em
  PUBLICATIONS ||--o{ COMMENTS : recebe
  COMMENTS ||--o{ COMMENT_REPLIES : responde
  PUBLICATIONS ||--o{ ANALYTICS_SNAPSHOTS : mede
  PROJECTS ||--o{ ASSETS : armazena
  PROJECTS ||--o{ STRATEGY_REPORTS : analisa
  PROJECTS ||--o{ MONETIZATION_LINKS : cadastra
  PROJECTS ||--o{ REVENUE_ENTRIES : fatura
  PUBLICATIONS ||--o{ REVENUE_ENTRIES : rende
  MONETIZATION_LINKS ||--o{ REVENUE_ENTRIES : origina
  PROJECTS ||--o{ JOBS : enfileira
  RENDER_AGENTS ||--o{ JOBS : executa
  PROJECTS ||--o{ USAGE_RECORDS : consome
  PROJECTS ||--o{ BUDGETS : limita
  CREDENTIALS ||--o{ SOCIAL_ACCOUNTS : autentica
```

## 2. Entidades

### 2.1 Identidade e escopo

**users**: **linha única** (usuário local; ADR-012). Campos: `name`, `theme` (`light`/`dark`/`system`), `locale`, `login_enabled BOOL` (**padrão `false`**), `password_hash NULL` (argon2id), `recovery_code_hash NULL`, `auto_lock_minutes SMALLINT` (padrão 30), `failed_attempts SMALLINT`, `locked_until NULL`, `password_changed_at NULL`, `tour_completed_at NULL`, `help_seen JSON` (capítulos da ajuda já vistos). Sem e-mail nem papéis.

**sessions**: só usadas com `login_enabled = true` (e sempre no painel F6). `token_hash`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at NULL`. "Encerrar sessão" revoga a linha; desligar o login apaga todas.

**projects** (= canal): `name`, `slug UNIQUE`, `niche`, `description`, `language` (ex.: `pt-BR`), `timezone`, `audience`, `tone_of_voice`, `accent_color`, `automation_level SMALLINT` (0–3), `status` (`active`/`paused`/`archived`). O orçamento fica em `budgets` (§2.5).
Exclusão de projeto é física e em cascata (UI-UX §6.1); não há estado `deleted`.

> `project_members` e papéis (owner/editor/viewer) foram **removidos** do escopo atual. Só voltam se a F6 expuser um painel online com mais de um usuário.

### 2.2 Configuração e segredos

**settings**: configuração em camadas.
`scope_type` (`global`/`project`/`production`), `scope_id UUID NULL`, `namespace` (`ai`, `voice`, `video`, `audio`, `schedule`, `render`, `storage`…), `value JSONB`, `version INT`, `updated_by`. Em SQLite os NULLs são distintos, então a unicidade do escopo global (`scope_id` nulo) vem de um **índice único parcial** (`ux_settings_global_namespace`, `WHERE scope_id IS NULL`), além do `UNIQUE(scope_type, scope_id, namespace)`.
Cada namespace declara os **escopos aceitos** no seu schema. Exemplos: `ai`, `voice` e `video` aceitam global, projeto e produção; `video_gen` aceita **só global e projeto**, porque a escolha por produção é feita por cena (`scenes.visual_source` e `scenes.video_gen_provider`); `render` e `storage` aceitam só global. Um override fora do escopo é rejeitado na API.
Exemplo do namespace `video_gen`: `{"enabled": false, "preferred": ["comfyui", "veo"], "auto_scenes": ["hook"], "auto_paid": false, "timeout_min": 15, "comfyui": {"url": "http://127.0.0.1:8188", "workflow": "wan22_5b_t2v@v1", "resolution": "720p"}, "veo": {"model": "<nome do modelo>", "resolution": "720p", "aspect": "16:9", "clip_seconds": 5, "audio": false, "price_per_second_usd": 0.05, "max_seconds_per_production": 10, "monthly_cap_usd": 5}}`. O preço (`veo.price_per_second_usd`, sempre > 0) é a única fonte do custo e é editável porque muda com frequência; confira na página oficial. `price_per_second_usd` e `monthly_cap_usd` na raiz do namespace são só leitura (espelho de `veo.*`, para a UI). `auto_paid` (padrão `false`) é o opt-in para a regra automática escolher o Veo; `timeout_min` fica abaixo do timeout do job (60 min). O teto efetivo é resolvido na hora da checagem (projeto vence global) e, sem teto, provedor pago é recusado.
`UNIQUE(scope_type, scope_id, namespace)`. O valor efetivo é o *deep merge* sistema → global → projeto → produção, calculado na aplicação e validado por um schema Pydantic por namespace.

> Nota (F0-T12): no escopo global `scope_id` é **nulo**. Em SQLite, `NULL` é distinto na restrição `UNIQUE`, então a unicidade do global é garantida no serviço (`SettingsService`, consulta com `IS NULL`), não só pelo índice. A resolução é campo a campo (não *deep merge* de objetos aninhados).

**credentials**: `scope_type` (`global`/`project`), `scope_id`, `provider` (`gemini`, `openai_compat`, `elevenlabs`, `pexels`, `google_oauth_client`, `youtube`, `tiktok`, `meta`, `x`…), `kind` (`api_key`/`oauth_token`/`oauth_client`), `label`, `encrypted_payload BYTEA`, `encrypted_dek BYTEA`, `key_version INT`, `last4`, `scopes TEXT[]`, `expires_at`, `last_validated_at`, `status`.

**prompt_templates**: `scope_type`, `scope_id`, `kind` (`ideation`, `series`, `script_long`, `script_short`, `image_prompt`, `seo_youtube`, `seo_tiktok`, …, `thumbnail_text`, `retention_analysis`, `comment_reply`, `guardrail_check`), `name`, `version`, `system_prompt TEXT`, `user_template TEXT`, `output_schema JSONB`, `variables JSONB`, `is_active`. `UNIQUE(scope_type, scope_id, kind, name, version)`.

**video_templates**: `scope_type`, `scope_id`, `name`, `aspect` (`16:9`/`9:16`/`1:1`), `spec JSONB` (resolução, fps, estilo de legenda, transições, Ken Burns, intro/outro, política de trilha e ducking, marca d'água).

**thumbnail_templates**: `scope_type`, `scope_id`, `name`, `layers JSONB` (fundo, overlay, textos, logo; fontes e cores via tokens do brand kit).

**brand_kits**: `project_id UNIQUE`, `colors JSONB`, `fonts JSONB` (ver abaixo), `logo_asset_id`, `watermark_asset_id`, `intro_asset_id`, `outro_asset_id`, `guidelines TEXT` (injetado nos prompts).

**brand_kits.fonts, chave `caption`** (fonte da legenda, lida em `render/captions.py`): texto com o **nome da família** da fonte (ex.: `"Montserrat"`), de 1 a 64 caracteres: letras, dígitos, espaço, `-`, `_` e `.`, começando por letra ou dígito (espaços nas pontas são removidos). Não é ref a asset. Ausente, vazia, não texto ou fora desse formato: usa a fonte padrão da legenda, campo a campo (as cores seguem a própria regra). Nome bem formado de fonte não instalada passa na validação e o libass troca por uma fonte padrão do sistema, sem falhar o render. O brand kit não instala a fonte. `colors.text` (`#RRGGBB`) é a cor da legenda, com o mesmo fallback.

**voice_profiles**: `project_id`, `name`, `provider`, `voice_id`, `language`, `rate`, `pitch`, `style`, `is_default`.

**webhooks**: `scope_type`, `scope_id`, `url`, `events TEXT[]`, `encrypted_secret`, `is_active`, `last_status`.

### 2.3 Conteúdo e produção

**series**: `project_id`, `name`, `description`, `playlist_refs JSONB` (ID da playlist por plataforma), `position`, `auto_playlist BOOL` (cria/usa playlist automaticamente; F3-T08).

**ideas**: `project_id`, `series_id NULL`, `title`, `angle`, `rationale`, `keywords TEXT[]`, `source` (`ai`/`trend`/`manual`), `score NUMERIC`, `status` (`new`/`approved`/`rejected`/`used`), `created_by_job_id`.

**productions**: unidade de trabalho que vira um vídeo. Equivale ao `VideoProject` da spec original.
`project_id`, `idea_id`, `series_id`, `working_title`, `status` (ver máquina de estados em ARQUITETURA §4.2), `failed_step`, `current_script_id`, `selected_thumbnail_id`, `target_duration_s`, `formats TEXT[]` (`long_16x9`, `short_9x16`), `automation_level_override`, `cost_usd NUMERIC` (acumulado), `locked_by`, `archived_at`, `status_before_archive NULL` (estado para o *restore*).
Arquivar = estado `ARCHIVED` (reversível). Excluir = remoção física, permitida só para produções arquivadas, em cascata sobre scripts, cenas, voiceovers, renders, thumbnails, seo_metadata, approvals e assets exclusivos (UI-UX §6.1). `publications` de vídeos já publicados ficam registradas no `audit_logs`.
Índices: `(project_id, status)`, `(project_id, updated_at DESC)`.

**scripts** (versionado, imutável): `production_id`, `version`, `kind` (`long`/`short`), `parent_script_id` (o short deriva do long), `content JSONB` (`hook`, `summary`, `cta`, `disclaimer`), `guardrail_report JSONB` (`severity`, `findings[]`), `model`, `prompt_template_id`, `prompt_version`, `tokens_in`, `tokens_out`. `UNIQUE(production_id, kind, version)`.

**scenes**: `script_id`, `position`, `section` (`hook`/`summary`/`body`/`cta`), `narration_text`, `caption_text`, `visual_source` (`stock`/`ai_image`/`ai_video`/`upload`), `visual_query_en`, `visual_prompt`, `video_prompt`, `video_gen_provider NULL` (`comfyui`/`veo`; nulo = padrão do projeto), `target_duration_s`, `asset_override_id NULL`, `resolved_asset_id NULL` (clipe escolhido pelo `assets.resolve`; FK para `assets` desde a F1-T11 (migração 0015)), `poster_asset_id NULL` (pôster do storyboard, frame do clipe; F1-T14, migração 0021), `locked BOOL`, `content_hash` (hash dos campos que afetam o render).

**voiceovers**: `production_id`, `script_id`, `voice_profile_id`, `provider`, `audio_asset_id NULL` (a concatenação é o áudio mestre), `scene_audio JSONB` (`[{scene_id, asset_id, duration_s}]`), `word_timings JSONB` (`[{w, start, end, scene}]`), `duration_s`, `characters`, `content_hash`.

**assets**: `project_id`, `kind` (`video`/`image`/`audio`/`music`/`font`/`subtitle`/`segment`/`render`/`thumbnail`/`logo`), `storage_backend` (`local`/`s3`), `storage_key`, `mime`, `size_bytes`, `sha256`, `duration_s`, `width`, `height`, `source JSONB` (`provider`, `external_id`, `url`, `author`, `license`, `attribution_required`), `retention` (`permanent`/`until_published`/`ephemeral`), `expires_at`.
`UNIQUE(project_id, sha256)` para deduplicar.

**timeline_drafts**: documento editável do editor de timeline (versionado; o render congela uma cópia).
`production_id`, `variant`, `version`, `document JSONB` (mesmo formato da Timeline, mais as trilhas `texts[]` e `transitions[]`, o volume por clipe, `scene_offset` e `scene_frames` por clipe, `base_scenes` (`[[scene_id, quadros]]` da narração de onde o rascunho nasceu) e `source_render_id`; ADR-019), `based_on_script_id`, `based_on_voiceover_id`, `manual_edits JSONB` (pilhas de desfazer/refazer, em que cada inversa é só o delta para o documento anterior (`{"op": "patch"}`), até 200 entradas e 1 MB de JSON, e `base_log`, as operações aplicadas sobre o render de origem, que o *rebase* reaplica; restaurar uma versão leva o `base_log` dela), `edited_by`, `is_current BOOL`.
`UNIQUE(production_id, variant, version)`. O desfazer/refazer usa as operações; o autosave cria uma nova versão a cada N operações ou depois de uma pausa de 30 s na edição (medida desde a última operação, `updated_at`).

**renders**: `production_id`, `timeline_draft_id`, `variant` (`long_16x9`/`short_9x16`), `version`, `timeline JSONB` (EDL congelada), `timeline_hash`, `status` (`pending`/`rendering`/`done`/`failed`), `output_asset_id`, `duration_s`, `backend` (`agent`/`lambda`/`inline`), `agent_id`, `render_seconds`.

**render_segments**: `render_id`, `kind` (`scene`/`junction`), `scene_id NULL`, `from_scene_id NULL`, `to_scene_id NULL` (junção), `position`, `frame_count`, `segment_hash`, `asset_id`, `status`. Índice em `segment_hash` para reaproveitar segmentos entre versões.
> **Regra do `segment_hash` (ADR-004, ARQUITETURA §4.4):** `H(insumos visuais da cena, cues de legenda locais, frame_count, transição de entrada e de saída, perfil de render, versão do FFmpeg do ffmpeg.lock)`. O perfil inclui a cor de saída (BT.709, faixa `tv`) e a versão da receita de cor (`COLOR_RECIPE_VERSION`): mudar a receita invalida todos os segmentos uma vez. É **independente de posição**: o início absoluto e a `position` **não** entram no hash, então mover, aparar outra cena ou inserir cena antes não invalida o segmento. Para `kind = junction`, os insumos são os trechos finais de `from_scene_id` e iniciais de `to_scene_id` mais a transição.

**audio_masters**: `production_id`, `variant`, `voiceover_id`, `music_asset_id`, `mix_params JSON` (ducking, loudnorm, `base_scenes` da narração atual, `narration_key` e `edit`: o que o rascunho do editor pede ao mestre, com `pieces` quando cortes ou ordem mudaram; ADR-019), `asset_id`, `duration_s`, `scene_boundaries JSON` (`[{scene_id, start_s, end_s, start_frame, frame_count}]`, mais `clip_id` quando o mestre foi remontado por clipe), `content_hash`.

**thumbnails**: `production_id`, `variant_index`, `template_id`, `text`, `base_asset_id`, `asset_id`, `is_selected`.

**seo_metadata**: `production_id`, `platform`, `version`, `title`, `description`, `tags TEXT[]`, `hashtags TEXT[]`, `category`, `language`, `made_for_kids BOOL`, `synthetic_content BOOL` (divulgação de conteúdo alterado/sintético), `affiliate_block BOOL`, `extra JSONB`.

**approvals** (F1-T26a): `project_id`, `production_id`, `stage` (`idea`/`script`/`final`/`publication`/`comment_reply`), `decision` (`approved`/`rejected`/`changes_requested`), `user_id NULL`, `comment`, `snapshot JSON` (o que foi aprovado: `script_id` e `script_version` no roteiro, `idea_id` na ideia). Gravada por `apply_event` na mesma transação da transição: `approve_idea`→`idea`, `approve_script`→`script`, `schedule`/`export`→`final`.

### 2.4 Distribuição e engajamento

**social_accounts**: `project_id`, `platform` (`youtube`/`tiktok`/`instagram`/`facebook`/`x`), `external_account_id`, `handle`, `display_name`, `credential_id`, `oauth_client_credential_id NULL` (cliente OAuth próprio do projeto), `capabilities JSONB` (ex.: `{public_post:false, native_schedule:true}`), `status` (`connected`/`expiring`/`error`/`revoked`/`disconnected`; desconectar apaga o segredo do cofre e mantém a linha, porque as publicações apontam para ela), `quota JSONB`.

**oauth_states** (F1-T23): `state` (PK, aleatório de uso único), `project_id`, `platform`, `code_verifier` (PKCE), `created_at`, `expires_at` (10 min), `used_at NULL`, `extra JSON` (dados do pedido que a troca precisa e o retorno não traz, hoje o `login_type` do Instagram; nunca segredo; migração `f6b2c8d4e0a3`). Fluxo OAuth pendente; o callback consome o `state` de forma atômica e linhas usadas ou vencidas são apagadas no próximo início de conexão.

**publications** (F1-T24a): `project_id`, `production_id`, `social_account_id`, `platform`, `format` (hoje só `long`), `status` (`queued`/`uploading`/`scheduled_remote`/`private_unaudited`/`uploaded`/`failed`), `scheduled_at`, `published_at TIMESTAMPTZ NULL` (data real em que o vídeo entrou no ar, UTC: `now` ao confirmar `uploaded`, ou o `publishAt` quando fica `scheduled_remote`; é a âncora da coleta do analytics (F4-T01). Nulo em publicações anteriores à F4-T01 e enquanto não há vídeo no ar: essas linhas não são coletadas e o resultado de `analytics.schedule` conta o motivo em `skipped.no_published_at`; migração `2417148b3f1a`), `use_native_schedule BOOL`, `external_id NULL` (id do vídeo na plataforma), `url`, `last_error` (aviso ou erro, sem segredos), `quota_units_used`, `quota_consumed_at TIMESTAMPTZ NULL` (F5-T22: instante em que o envio novo passou a ocupar a cota da conta, UTC, gravado uma vez; é a fonte da janela móvel de 24 h do Instagram e do dia do TikTok e do Facebook. Nulo em linhas anteriores: a leitura usa `updated_at`; migração `e5a1f7c3b9d2`), `upload_state JSON NULL` (`{"session_uri", "bytes_sent"}`: sessão de upload retomável, apagada após o envio; a chave `quota_reserved` marca a cota do YouTube já reservada numa tentativa anterior, F5-T18), `comments_disabled BOOL` (F3-T07a: `commentsDisabled` do YouTube; a coleta de comentários pula o vídeo), `UNIQUE(production_id, social_account_id, format)`.
> **Pendência:** o desenho previa `render_id`, `thumbnail_id` e `seo_metadata_id` congelados na publicação. Hoje o job usa o render, o SEO e a thumbnail mais recentes no momento do upload. Congelar esses ids vem numa tarefa própria.

**comments**: `project_id`, `publication_id`, `platform`, `external_id UNIQUE per platform`, `parent_external_id`, `author_name`, `author_external_id`, `text`, `published_at`, `like_count`, `risk_flags JSON` (lista de `health`, `crisis`, `abuse`, `spam`; vazia = sem risco), `status` (`new`/`drafted`/`approved`/`replied`/`ignored`/`flagged`). Texto guardado puro, nunca como HTML. `UNIQUE(platform, external_id)` (F3-T07a).

**comment_replies** (F3-T07b): `project_id`, `comment_id`, `draft_text`, `final_text NULL`, `model`, `status` (`draft`/`approved`/`sent`/`failed`), `approved_by`, `external_id`, `sent_at`, `last_error`. Só `approved` é enviado; `final_text` é o texto aprovado.

**analytics_snapshots** (ao desconectar a conta do YouTube, as linhas das publicações dela são apagadas na mesma transação, `pipeline/youtube_account_data.py`): `publication_id`, `captured_at`, `window` (`d1`/`d7`/`d28`), `views`, `watch_time_min`, `avg_view_duration_s`, `avg_view_pct`, `impressions`, `ctr`, `likes`, `comments`, `shares`, `subs_gained`, `retention_curve JSON`, `est_revenue_usd NULL`. constraint única `uq_analytics_publication_window` em `(publication_id, window)` (F4-T01); a gravação é um `INSERT ... ON CONFLICT (publication_id, window) DO UPDATE`, atômico, sem select antes. As janelas gravadas hoje são `d1`/`d7`/`d28`.

**strategy_reports**: `project_id`, `kind` (`keywords`/`posting_times`/`hooks_ctas`/`monetization`/`retention_insights`/`compliance`), `period`, `content JSONB`, `model`, `applied BOOL`.

**monetization_links**: `project_id`, `name`, `url`, `network` (`amazon`/`hotmart`/…), `tags TEXT[]`, `disclosure_text`, `is_active`, `clicks NULL`.

**revenue_entries**: entradas de receita para o painel de monetização (tarefas F4-T10 a F4-T13). Ao desconectar a conta, apagam-se as entradas automáticas (`youtube_api`, `studio_csv`) das publicações dela; a receita do canal (sem publicação) só é apagada quando a conta é a última conta do YouTube conectada do projeto, porque a tabela não guarda a conta de origem. Lançamentos `manual` e dados de outras contas são preservados. A exclusão é registrada em auditoria (`youtube.analytics.purge`, só com as contagens).
`project_id`, `source` (`youtube_api`/`studio_csv`/`manual`), `stream` (`ads`/`youtube_premium`/`memberships`/`super_chat`/`affiliate`/`sponsorship`/`digital_product`/`other`), `platform NULL`, `publication_id NULL` (receita por vídeo), `monetization_link_id NULL`, `occurred_on DATE`, `amount NUMERIC`, `currency`, `amount_usd NUMERIC` (convertido com `fx_rate` informado), `fx_rate NUMERIC NULL`, `is_estimated BOOL` (dados do YouTube são estimativas revisadas por alguns dias), `metrics JSON NULL` (`cpm`, `playback_based_cpm`, `monetized_playbacks`, `ad_impressions`, `gross_revenue`), `note`, `imported_at`.
`UNIQUE(project_id, source, stream, occurred_on, publication_id)` para reimportar sem duplicar. Em SQLite, `publication_id` nulo (receita do canal) não é protegido pela UNIQUE: a unicidade desse caso é garantida no serviço (`pipeline/revenue.py`, consulta com `publication_id IS NULL`). `amount_usd` fica nulo quando a moeda não é USD e não há `fx_rate` informado. Migração `4c0f201a6880`. RPM e margem não são armazenados: são calculados com `analytics_snapshots` (views) e `usage_records` (custos). Definições do painel (F4-T13, `pipeline/revenue_metrics.py`): RPM = receita ÷ visualizações × 1000, com as visualizações dos vídeos publicados no período; CPM = receita de anúncios ÷ impressões de anúncio × 1000, só quando o coletor grava `metrics.ad_impressions` (hoje não grava, então o CPM aparece como sem dados); margem = receita − custo (`usage_records`) do período; receita por vídeo = receita ÷ vídeos publicados no período. Todas com `Decimal`.

**Precedência entre fontes (F4-T11, `pipeline/revenue_sources.py`, `pick_effective`).** As três fontes gravam suas linhas (a série por fonte do painel usa todas). Na leitura vale: (1) nos fluxos do YouTube, por (dia, publicação) a fonte de maior prioridade `studio_csv` > `youtube_api` entra com **todos** os seus fluxos, para `ads` do CSV nunca se misturar com `other` da API; (2) o lançamento `manual` sobrescreve só o fluxo que informa. Importar o CSV não apaga nem altera linhas `youtube_api`. Entradas do CSV: `ads` (quando há a coluna de anúncios) e `other` (total menos anúncios, mín. 0), como no coletor. Vídeo do CSV sem publicação correspondente é ignorado e avisado (não vira entrada do canal, porque várias linhas do dia colidiriam na UNIQUE).

**Lançamentos manuais (F4-T12, `api/revenue/router.py`).** Criados pela API com `source="manual"` e `is_estimated=false`. Fluxos aceitos: `affiliate`, `sponsorship`, `digital_product` e `memberships`. O fluxo `other` **não** é aceito à mão (422): no painel ele é o residual do YouTube, e um lançamento manual dele substituiria esse residual pela regra de `pick_effective`. Pela regra da F4-T11, o `manual` vale por (dia, publicação, fluxo) e não altera os outros fluxos do YouTube. Valor (`amount`) e taxa (`fx_rate`) são `Numeric(14, 4)`; `amount_usd = amount / fx_rate` (arredondado em 4 casas, meio-par, `pipeline/fx.py`). USD não guarda taxa. Moeda diferente de USD exige taxa maior que zero informada pelo usuário, sem consulta a serviço de câmbio; a taxa fica gravada na linha, junto da data (`occurred_on`). O link (`monetization_link_id`) e o vídeo (`publication_id`) são opcionais e precisam ser do mesmo projeto (404 caso contrário). Data futura é recusada (422). Só o `source="manual"` pode ser editado ou apagado (409 para importados).

**Limitação conhecida (revisar no futuro).** A UNIQUE natural `(project_id, source, stream, occurred_on, publication_id)` não inclui o link. Por isso só cabe **um lançamento manual por fluxo e dia**: um segundo, do mesmo fluxo e dia, recebe 409 (`"já existe lançamento deste fluxo neste dia; edite-o"`). Quem tem dois links de afiliado no mesmo dia soma os valores num lançamento só, com a observação. Mudar a chave (por exemplo, incluir `monetization_link_id`) é mudança de modelo e exige migração; fica para revisão.

### 2.5 Execução e operação

**jobs**: ver ARQUITETURA §4.3.
`project_id NULL`, `production_id NULL`, `type`, `payload JSONB`, `status`, `priority SMALLINT`, `run_after`, `attempts`, `max_attempts`, `rate_key NULL` (ex.: `gemini:<credential_id>`), `required_capability`, `lease_owner`, `worker_id NULL` (quem executou por último: `inline:…`, `agent:…` ou `lambda:…`; ao contrário de `lease_owner`, não é zerado ao concluir, e é dele que a tela da Fila deriva o *backend* e filtra), `lease_expires_at`, `progress NUMERIC`, `progress_message`, `idempotency_key UNIQUE`, `parent_job_id`, `result JSONB`, `error JSONB`, `started_at`, `finished_at`.
Índice parcial: `(required_capability, priority, created_at) WHERE status='queued'`.

**job_events**: `job_id`, `at`, `level`, `message`, `data JSONB`. Expurgo de 30 dias.

**rate_buckets**: `rate_key` (PK), `limits JSON` (`rpm`, `tpm`, `rpd`, `concurrency`), `tokens_minute NUMERIC`, `refilled_at`, `day_used INT`, `day_resets_at`, `penalty_until NULL` (backoff adaptativo após 429). Persistido para o RPD sobreviver a reinícios (ARQUITETURA §4.3).

**stock_search_cache**: `cache_key` (PK, sha256 de provedor + termo normalizado + largura mínima + orientação + `per_page`), `provider`, `results JSON` (lista de candidatos de stock), `created_at`, `expires_at` (24 h depois, exigência da API do Pixabay), índice `ix_stock_search_cache_expires_at`. Tabela de infraestrutura como `rate_buckets`: guarda respostas públicas dos bancos de mídia, **compartilhadas entre projetos** (o mesmo termo não gasta cota duas vezes), sem conteúdo nem credencial de projeto, por isso **sem `project_id`**. Linhas vencidas são apagadas a cada gravação; se o banco falhar, a busca segue sem cache. Migração `a9c4e7f1d3b2`. Fica fora do limitador (`CachedStockProvider` envolve o provedor já limitado).

**render_agents**: `name`, `token_hash`, `capabilities TEXT[]`, `slots`, `version`, `os`, `gpu`, `last_seen_at`, `status` (`online`/`offline`/`revoked`), `signing_key_enc BYTEA`, `signing_key_dek BYTEA` (chave HMAC de assinatura de `complete`/`fail`, cifrada em envelope; F6-T01b).

**usage_records**: `project_id`, `provider`, `metric` (`tokens_in`, `tokens_out`, `tts_chars`, `quota_units`, `lambda_gb_s`, `storage_gb_day`, `api_calls`), `quantity NUMERIC`, `cost_usd NUMERIC`, `job_id`, `occurred_on DATE`. Agregada por dia para os painéis e para o freio de orçamento.

**budgets**: tetos de gasto (freio automático; tarefa F0-T20).
`project_id`, `provider NULL` (nulo = teto do projeto inteiro; ex.: `veo` = teto só daquele provedor), `period` (`monthly`), `limit_usd NUMERIC`, `alert_pct SMALLINT` (padrão 80), `on_exceed` (`block_paid` padrão / `notify_only`), `is_active`.
`UNIQUE(project_id, provider, period)`, mais um **índice único parcial** (`ux_budgets_project_period_no_provider`, `WHERE provider IS NULL`) para haver um único teto do projeto inteiro por período (NULLs são distintos). O `provider` é normalizado (minúsculo, sem espaços): `Gemini` e `gemini` são o mesmo teto. O **gasto não é armazenado aqui**: `spent_usd` é calculado a partir de `usage_records` do período (fonte única), evitando dois números divergentes. O teto mensal do Veo em `settings.video_gen.veo.monthly_cap_usd` é espelhado numa linha `provider = 'veo'`.

**audit_logs**: `actor_type` (`user`/`system`/`agent`), `actor_id`, `project_id`, `action`, `entity`, `entity_id`, `before JSONB`, `after JSONB` (sem segredos), `ip`, `at`.

**notifications**: `user_id`, `project_id`, `kind`, `title`, `body`, `link`, `read_at`.

## 3. Exemplos de JSON

### 3.1 `scripts.content` (roteiro longo)

```json
{
  "hook": {"text": "Você sabia que seu intestino conversa com seu cérebro?", "target_s": 5},
  "summary": {"text": "Hoje você vai entender…", "target_s": 25},
  "body": [
    {"scene": 1, "narration": "…", "caption": "…", "visual_query_en": "gut microbiome animation", "target_s": 7}
  ],
  "cta": {"text": "Inscreva-se e comente qual receita quer ver.", "target_s": 15},
  "disclaimer": "Este conteúdo é educativo e não substitui acompanhamento médico ou nutricional.",
  "seo_seed": {"title": "…", "keywords": ["eixo intestino cérebro", "ansiedade alimentação"]}
}
```

### 3.2 `renders.timeline` (EDL resumida)

```json
{
  "format": {"w": 1920, "h": 1080, "fps": 30},
  "audio": {"narration_asset": "a1", "music_asset": "m3", "duck_db": -18},
  "captions": {"style": "brand_bold", "words": "voiceover:v2"},
  "scenes": [
    {"scene_id": "s1", "start": 0.0, "end": 5.2,
     "visual": {"asset": "v9", "in": 3.0, "fit": "cover", "kenburns": {"from": 1.0, "to": 1.08}},
     "overlays": [{"type": "logo", "pos": "tr", "opacity": 0.8}],
     "volume": 0.0}
  ],
  "texts": [
    {"id": "t1", "start": 1.0, "end": 4.5, "preset": "highlight", "content": "3 ALIMENTOS",
     "pos": {"x": 0.5, "y": 0.2}, "anim_in": "pop", "anim_out": "fade"}
  ],
  "transitions": [
    {"between": ["s2", "s3"], "type": "dissolve", "duration": 0.5}
  ]
}
```

## 4. Retenção de dados

Regras completas, cota de disco e o botão "Limpar cache de mídia" estão em ARQUITETURA §4.7. Resumo:

| Dado | Retenção padrão |
|---|---|
| Original de stock baixado | Apagado depois que o segmento renderiza (fica o *mezzanine* recortado) |
| Segmentos, proxies e intermediários | Enquanto a produção estiver ativa; apagados na publicação ou exportação |
| Produção abandonada (14 dias sem atividade) ou `FAILED` há 7 dias | Mídia e intermediários apagados; roteiro, narração e metadados mantidos |
| Renders finais | Até 7 dias após a publicação (configurável), depois só os metadados |
| Assets de marca, trilhas e fontes | Permanentes |
| `job_events` | 30 dias |
| `audit_logs` | 365 dias |
| Analytics | Permanente (agregado) |
