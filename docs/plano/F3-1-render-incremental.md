# F3, Produção avançada (parte 1): Short, re-render incremental, cenas, histórico, Kanban, calendário, comentários

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F3-T01 a F3-T10. Pressupõe a **F1 concluída** (e, para F3-T03, a aba Roteiro/Narração do Estúdio da F1-T26a).
> Nomes vindos das fichas da F1 (**conferir com `grep`**): `RenderProfile`, `build_segment_command`, `render_segment`, `segment_hash`, `build_frame_grid`, `Timeline`/`SceneSpec`, `assets.resolve`, `ProductionStateMachine`/`apply_event`, `FakeLLMProvider`, `ProviderRegistry`, `QuotaMeter`.
> Peça revisão ao `media-pipeline-expert` nas tarefas de render (T01, T02) e ao `ui-reviewer` nas de UI (T03–T06, T07b).

---

### F3-T01 · Roteiro de Short derivado + timeline 9:16
**Branch:** `feat/f3-t01-short-916` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T15
**Leia antes:** `docs/MODELO-DADOS.md` (`scripts`: `kind`, `parent_script_id`), `docs/ARQUITETURA.md` §5.2 (Cortes verticais), `docs/referencia-tecnica/timeline-render.md`.
**Resultado observável:** a partir de um roteiro longo aprovado, nasce um roteiro `short` (≤ 55 s) e um render 9:16 (720×1280) com legenda.

**Passo 1 — Esquema e prompt do Short (arquivos: `providers/llm/prompts/schemas.py`, seed `script_short.json`; ~50 min)**
Reaproveite `ScriptOut`/`SceneOut` (F1-T06) com um validador próprio: `validate_short(script)` — soma de `target_duration_s` entre 20 e 55 s; primeira cena `hook` com ≤ 3 s de fala antes do primeiro corte; última `cta`; ≤ 6 cenas; nenhuma `narration_text` > 25 palavras. Orçamento de palavras: `alvo_s × 2,7` (fala mais rápida). Seed do `kind="script_short"` (via skill `prompt-engineering`): recebe o roteiro longo (hook + summary + títulos das cenas) e devolve **recorte**, não reescrita total.
Teste: Short de 40 s com 5 cenas passa; Short de 70 s → `DomainError("script.short_too_long")`.
**Verifique:** `uv run pytest tests/unit/pipeline/test_short_schema.py -q` → verde.

**Passo 2 — Job `script.generate` com `kind="short"` (arquivo: `pipeline/script.py`; ~80 min)**
Payload `{"production_id", "kind": "short"}`: carrega o roteiro **long** atual como `parent_script_id`, renderiza `script_short`, valida (1 nova tentativa com os erros), grava `scripts` (`kind="short"`, versão própria; `UNIQUE(production_id, kind, version)`) e as `scenes`, e enfileira `script.guardrails` (as mesmas regras da F1-T07). O Short **herda a aprovação**: se o long foi aprovado e o relatório do Short não é `blocking`, segue sozinho; senão pede revisão.
Teste com `FakeLLMProvider`: long v1 → short v1 com `parent_script_id` correto; regenerar o long **não** apaga o Short existente (apenas o marca `stale=true` em `content`).
**Verifique:** `uv run pytest tests/integration/pipeline/test_short_script.py -q` → verde.

**Passo 3 — Reenquadramento 9:16, função pura (arquivo: `render/reframe.py`; ~100 min)**
Dois modos (config `video.vertical_mode`): `blur_bg` (padrão) e `crop_center`.
```
# blur_bg: fundo = o mesmo clipe esticado e borrado; frente = clipe encaixado (fit) na largura
[0:v]split=2[bg][fg];
[bg]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=20:2[bgb];
[fg]scale=720:-2[fgs];
[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps=30,setsar=1,format=yuv420p
# crop_center: scale=-2:1280,crop=720:1280  (corte central; aceita offset x por cena)
```
`vertical_filter(mode, profile) -> str` (puro). O `RenderProfile` ganha `variant_size("short_9x16") == (720, 1280)`; a hash do perfil muda por variante (**o `segment_hash` do 9:16 nunca colide com o do 16:9**, porque `width/height` entram no hash do perfil).
Testes golden: `tests/golden/vertical_blur_bg.json`, `vertical_crop_center.json` (lista de argumentos do `build_segment_command` com o filtro).
**Verifique:** `uv run pytest tests/unit/render/test_reframe.py -q` → verde.

**Passo 4 — `timeline.build` para `short_9x16` (arquivo: `pipeline/timeline.py`; ~70 min)**
`variant="short_9x16"` usa o áudio mestre **próprio** do Short (`audio.master` por variante; o `audio_masters` já tem `variant`), perfil vertical e legendas maiores (fonte `height × 0,06`, margem inferior 18%, máx. 2 linhas × 26 caracteres → o chunker recebe `max_chars=26`). Reaproveita, por cache, clipes e narrações idênticas do long.
Teste: Short com 4 cenas → timeline com `profile.width == 720`, `height == 1280`; `total_frames` = `round(total × fps)`.
**Verifique:** `uv run pytest tests/integration/pipeline/test_timeline_short.py -q` → verde.

**Passo 5 — Render real curto e checagem (arquivo: `tests/integration/render/test_short_render.py`; ~60 min)**
Com Fakes e FFmpeg real (cenas de 1–2 s), renderize os 2 modos e confirme com `ffprobe_json`: 720×1280, 30 fps, `nb_read_frames` = soma dos `frame_count`, áudio = vídeo ±1 quadro (a checagem de `render.assemble` da F1-T19 vale aqui).
**Verifique:** `uv run pytest tests/integration/render/test_short_render.py -q` → 2 passed.
Se falhar: barras pretas laterais → `force_original_aspect_ratio=increase` ausente no `bg`.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `media-pipeline-expert` · `# TODO(F3-T28)` manual · marcar `- [x] **F3-T01**` · commit: `feat(short): roteiro de Short derivado e render 9:16 com fundo borrado ou corte`.

---

### F3-T02 · Cache por `segment_hash` independente de posição + re-render do que mudou
**Branch:** `feat/f3-t02-segment-cache` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T19
**Leia antes:** `docs/ARQUITETURA.md` §4.4 itens 5 e 6, `docs/MODELO-DADOS.md` (`render_segments`, regra do `segment_hash`).
**Resultado observável:** mover uma cena ou editar a legenda de outra re-renderiza **só** o necessário (contado por teste).

**Passo 1 — Diff entre timelines, função pura (arquivo: `render/diff.py`; ~90 min)**
```python
@dataclass(frozen=True)
class SegmentPlan:
    scene_id: UUID
    kind: Literal["scene", "junction"]
    segment_hash: str
    cached: bool          # já existe asset com esse hash (em qualquer render do projeto)

def plan_render(timeline: Timeline, profile: RenderProfile, known_hashes: set[str]) -> list[SegmentPlan]
```
Para cada cena (e, quando houver, cada junção da F3-T13) calcula `segment_hash` e marca `cached = hash in known_hashes`. Exemplo (3 cenas A, B, C):
- render 1: `[A,B,C]` → 3 a renderizar;
- **mover** (ordem `[B,A,C]`): hashes iguais, só `start_frame` mudou → **0** a renderizar;
- editar a cue de B: `[A,B',C]` → **1** (`B'`);
- aparar A em 10 quadros (`frame_count` muda): `[A',B,C]` → **1**.
Testes em tabela com exatamente esses casos.
**Verifique:** `uv run pytest tests/unit/render/test_diff.py -q` → verde.

**Passo 2 — Índice de hashes conhecidos (arquivo: `db/repositories/render_segments.py`; ~50 min)**
`known_hashes(session, project_id) -> set[str]`: hashes de segmentos com `status="done"` e asset ainda existente. Índice em `segment_hash` (já previsto no modelo). Segmentos cujo asset foi apagado pela limpeza (F1-T28) **não** contam como cache.
**Verifique:** teste: asset apagado do disco → hash fora do conjunto.

**Passo 3 — `timeline.build` usa o plano (arquivo: `pipeline/timeline.py`, `pipeline/render_segments.py`; ~80 min)**
Depois de montar a timeline, chama `plan_render`; enfileira `render.segment` **só** para `cached=False`; para os demais cria o `render_segments` apontando para o asset existente (`status="done"`). Se todos estão prontos, enfileira `render.assemble` direto. A `idempotency_key` do job = `segment_hash` (dois renders pedindo o mesmo segmento esperam o mesmo job).
Teste de integração (FFmpeg real curto): 3 cenas → 3 renders; **repetir** → 0; mudar o texto de 1 cena → 1.
**Verifique:** `uv run pytest tests/integration/pipeline/test_incremental_render.py -q` → verde.

**Passo 4 — Contador de trabalho economizado (arquivo: `render/diff.py`, API; ~40 min)**
`GET /productions/{id}/render-plan` → `{"total": 12, "to_render": 1, "cached": 11}` (a UI mostra "re-render de 1 de 12 segmentos"). Teste de API.
**Verifique:** teste de API passa.

**Passo 5 — Fechamento (~20 min)**
Gate do backend · revisão do `media-pipeline-expert` · marcar `- [x] **F3-T02**` · commit: `feat(render): cache por segment_hash e re-render incremental`.

---

### F3-T03 · Aba Cenas: trocar termo, escolher resultado, upload de clipe, travar cena
**Branch:** `feat/f3-t03-scenes-tab` · **Tempo:** ~7 h (5 passos) · **Depende de:** F3-T02, F1-T26a
**Leia antes:** `docs/UI-UX.md` (aba Cenas), `docs/plano/F1-2-voz-e-midia.md` (F1-T14, busca e troca de clipe).

**Passo 1 — Backend: ações por cena (arquivo: `api/scenes/router.py`; ~90 min)**
`PATCH /scenes/{id}` (`visual_query_en`, `caption_text`, `locked`), `POST /scenes/{id}/actions/upload` (multipart; aceita `video/mp4`, `image/jpeg`, `image/png`; limite 500 MB; valida com `ffprobe`; `ingest` como asset do projeto; grava `asset_override_id`), `POST /scenes/{id}/actions/pick` (reuso da F1-T14), `POST /scenes/{id}/actions/rerender` → 202 (aplica `timeline.build`; o cache da T02 re-renderiza só o necessário).
Regras: cena `locked=true` **ignora** `assets.resolve` automático e a regeneração do roteiro (o texto travado é preservado no *rebase*, F3-T20).
Teste: upload de MP4 de teste (gerado com `lavfi`) → `asset_override_id` preenchido, `content_hash` da cena muda; arquivo `.exe` → 422 `scene.invalid_media`.
**Verifique:** `uv run pytest tests/integration/api/test_scenes.py -q` → verde.

**Passo 2 — Lista de cenas e edição (arquivos: `frontend/src/features/production/scenes/ScenesTab.tsx`, `SceneRow.tsx`; ~110 min)**
Linha por cena: pôster, seção, narração (leitura), campo do termo de busca (inglês) com **Buscar de novo**, cadeado (`aria-pressed`), badge "clipe próprio" quando há override. Rota `?tab=scenes`.
**Verifique:** teste: alternar o cadeado envia `PATCH {"locked": true}`.

**Passo 3 — Escolher resultado e upload (arquivos: `…/scenes/CandidatePicker.tsx`, `UploadClip.tsx`; ~110 min)**
Picker com grade de candidatos (preview 3 s ao focar, atribuição visível) → **Usar este**. Upload: `<input type="file" accept="video/mp4,image/*">` + arrastar e soltar; barra de progresso; erro `problem+json` mostrado pelo `title`.
**Verifique:** testes de componente (escolha, upload com arquivo falso, erro 422).

**Passo 4 — Botão "Re-renderizar" com estimativa (arquivo: `…/scenes/RerenderBar.tsx`; ~50 min)**
Barra fixa: "N cenas alteradas · re-render de X de Y segmentos" (usa `render-plan` da T02) e **Re-renderizar**. `JobProgress` com SSE.
**Verifique:** teste: com `to_render=1` mostra "1 de 12".

**Passo 5 — Fechamento (~20 min)**
Gates do backend e do frontend · `jest-axe` limpo · revisão do `ui-reviewer` · `# TODO(F3-T28)` manual · marcar `- [x] **F3-T03**` · commit: `feat(scenes): aba Cenas com troca de termo, upload, travar e re-render`.

---

### F3-T04 · Versões, comparação e aba Histórico
**Branch:** `feat/f3-t04-history` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T02
**Leia antes:** `docs/UI-UX.md` (aba Histórico), `docs/MODELO-DADOS.md` (`scripts`, `renders`, `seo_metadata`, `audit_logs`).

**Passo 1 — Linha do tempo agregada (arquivo: `api/productions/history.py`; ~80 min)**
`GET /productions/{id}/history` mistura, em ordem decrescente, eventos de: versões de roteiro, de SEO, de narração, renders (`status`, duração, `render_seconds`), aprovações e transições (auditoria). Item: `{"at", "kind", "label", "ref_id", "actor"}`. Paginado por cursor.
Teste: após gerar roteiro v1, editar (v2) e aprovar → 3 itens na ordem certa.
**Verifique:** `uv run pytest tests/integration/api/test_history.py -q` → verde.

**Passo 2 — Comparação de roteiros, função pura (arquivo: `domain/script_diff.py`; ~70 min)**
`diff_scripts(a, b) -> list[SceneDiff]` casando cenas por `position` (e por similaridade quando a contagem difere, `SequenceMatcher > 0.6`): `unchanged | edited | added | removed`, com o diff de palavras da narração (`difflib`).
Exemplo: v1 "Durma bem todas as noites" × v2 "Durma bem todas as noites sem telas" → `edited`, trecho acrescentado "sem telas".
**Verifique:** `uv run pytest tests/unit/domain/test_script_diff.py -q` → verde.

**Passo 3 — Restaurar versão (arquivo: `api/scripts/router.py`; ~40 min)**
`POST /productions/{id}/scripts/{version}/actions/restore` **cria uma nova versão** copiando o conteúdo da antiga (nunca reescreve histórico) e reenfileira guardrails. Teste: restaurar v1 com v2 atual → v3 com o texto de v1.
**Verifique:** teste de API passa.

**Passo 4 — Aba Histórico (arquivos: `frontend/src/features/production/history/*`; ~110 min)**
Lista vertical com ícone **e** texto por tipo, filtro por tipo, **Comparar** (duas versões lado a lado com o diff de palavras em cor **e** sublinhado/tachado) e **Restaurar** (`ConfirmDialog`). Logs de job do render em um painel recolhível (`job_events`).
**Verifique:** testes de componente: comparar mostra o trecho acrescentado; restaurar chama o endpoint.

**Passo 5 — Fechamento (~20 min)**
Gates · revisão do `ui-reviewer` · `# TODO(F3-T28)` · marcar `- [x] **F3-T04**` · commit: `feat(history): aba Histórico com comparação e restauração de versões`.

**Estado da entrega (F3-T04) e o que falta**
- Feito: `GET /scripts/{version}`, `GET /scripts/diff` (comparação cena a cena com `diff_scripts`), `GET /renders/{id}/job-events` (logs dos jobs `render.*`), aba Histórico com comparação, restauração e painel de logs; testes de API e de componente.
- Falta, antes de fechar a fase: `# TODO(F3-T28)` (manual do usuário, capítulo de Histórico, com comparação e logs de render).
- Falta, fora desta PR: o gate de backend `mypy src` reporta `no-any-return` em `pipeline/script.py` (`call_llm` devolve `Any`, então `return result` em `script.py:176` falha em `no-any-return`). Erro já existente no HEAD da branch `feat/f3-t03-scenes-tab`; corrigir antes de rodar o gate completo.
- Falta, fora desta PR: rodar a suíte completa com cobertura (`pytest --cov`); só os arquivos tocados foram executados.

---

### F3-T05 · Kanban completo: arrastar com validação, visão Lista, ações em massa, teclado
**Branch:** `feat/f3-t05-kanban-full` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T27
**Leia antes:** `docs/FRONTEND.md` §7 (`KanbanBoard`) e §10, `docs/plano/F1-4-publicacao-e-ui.md` (F1-T27). Context7: `@dnd-kit/core` (`DndContext`, `useDraggable`, `useDroppable`, `KeyboardSensor`, `PointerSensor`) e `@dnd-kit/sortable`.

**Passo 1 — Regras de arrasto, função pura (arquivo: `frontend/src/features/pipeline/dropRules.ts`; ~60 min)**
`canDrop(fromStatus, toColumn) -> {ok: true, event} | {ok: false, reason}` baseada **no mesmo mapa de transições** do backend (exponha `GET /api/v1/production-transitions` com a tabela da F1-T04 para não duplicar). Exemplos: IDEA → coluna `Roteiro` = `approve_idea` ok; REVIEW → `Produção` = `{ok:false, reason:"Não é possível voltar para Produção"}`; qualquer → `Publicado` sem passar por agendar/exportar = recusado.
**Verifique:** `pnpm test -- dropRules` → tabela de casos verde.

**Passo 2 — dnd-kit com teclado (arquivos: `KanbanBoard.tsx`, `ProductionCard.tsx`; ~120 min)**
```bash
cd frontend && pnpm add @dnd-kit/core @dnd-kit/sortable @dnd-kit/utilities
```
`DndContext` com `sensors = [PointerSensor (distance: 6), KeyboardSensor]`, `announcements` em pt-BR para leitor de tela ("Card X movido para Roteiro"). Ao soltar: `canDrop` → se válido chama o endpoint de ação; **espera a resposta** da máquina de estados (sem atualização otimista: FRONTEND §8) e, se 409, devolve o cartão com `toast` com o motivo. Zona recusada fica com borda `--danger` **e** ícone/texto.
**Verifique:** teste: soltar em coluna inválida não chama a API e mostra o motivo.

**Passo 3 — Visão Lista (arquivo: `…/pipeline/ListView.tsx`; ~70 min)**
Alternador **Kanban | Lista** (guardado na URL `?view=list`). `DataTable` (F0-T19) com colunas estado, série, duração, custo (`cost_usd`), atualizado; ordenação e filtro por estado/série. É a alternativa **sem arrastar**.
**Verifique:** teste: alternar muda a URL e mantém os filtros.

**Passo 4 — Ações em massa (arquivo: `…/pipeline/BulkBar.tsx`; ~80 min)**
Seleção por caixa de marcação (Lista) → barra com **Aprovar pautas**, **Arquivar**, **Tentar de novo** (só habilita se **todas** as selecionadas aceitam o evento; senão mostra quantas não aceitam). Backend: `POST /productions/actions/bulk` `{"ids": [...], "event": "approve_idea"}` → resultado por item `{"id", "ok", "error"}` (parcial permitido; cada item na sua transação).
Teste de API: 3 ids, 1 inválido → 2 ok, 1 com `production.invalid_transition`.
**Verifique:** `uv run pytest tests/integration/api/test_bulk.py -q` e o teste de componente → verdes.

**Passo 5 — Atalhos (arquivo: `frontend/src/hooks/useHotkey.ts`, `…/pipeline/shortcuts.ts`; ~40 min)**
`A` aprova o item em foco, `N` nova ideia, `G P` abre a Esteira; desativados com foco em campo de texto (já no hook da F0-T27). Documente no capítulo do manual.
**Verifique:** teste: `A` com foco num cartão `IDEA` chama `approve`.

**Passo 6 — Fechamento (~20 min)**
Gates · `jest-axe` limpo · revisão do `ui-reviewer` (teclado e leitor de tela) · `# TODO(F3-T28)` · marcar `- [x] **F3-T05**` · commit: `feat(pipeline): Kanban completo com dnd-kit, Lista, ações em massa e atalhos`.

---

### F3-T06 · Calendário editorial
**Branch:** `feat/f3-t06-calendar` · **Tempo:** ~6 h (4 passos) · **Depende de:** F1-T24a
**Leia antes:** `docs/UI-UX.md` (`/p/:slug/calendar`), `docs/ARQUITETURA.md` §5.4 (horários).

**Passo 1 — API do calendário (arquivo: `api/calendar.py`; ~60 min)**
`GET /projects/{project_id}/calendar?from=2026-12-01&to=2026-12-31` → itens `{"production_id", "title", "status", "scheduled_at", "platform"}` (publicações agendadas/publicadas) + janelas sugeridas (`12h–15h`, `18h–21h` do namespace `schedule`). `PATCH /publications/{id}` `{"scheduled_at"}` reagenda (só em `queued|scheduled_remote`; no YouTube, reenvia `publishAt` via job; datas passadas → 422).
**Verifique:** teste de API: reagendar atualiza e enfileira o ajuste; data passada → 422.

**Passo 2 — Grade mensal/semanal (arquivo: `frontend/src/features/calendar/CalendarGrid.tsx`; ~130 min)**
Sem biblioteca pesada: grade CSS de 7 colunas; navegação por mês; chips por item com cor **e** ícone de estado; horários no **fuso do projeto** (`Intl.DateTimeFormat` com `timeZone`). Vista Semana com as janelas sugeridas sombreadas. Teclado: setas navegam entre dias, `Enter` abre.
**Verifique:** teste: item agendado para `2026-12-01T15:00:00Z` com fuso `America/Sao_Paulo` aparece às 12:00.

**Passo 3 — Arrastar para reagendar (arquivo: `…/calendar/useReschedule.ts`; ~70 min)**
Reaproveita dnd-kit (T05): soltar em outro dia mantém a hora; `ConfirmDialog` mostra "de → para"; alternativa por teclado: menu **Reagendar…** com campo de data e hora.
**Verifique:** teste: soltar chama `PATCH` com o novo `scheduled_at` em UTC.

**Passo 4 — Fechamento (~20 min)**
Gates · revisão do `ui-reviewer` · `# TODO(F3-T28)` · marcar `- [x] **F3-T06**` · commit: `feat(calendar): calendário editorial com reagendamento`.

---

### F3-T07a · Comentários: varredura agendada + classificação de risco
**Branch:** `feat/f3-t07a-comments-scan` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T24a
**Leia antes:** `docs/ARQUITETURA.md` §5.4 (Comentários), `docs/MODELO-DADOS.md` (`comments`). Documentação oficial: `commentThreads.list`, `comments.list`. Peça revisão ao `platform-compliance`.
**Resultado observável:** a cada 2 h os comentários novos dos vídeos publicados são importados e recebem `risk_flags`.

**Passo 1 — Modelo e migração (arquivo: `db/models/comment.py`; ~45 min)**
Campos do modelo (`comments`, `external_id` único por plataforma). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Coleta no YouTube (arquivo: `publishers/youtube/comments.py`; ~90 min)**
`GET https://www.googleapis.com/youtube/v3/commentThreads?part=snippet,replies&videoId=<id>&order=time&maxResults=100&pageToken=…` com token do T23 da F1. Pagina até encontrar um comentário **já conhecido** (por `external_id`). Custo: **1 unidade** por página (QuotaMeter, `commentThreads.list`). Mapeie `snippet.topLevelComment` → `comments` (`author_name`, `text` como **texto puro**, `like_count`, `published_at`). Erros: `commentsDisabled` → marca a publicação como `comments_disabled` (não é erro).
Testes com `httpx.MockTransport`: 2 páginas; parada no conhecido; `commentsDisabled`.
**Verifique:** `uv run pytest tests/unit/publishers/youtube/test_comments.py -q` → verde.

**Passo 3 — Classificador de risco, função pura (arquivo: `pipeline/engagement_risk.py`; ~90 min)**
`classify(text) -> list[str]` (flags `health`, `crisis`, `abuse`, `spam`) por regras (regex normalizadas, sem LLM):

| Flag | Exemplos que casam |
|---|---|
| `crisis` | "quero morrer", "vou me matar", "não aguento mais viver" |
| `health` | "qual remédio tomo", "tenho depressão", "posso parar o antidepressivo" |
| `abuse` | ofensas e xingamentos (lista curta), ameaças |
| `spam` | `http://`/`https://` com palavras de golpe, "ganhe dinheiro", repetição de caracteres |

Regra de ouro: **`crisis` e `health` nunca recebem resposta automática** (nem rascunho enviável sem revisão humana explícita; T07b). Testes em tabela: cada exemplo → flag certa; "adorei o vídeo" → `[]`; um texto com `crisis` e `spam` → ambas.
**Verifique:** `uv run pytest tests/unit/pipeline/test_engagement_risk.py -q` → verde.

**Passo 4 — Job `engagement.fetch_comments` (arquivo: `pipeline/engagement.py`; ~80 min)**
`@job_handler("engagement.fetch_comments")`: para cada publicação `published` dos últimos 60 dias com `comments_disabled` falso, coleta (T7a passo 2), classifica, grava com `status="new"` (ou `flagged` se há flag de risco). Respeita `rate_key` e QuotaMeter (sem cota → adia). Publica `comment.updated`.
Teste com fakes: 3 comentários (1 com `crisis`) → 2 `new`, 1 `flagged`.
**Verifique:** `uv run pytest tests/integration/pipeline/test_engagement.py -q` → verde.

**Passo 5 — Agendamento (arquivo: `scheduler/runner.py`; ~30 min)**
Job periódico a cada 2 h (`interval hours=2`, `max_instances=1`) que enfileira um `engagement.fetch_comments` por projeto ativo com `idempotency_key` por janela de 2 h.
**Verifique:** teste: duas chamadas na mesma janela → 1 job.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `platform-compliance` · marcar `- [x] **F3-T07a**` · commit: `feat(engagement): varredura de comentários e classificação de risco`.

---

### F3-T07b · Comentários: rascunho por IA, aprovação e envio + tela
**Branch:** `feat/f3-t07b-comments-reply` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T07a
**Leia antes:** `docs/MODELO-DADOS.md` (`comment_replies`), `docs/ARQUITETURA.md` §5.4.

**Passo 1 — Modelo e migração (arquivo: `db/models/comment_reply.py`; ~35 min)**
Campos do modelo (`comment_replies`). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Rascunho por IA (arquivo: `pipeline/engagement.py`; ~80 min)**
`@job_handler("engagement.draft_reply")`: só para comentários **sem** flags de risco; template `comment_reply` (seed novo; tom do canal, ≤ 280 caracteres, sem promessas de saúde, sem links); `FakeLLMProvider` nos testes. Grava `comment_replies` (`status="draft"`) e o comentário vira `drafted`. Comentários `flagged` **não** geram rascunho.
**Verifique:** teste: comentário `crisis` → nenhum rascunho e nenhuma chamada ao LLM (`fake.calls == 0`).

**Passo 3 — Aprovar e enviar (arquivos: `api/engagement/router.py`, `publishers/youtube/comments.py`; ~100 min)**
`POST /comments/{id}/actions/approve-reply` (aceita texto editado → `final_text`; grava `approvals` com `stage="comment_reply"`), `POST …/actions/ignore`. O envio é o job `engagement.send_reply` (`comments.insert`, 50 unidades de cota; `parentId` = id do comentário), **só** depois da aprovação; nunca envia `draft`. Idempotente (`external_id` da resposta gravado). Respostas a `flagged` exigem texto **escrito por humano** (rascunho vazio) e confirmação extra.
Testes (MockTransport): fluxo feliz envia 1 vez; reexecutar não duplica; tentar enviar `draft` → 409.
**Verifique:** `uv run pytest tests/integration/api/test_engagement.py -q` → verde.

**Passo 4 — Tela Comentários (arquivos: `frontend/src/features/engagement/*`; ~140 min)**
Rota `/p/:slug/engagement`: caixa de entrada com filtros (novos, rascunhos, sinalizados), cartão com texto do comentário (**texto puro**, sem `dangerouslySetInnerHTML`), selo de risco (ícone + texto), rascunho editável, **Aprovar e enviar**, **Ignorar**. Atalho `A` aprova o item em foco.
**Verifique:** testes: comentário com texto `<img src=x onerror=…>` aparece literal; `flagged` não mostra **Aprovar e enviar** sem confirmação.

**Passo 5 — Auditoria (arquivos: serviços; ~30 min)**
`comment.reply_approved` e `comment.reply_sent` gravam `audit_logs` (sem o texto completo; só tamanho e id).
**Verifique:** teste: 1 linha por ação.

**Passo 6 — Fechamento (~20 min)**
Gates · revisão do `ui-reviewer` e do `platform-compliance` · `# TODO(F3-T28)` manual · marcar `- [x] **F3-T07b**` · commit: `feat(engagement): rascunhos por IA, aprovação e envio de respostas`.

---

### F3-T08 · Séries e playlists
**Branch:** `feat/f3-t08-playlists` · **Tempo:** ~3 h (4 passos) · **Depende de:** F1-T24a
**Leia antes:** `docs/MODELO-DADOS.md` (`series`: `playlist_refs`).

**Passo 1 — Cliente de playlists (arquivo: `publishers/youtube/playlists.py`; ~70 min)**
`playlists.insert` (50 unidades), `playlistItems.insert` (50 unidades). `ensure_playlist(series)`: se `playlist_refs["youtube"]` existe, usa; senão cria com o nome da série (`privacyStatus="public"`) e grava o id. `add_video(playlist_id, video_id)`. Testes com `MockTransport` (criar uma vez; adicionar item).
**Verifique:** `uv run pytest tests/unit/publishers/youtube/test_playlists.py -q` → verde.

**Passo 2 — Passo no `publish.upload` (arquivo: `pipeline/publish.py`; ~50 min)**
Depois do upload, se a produção tem `series_id` **e** a série é marcada `auto_playlist`, enfileira `publish.playlist` (job separado, idempotente por `(video_id, playlist_id)`); falha aqui **não** invalida o vídeo.
**Verifique:** teste: vídeo com série → 1 job de playlist; sem série → nenhum.

**Passo 3 — UI mínima (arquivo: `frontend/src/features/series/SeriesPage.tsx`; ~50 min)**
Rota `/p/:slug/series`: lista, criar/renomear, alternar `auto_playlist`, mostrar o link da playlist.
**Verifique:** testes de componente.

**Passo 4 — Fechamento (~15 min)**
Gates · marcar `- [x] **F3-T08**` · commit: `feat(series): playlists do YouTube por série`.

---

### F3-T09 · Imagem por IA + Pixabay
**Branch:** `feat/f3-t09-image-pixabay` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T13
**Leia antes:** `docs/ARQUITETURA.md` §5.2 (Imagem por IA, B-roll), `docs/plano/F1-2-voz-e-midia.md` (F1-T13). Documentação oficial do Pixabay (API de vídeos) e do Gemini/Imagen (confirme modelo e preço atuais no Context7).

**Passo 1 — Adaptador Pixabay (arquivo: `providers/stock/pixabay.py`; ~90 min)**
Implementa `StockMediaProvider` (mesma porta do Pexels): `GET https://pixabay.com/api/videos/?key=<chave>&q=<q>&per_page=10` (a chave vai na query: **nunca** logue a URL; mascare `key=` nos logs). Variantes em `hits[].videos.{large,medium,small,tiny}.{url,width,height}`: escolha a de menor largura ≥ perfil. Licença "Pixabay Content License" (`attribution_required=False`). `MockTransport` nos testes; 429 → `RateLimited`.
**Verifique:** `uv run pytest tests/unit/providers/stock/test_pixabay.py -q` → verde.

**Passo 2 — Seleção de fonte de stock (arquivo: `providers/registry.py`; ~40 min)**
`ProviderRegistry.stock(project_id)` devolve um **composto** `MultiStockProvider([pexels, pixabay])` que busca nos dois (ordem configurável, `video.stock_order`) e junta os candidatos. Teste: resultados dos dois aparecem; se um falha, o outro responde.
**Verifique:** teste passa.

**Passo 3 — Porta `ImageGenProvider` e fake (arquivos: `providers/image/port.py`, `fake.py`; ~60 min)**
```python
class ImageGenProvider(Protocol):
    name: str
    async def generate(self, prompt: str, *, width: int, height: int, out_dir: Path) -> ImageResult: ...
```
`FakeImageGenProvider` desenha com Pillow um fundo liso com o prompt escrito. Erros como no LLM.
**Verifique:** teste: o fake gera 1280×720.

**Passo 4 — Adaptador de imagem (arquivo: `providers/image/gemini_image.py`; ~90 min)**
Via SDK `google-genai` (confira o método e o modelo de imagem atuais no Context7). Custo por imagem em `settings` (`ai.image_price_usd`, editável) → `record_usage` + `require_budget` (F0-T20) antes de gerar. Desligado por padrão (`ai.image_enabled=False`). Teste com `client_factory` falso.
**Verifique:** teste: com orçamento estourado → `PermanentError("budget.exceeded")` sem chamar o SDK.

**Passo 5 — `visual_source="ai_image"` no `assets.resolve` (arquivo: `pipeline/assets.py`; ~70 min)**
Cenas com `visual_source="ai_image"` e `visual_prompt` geram a imagem (job com `rate_key`), `ingest` (`kind="image"`, `source.provider`, marca de **conteúdo sintético**) e o timeline usa `motion="ken_burns"` (F1-T15). A conformidade (F1-T22) já exige `synthetic_content` quando há cena de IA.
Teste com fakes: cena `ai_image` → asset de imagem + `source.synthetic == true`; compliance passa a pedir a declaração.
**Verifique:** `uv run pytest tests/integration/pipeline/test_ai_image.py -q` → verde.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · registrar a licença do Pixabay em `docs/conformidade/politicas-plataformas.md` · marcar `- [x] **F3-T09**` · commit: `feat(media): Pixabay, composto de stock e imagem por IA opcional`.

---

### F3-T10 · Conformidade completa: licenças de trilha, originalidade/YPP, afiliados
**Branch:** `feat/f3-t10-compliance-full` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T22
**Leia antes:** `docs/ARQUITETURA.md` §5.4 (Conformidade completa), `docs/conformidade/politicas-plataformas.md`. **Verifique as políticas atuais** (conteúdo repetitivo/inautêntico, YPP) com o `platform-compliance` e registre a data.

**Passo 1 — Licença de trilha (arquivo: `domain/compliance.py`; ~60 min)**
Nova verificação `music_license`: FAIL se a produção usa asset `kind="music"` sem `source.license` preenchida ou com licença marcada `non_commercial`; WARN se exige atribuição e ela falta na descrição (o `seo.generate` passa a anexar o bloco de crédito da trilha).
Teste em tabela: licença ausente → FAIL; `CC-BY` sem crédito → WARN; `CC0` → OK.
**Verifique:** `uv run pytest tests/unit/domain/test_compliance_music.py -q` → verde.

**Passo 2 — Originalidade (arquivo: `domain/compliance.py`; ~90 min)**
Verificações **heurísticas** e transparentes (nunca "garantem" aprovação do YPP): `similar_to_previous` WARN se o roteiro tem similaridade de palavras > 0,7 com um roteiro publicado do mesmo projeto (`SequenceMatcher` por trechos de 5 palavras); `stock_only` WARN se **100%** das cenas são stock sem edição própria e a narração é a única contribuição ("conteúdo com pouca transformação"); `mass_production` WARN se 5+ produções foram publicadas nas últimas 24 h. Mensagens explicam a causa e o que fazer (acrescentar comentário próprio, variar a estrutura).
Testes: dois roteiros quase iguais → WARN; roteiro novo → OK.
**Verifique:** `uv run pytest tests/unit/domain/test_compliance_originality.py -q` → verde.

**Passo 3 — Afiliados (arquivos: `domain/compliance.py`, `pipeline/seo.py`; ~70 min)**
Se a descrição contém link de `monetization_links` (domínios conhecidos) **ou** `seo_metadata.affiliate_block=true`: exige o texto de divulgação (`disclosure_text`) **na primeira parte** da descrição (antes da dobra, ~3 linhas) e marca `affiliate_block`. FAIL se há link de afiliado sem divulgação. O `seo.generate` insere o bloco automaticamente quando o roteiro cita um link.
Teste: descrição com link Amazon sem divulgação → FAIL; com → OK.
**Verifique:** `uv run pytest tests/unit/domain/test_compliance_affiliate.py -q` → verde.

**Passo 4 — UI da aba Conformidade (arquivo: `frontend/src/features/production/compliance/ComplianceTab.tsx`; ~60 min)**
Mostra os novos itens (ícone **e** texto; WARN não bloqueia, FAIL bloqueia) com a ação sugerida. Atualize os testes da F1-T26b.
**Verifique:** teste: WARN permite agendar com confirmação; FAIL bloqueia.

**Passo 5 — Fechamento (~20 min)**
Gates · revisão do `platform-compliance` · data de verificação em `docs/conformidade/politicas-plataformas.md` · `# TODO(F3-T28)` · marcar `- [x] **F3-T10**` · commit: `feat(compliance): licenças de trilha, originalidade e afiliados`.
