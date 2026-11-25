# F3, Produção avançada (parte 2): editor de timeline

> Leia primeiro [README.md](README.md), o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md) e [F1-3-render.md](F1-3-render.md) (grade de quadros, `segment_hash`, `build_segment_command`). Tarefas: F3-T11a a F3-T21. Pressupõe F3-T02 (cache incremental) pronta.
> **Escopo fechado** (risco do plano): aparar, dividir, mover, excluir, texto, transição, volume. **Sem** keyframes livres nem efeitos de cor. Se algo pedir isso, **pare e pergunte**.
> Princípios: o editor edita um **documento** (`timeline_drafts`); toda operação é validada no **servidor**; o render usa o mesmo documento da prévia; hash independente de posição (ADR-004). Revisões: `media-pipeline-expert` nas tarefas de render (T12, T13, T19, T21) e `ui-reviewer` nas de UI (T15a a T21).

---

### F3-T11a · `timeline_drafts` + API de operações validadas
**Branch:** `feat/f3-t11a-timeline-ops` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T02
**Leia antes:** `docs/MODELO-DADOS.md` (`timeline_drafts`), `docs/ARQUITETURA.md` §5.2 (Editor), `docs/referencia-tecnica/timeline-render.md`.
**Resultado observável:** `POST /productions/{id}/timeline/ops` aplica uma operação a um rascunho e devolve o documento novo; operações inválidas são recusadas com motivo.

**Passo 1 — Modelo e migração (arquivo: `db/models/timeline_draft.py`; ~45 min)**
Campos do modelo; `UNIQUE(production_id, variant, version)`; `document` em `JSON`; `manual_edits` em `JSON` (lista de operações aplicadas). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Documento editável (arquivo: `domain/timeline_doc.py`; ~80 min)**
Estende a Timeline da F1-T15 com trilhas **na unidade de quadros** (inteiros; nada de segundos em ponto flutuante dentro do editor):
```json
{
  "version": 2, "variant": "long_16x9", "fps": 30,
  "clips": [
    {"id": "c1", "scene_id": "…", "asset_id": "…", "start_frame": 0, "in_frame": 0, "frame_count": 102, "volume": 1.0},
    {"id": "c2", "scene_id": "…", "asset_id": "…", "start_frame": 102, "in_frame": 0, "frame_count": 111, "volume": 1.0}
  ],
  "texts": [{"id": "t1", "start_frame": 10, "frame_count": 60, "text": "Dica 1", "preset": "title"}],
  "transitions": [{"id": "x1", "from_clip": "c1", "to_clip": "c2", "kind": "fade", "frame_count": 15}],
  "audio": {"master_asset_id": "…", "music_volume": 0.25}
}
```
Invariantes validadas por `validate_doc(doc)`: clipes **contíguos e sem sobreposição** (cada `start_frame` = fim do anterior, modelo magnético), `frame_count ≥ 1`, `in_frame + frame_count ≤ duração do clipe fonte`, transição só entre clipes **vizinhos** com `frame_count ≤ min(frame_count dos dois)/2`, texto dentro do total.
Testes: documento válido passa; cada invariante quebrada → `DomainError("timeline.invalid", …)` com o campo.
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_doc.py -q` → verde.

**Passo 3 — Operações puras (arquivo: `domain/timeline_ops.py`; ~150 min)**
`apply_op(doc, op) -> (novo_doc, op_inversa)` — **devolve a inversa** (usada no desfazer, T11b). Operações (JSON do corpo):

| `op` | Exemplo | Efeito |
|---|---|---|
| `trim` | `{"op":"trim","clip":"c1","edge":"end","delta":-12}` | encurta/alonga 12 quadros na borda (`start` ou `end`); religa os clipes seguintes (magnético) |
| `split` | `{"op":"split","clip":"c2","at_frame":150}` | divide em dois clipes; a 2ª parte tem `in_frame` somado |
| `move` | `{"op":"move","clip":"c2","to_index":0}` | reordena (os `start_frame` são recalculados) |
| `delete` | `{"op":"delete","clip":"c1","ripple":true}` | remove; com `ripple` fecha o buraco |
| `add_text` | `{"op":"add_text","start_frame":10,"frame_count":60,"text":"Dica 1","preset":"title"}` | acrescenta texto |
| `set_transition` | `{"op":"set_transition","from_clip":"c1","to_clip":"c2","kind":"fade","frame_count":15}` | cria/troca; `kind:"none"` remove |
| `set_volume` | `{"op":"set_volume","clip":"c1","volume":0.6}` | 0–2 |

Exemplos de resultado (fps 30; c1 = 102 quadros em 0, c2 = 111 em 102):
- `split c2 at_frame 150` → c2a (`start 102`, `frame_count 48`), c2b (`start 150`, `in_frame` +48, `frame_count 63`);
- `trim c1 end −12` → c1 com 90; c2 passa a `start 90`;
- `move c2 to_index 0` → c2 em 0, c1 em 111.
Operação inválida (ex.: `split` fora do clipe, `trim` que zera o clipe) → `DomainError`. Funções **puras**, sem I/O.
**Golden tests** (`tests/golden/timeline_ops/*.json`): cada linha da tabela com o documento antes e depois; `UPDATE_GOLDEN=1` regera (revise o diff).
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_ops.py -q` → verde (≥ 10 casos válidos e ≥ 6 inválidos).

**Passo 4 — Propriedade: invariantes depois de qualquer sequência (arquivo: `tests/unit/domain/test_timeline_ops_property.py`; ~60 min)**
Com `hypothesis` (`uv add --dev hypothesis`): sequências aleatórias de até 30 operações **válidas** a partir de um documento de 5 clipes → `validate_doc` sempre passa e a duração total é consistente com a soma dos efeitos. Semente fixa em CI (`@settings(derandomize=True)`).
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_ops_property.py -q` → verde.

**Passo 5 — API (arquivo: `api/timeline.py`; ~80 min)**
`GET /productions/{id}/timeline?variant=` (cria o rascunho v1 a partir da timeline gerada se não existir, `is_current=true`), `POST /productions/{id}/timeline/ops` (`{"base_version": 3, "op": {...}}`): se `base_version` ≠ atual → 409 `timeline.stale` (edição concorrente); aplica `apply_op`, grava a operação em `manual_edits`, devolve o documento. `GET …/timeline/render-plan` (T02). Rota aninhada em `/projects/{project_id}/…` com `get_project_context`.
Teste de API: aplicar `split` → documento novo com 1 clipe a mais; `base_version` velha → 409.
**Verifique:** `uv run pytest tests/integration/api/test_timeline_ops.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · marcar `- [x] **F3-T11a**` · commit: `feat(timeline): rascunhos e operações validadas do editor`.

---

### F3-T11b · Desfazer/refazer no servidor + versões por autosave
**Branch:** `feat/f3-t11b-undo-redo` · **Tempo:** ~5 h (5 passos) · **Depende de:** F3-T11a
**Leia antes:** `docs/MODELO-DADOS.md` (`timeline_drafts`: "autosave cria nova versão a cada N operações ou 30 s").

**Passo 1 — Pilhas de desfazer (arquivo: `domain/timeline_history.py`; ~80 min)**
Estado por rascunho: `undo_stack` e `redo_stack` de pares `(op, op_inversa)` (guardados em `manual_edits`). `undo(doc)` aplica a inversa do topo e a move para o `redo_stack`; **uma nova operação limpa o `redo_stack`**. Limite de 200 itens.
Teste: `split` → `undo` → documento idêntico ao original (comparação profunda); `undo` → `redo` → igual ao pós-`split`; `split`, `undo`, nova `trim` → `redo` indisponível.
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_history.py -q` → verde.

**Passo 2 — Endpoints (arquivo: `api/timeline.py`; ~50 min)**
`POST …/timeline/actions/undo` e `…/redo` (`{"base_version"}`; 409 se vazio/stale, `timeline.nothing_to_undo`). Devolvem o documento e `can_undo`/`can_redo`.
**Verifique:** teste de API: 3 ops, 3 undos → documento original.

**Passo 3 — Versões por autosave (arquivo: `domain/timeline_drafts.py`; ~70 min)**
Cada **10 operações** ou **30 s** de inatividade desde a **última operação** (`updated_at`; o que vier primeiro, checado na próxima operação — sem *timer* no servidor), a versão atual é congelada (a pausa congela a versão como estava antes da operação que chega; edição contínua só congela pelo limite de operações) (`version + 1`, `is_current=true`; as anteriores ficam). `GET …/timeline/versions` lista; `POST …/versions/{n}/actions/restore` cria nova versão a partir da antiga. `now` por parâmetro nos testes.
Teste: 10 ops → versão 2; restaurar v1 → v3 com o conteúdo de v1.
**Verifique:** `uv run pytest tests/integration/api/test_timeline_versions.py -q` → verde.

**Passo 4 — Render congela uma cópia (arquivo: `pipeline/timeline.py`; ~60 min)**
`timeline.build` com `draft_id` lê o documento do rascunho (não regenera do roteiro) e grava a **cópia congelada** em `renders` (`timeline_draft_id`, `timeline`). Teste: editar o rascunho depois do render não altera `renders` já feito.
**Verifique:** teste de integração passa.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F3-T11b**` · commit: `feat(timeline): desfazer/refazer no servidor e versões por autosave`.

---

### F3-T12 · Compilador: textos sobrepostos
**Branch:** `feat/f3-t12-text-overlays` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T11a
**Leia antes:** `docs/plano/F1-3-render.md` (F1-T18: ASS), `docs/MODELO-DADOS.md` (`brand_kits`). Documentação do FFmpeg: filtro `ass` e `drawtext`.

**Passo 1 — Presets de texto (arquivo: `render/text_presets.py`; ~60 min)**
Presets com tokens do brand kit: `title` (grande, centro-superior, negrito), `lower_third` (canto inferior esquerdo, faixa semitransparente), `caption_top`. Cada preset define fonte, tamanho relativo à altura (`height × 0,07`), cor (`brand.colors.text`), contorno, posição (alinhamento ASS) e animação (só fade-in/out de 8 quadros). Teste: preset `title` em 720p → `Fontsize` 50.
**Verifique:** `uv run pytest tests/unit/render/test_text_presets.py -q` → verde.

**Passo 2 — Textos como eventos ASS (arquivo: `render/captions.py`; ~80 min)**
Textos usam o **mesmo arquivo ASS** do segmento, com estilos próprios (`Style: Title,…`) e `Dialogue` em tempo **local ao segmento**: o texto de `start_frame` 10 com 60 quadros num clipe que começa no quadro 0 vira `0:00:00.33 → 0:00:02.33` (10/30, 70/30). Texto que **atravessa** clipes é **cortado por segmento** (uma linha por clipe, mesmo conteúdo) — assim o texto entra no `segment_hash` de cada clipe e nada precisa ser re-renderizado fora dele.
Testes: texto dentro de 1 clipe; texto atravessando 2 → 2 `Dialogue`, tempos locais corretos; escape de `{`/`}`.
**Verifique:** `uv run pytest tests/unit/render/test_text_events.py -q` → verde.

**Passo 3 — Hash e comando (arquivos: `render/hashing.py`, `render/ffmpeg/segment.py`; ~50 min)**
O hash passa a incluir os eventos de texto locais (já cobertos por `captions`; **estenda** o campo para `overlays`). Golden: `segment_text_title.json`. Mudar só o texto de um clipe → hash daquele clipe muda; os vizinhos não.
**Verifique:** `uv run pytest tests/unit/render/test_hashing.py tests/unit/render/test_segment_command.py -q` → verde.

**Passo 4 — Render real (arquivo: `tests/integration/render/test_text_overlay.py`; ~60 min)**
Clipe de 2 s com `add_text` de 1 s → o quadro 15 **tem** pixels diferentes do mesmo quadro sem texto; o quadro 50 (texto já saiu) é **igual** (`sha256` do frame extraído).
**Verifique:** `uv run pytest tests/integration/render/test_text_overlay.py -q` → verde.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · revisão do `media-pipeline-expert` · marcar `- [x] **F3-T12**` · commit: `feat(render): textos sobrepostos com presets do brand kit`.

---

### F3-T13 · Compilador: segmentos de junção com `xfade`
**Branch:** `feat/f3-t13-xfade-junctions` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T11a
**Leia antes:** `docs/ARQUITETURA.md` §4.4 item 5 (junções), `docs/MODELO-DADOS.md` (`render_segments`: `kind="junction"`). Documentação do FFmpeg: filtro `xfade` (`transition`, `duration`, `offset`) — **confirme as transições disponíveis na versão do `ffmpeg.lock`** com `ffmpeg -h filter=xfade`.
**Resultado observável:** uma transição de 15 quadros entre A e B gera um segmento J(A,B); editar A invalida só A, J(A−1,A) e J(A,B).

**Passo 1 — Divisão A/B/J, função pura (arquivo: `render/junctions.py`; ~100 min)**
Dado `d` = quadros da transição entre A e B (sempre **par**; ímpar sobe para o par seguinte): o `xfade` sobrepõe dois trechos, mas o áudio mestre **não** encurta. Por isso A é renderizado sem seus últimos `d/2` quadros (A' = `A − d/2`), B sem os primeiros `d/2` (B' = `B − d/2`), e a junção J tem `d` quadros: `xfade` entre **A[fim−d/2 : fim+d/2]** e **B[início−d/2 : início+d/2]**. A parte além do fim de A e antes do início de B vem das **sobras (*handles*) do clipe fonte**; se não existirem (fonte acabou ou `in_frame` < `d/2`), repete-se o primeiro/último quadro (`tpad=stop_mode=clone` / `start_mode=clone`). Assim `A' + J + B' = A + B` exatamente, sem desvio de áudio.
```python
def split_for_junction(a_frames: int, b_frames: int, d: int) -> JunctionPlan
# d=15 -> d=16: A'=a-8, J=16, B'=b-8
```
Testes em tabela: (102, 111, 15) → `A'=94, J=16, B'=103`, soma 213 = 102+111; `d` > metade do menor clipe → `DomainError("transition.too_long")`.
**Verifique:** `uv run pytest tests/unit/render/test_junctions.py -q` → verde.

**Passo 2 — Comando do segmento de junção (arquivo: `render/ffmpeg/transitions.py`; ~110 min)**
```
ffmpeg -y -i a_tail.mp4 -i b_head.mp4
  -filter_complex "[0:v][1:v]xfade=transition=fade:duration=0.500000:offset=0,<filtros de cor do perfil>"
  -frames:v 16 <normalization_args do perfil>  junction.mp4
```
`a_tail` = A[fim−d/2 : fim+d/2] e `b_head` = B[início−d/2 : início+d/2], cada um com **exatamente `d` quadros** (extraídos já normalizados: `trim=start_frame=…:end_frame=…,setpts=PTS-STARTPTS`, com `tpad` clone quando faltar fonte). `duration = (d − 1) / fps` (6 casas) e `offset = 0`: com `d` quadros em cada entrada, a mistura vai de 0% B no 1º quadro a **100% B no último** (o quadro `d−1`), e a saída tem `d` quadros (`-frames:v d`). Com `d / fps` o último quadro de J ainda teria um resto de A e o corte para B' daria um pulo visível; medido com o FFmpeg do `ffmpeg.lock` (`render/ffmpeg/transitions.py`). Ex.: `d=16` a 30 fps → `duration=0.500000`. Presets (`kind`): `fade`, `fadeblack`, `wipeleft`, `slideleft`, `dissolve` (**só** os que existem no `ffmpeg.lock`; teste que lê `ffmpeg -h filter=xfade`). A normalização rígida é a **mesma** (ADR-004), inclusive para J.
Golden: `junction_fade_16.json`, `junction_wipeleft_16.json`.
**Verifique:** `uv run pytest tests/unit/render/test_transition_command.py -q` → verde.

**Passo 3 — `segment_hash` da junção (arquivo: `render/hashing.py`; ~50 min)**
Para `kind="junction"`: `H(clipe de A + ponto da fonte da cauda, clipe de B + ponto da fonte da cabeça, kind, d, perfil)` — só o que entra nos quadros de J. Legendas, textos sobrepostos e movimento não são queimados em J e ficam de fora. Plano (`render/diff.py`) e job (`render.junction`) usam a mesma função (`junction_digest`). O `scene_id` do plano guarda `from_scene_id`/`to_scene_id`. Testes: trocar o clipe ou o ponto de entrada de A → muda o hash de A, de J(A−1,A) e de J(A,B), **não** o de B nem o de J(B,C) (exatamente 3); mudar só a legenda de A → muda só A; paridade plano × job (o 2º build acha J no cache).
**Verifique:** `uv run pytest tests/unit/render/test_hashing.py -q -k junction` → verde.

**Passo 4 — Planejamento e job (arquivos: `render/diff.py`, `pipeline/render_segments.py`; ~80 min)**
`plan_render` (T02) passa a emitir `kind="junction"` para cada transição e a **encurtar** A e B conforme o passo 1. O job `render.segment` trata os dois tipos. Ordem da montagem: `A', J(A,B), B', J(B,C), C'…`.
Teste de integração (FFmpeg real curto): 3 clipes, transição entre 1–2: contagem de quadros do vídeo concatenado == soma original; mudar A re-renderiza **3** segmentos (A', J(A,B) e a junção anterior, se existir).
**Verifique:** `uv run pytest tests/integration/render/test_junction_render.py -q` → verde.

**Passo 5 — Sem desvio de áudio (arquivo: `tests/integration/render/test_junction_no_drift.py`; ~40 min)**
Montagem completa com 2 transições: `nb_read_frames` = `total_frames` da timeline e vídeo = áudio ±1 quadro (checagem do `render.assemble`).
**Verifique:** teste passa.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · revisão do `media-pipeline-expert` · marcar `- [x] **F3-T13**` · commit: `feat(render): segmentos de junção com xfade e invalidação mínima`.

---

### F3-T14 · Proxies 360p, miniaturas e forma de onda
**Branch:** `feat/f3-t14-proxies` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T02
**Leia antes:** `docs/ARQUITETURA.md` §5.2 (prévia com proxies), §4.7 (retenção).

**Passo 1 — Proxy de vídeo (arquivo: `render/proxies.py`; ~80 min)**
Por clipe: `scale=-2:360`, `-c:v libx264 -preset veryfast -crf 28 -g 15 -an -movflags +faststart` (GOP curto para *seek* rápido). **Cache por hash do asset fonte** (`proxy_hash = H(sha256 do asset, "proxy360")`); asset `kind="segment"`? Use `kind="video"` com `retention="ephemeral"` e `source.proxy_of`. Função pura `build_proxy_command` + golden.
**Verifique:** `uv run pytest tests/unit/render/test_proxies.py -q` → verde.

**Passo 2 — Miniaturas (arquivo: `render/proxies.py`; ~50 min)**
Tira de miniaturas por clipe: 1 quadro a cada 1 s (`fps=1,scale=-2:90`, `tile` opcional) → sprite JPEG + manifesto `{"interval_s": 1, "w": 160, "h": 90}`.
**Verifique:** teste real: clipe de 4 s → 4 miniaturas.

**Passo 3 — Forma de onda (arquivo: `render/waveform.py`; ~70 min)**
Do áudio mestre: picos por janela de 50 ms (`ffmpeg -i master.flac -ac 1 -f s16le -` lido em blocos; `numpy`? **sem dependência nova**: use `array` + `struct`), normalizado 0–255, guardado como JSON `{"sample_ms": 50, "peaks": [...]}` (tamanho ≤ 200 KB; decime se maior).
Teste: tom constante → picos ≈ iguais; silêncio → zeros.
**Verifique:** `uv run pytest tests/unit/render/test_waveform.py -q` → verde.

**Passo 4 — Job `proxy.build` e endpoints (arquivos: `pipeline/proxies.py`, `api/timeline.py`; ~80 min)**
`@job_handler("proxy.build")` (`ffmpeg`, prioridade **baixa** para não competir com o render): gera proxy + miniaturas por clipe e a forma de onda do áudio mestre; idempotente por hash. `GET /productions/{id}/timeline/media` → URLs por clipe (proxy, sprite) e da onda. Disparado quando a timeline é aberta no editor.
Teste: abrir o editor enfileira 1 job por clipe sem proxy; reabrir não enfileira.
**Verifique:** `uv run pytest tests/integration/pipeline/test_proxies_job.py -q` → verde.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · incluir proxies na política de retenção da F1-T28 (apagados com a produção publicada/abandonada) · marcar `- [x] **F3-T14**` · commit: `feat(render): proxies 360p, miniaturas e forma de onda`.

---

### F3-T15a · UI: timeline multitrilha (régua, zoom, trilhas)
**Branch:** `feat/f3-t15a-timeline-ui` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T11a, F3-T14
**Leia antes:** `docs/UI-UX.md` (aba Editor), `docs/FRONTEND.md` §7, §8 e §10.

**Passo 1 — Estado e API (arquivos: `frontend/src/features/editor/useTimeline.ts`, `timelineMath.ts`; ~80 min)**
`useTimeline(productionId)` com TanStack Query (`GET timeline`, `POST ops`); o **servidor é a verdade** (sem cópia local editável). `timelineMath.ts` (**puro**): `frameToPx(frame, zoom)`, `pxToFrame(px, zoom)` (arredonda para quadro inteiro), `rulerTicks(totalFrames, zoom, fps)` (marcas a cada 1/5/10/30 s conforme o zoom).
Testes: `zoom=2` px/quadro → `frameToPx(30) == 60`; `rulerTicks` a zoom baixo usa passos de 10 s.
**Verifique:** `pnpm test -- timelineMath` → verde.

**Passo 2 — Régua e zoom (arquivo: `…/editor/Ruler.tsx`; ~70 min)**
Régua com tempos `M:SS`, zoom por `Ctrl+roda`/botões `+`/`−` (limites 0,5–20 px/quadro), rolagem horizontal sincronizada com as trilhas.
**Verifique:** teste: botão `+` dobra o `px/quadro` até o limite.

**Passo 3 — Trilhas (arquivos: `…/editor/Track.tsx`, `ClipBlock.tsx`; ~110 min)**
Trilhas: **Vídeo** (clipes com miniaturas do T14), **Texto**, **Narração/Música** (forma de onda). `ClipBlock` com `role="button"`, rótulo (cena + duração), seleção por clique/Enter, foco visível. Largura = `frame_count × px/quadro` (arredondada).
**Verifique:** teste: documento com 2 clipes (102 e 111 quadros) a 1 px/quadro → larguras 102 e 111.

**Passo 4 — Painel do clipe selecionado (arquivo: `…/editor/Inspector.tsx`; ~60 min)**
Mostra e edita volume (`set_volume`), duração (somente leitura), transição de entrada. Campos nativos, rótulos em pt-BR.
**Verifique:** teste: alterar o volume envia `{"op":"set_volume",…}`.

**Passo 5 — Rota e casca (arquivo: `…/editor/EditorTab.tsx`; ~40 min)**
`?tab=editor` do Estúdio; estado de carregamento enquanto os proxies são gerados (`JobProgress`); `EmptyState` se ainda não há render/timeline.
**Verifique:** teste de componente.

**Passo 6 — Fechamento (~20 min)**
Gate do frontend · `jest-axe` limpo · revisão do `ui-reviewer` · marcar `- [x] **F3-T15a**` · commit: `feat(editor): timeline multitrilha com régua, zoom e trilhas`.

---

### F3-T15b · UI: playhead sincronizado ao player + snap
**Branch:** `feat/f3-t15b-playhead-snap` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T15a

**Passo 1 — Player de proxy (arquivo: `…/editor/PreviewPlayer.tsx`; ~110 min)**
Toca a **sequência de proxies** (um `<video>` por clipe com troca em `ended`, ou um `<video>` único alternando `src` com pré-carregamento do próximo) mais o áudio mestre (`<audio>`). **O áudio manda no relógio**: o playhead = `audio.currentTime × fps`; o vídeo acompanha (corrige se desviar > 2 quadros). Controles: espaço (play/pause), `J/K/L`, setas (±1 quadro), `Shift+setas` (±1 s).
**Verifique:** teste com `HTMLMediaElement` simulado: `timeupdate` do áudio em 3,4 s → playhead no quadro 102.

**Passo 2 — Playhead (arquivo: `…/editor/Playhead.tsx`; ~60 min)**
Linha vertical na régua e nas trilhas; clicar na régua faz *seek*; arrastar movimenta (`pointer events`); `aria-valuenow` em quadros (`role="slider"`).
**Verifique:** teste: clicar em `px=204` a 2 px/quadro → quadro 102.

**Passo 3 — Snap, função pura (arquivo: `…/editor/snap.ts`; ~60 min)**
`snapFrame(frame, targets, thresholdPx, zoom) -> {frame, snapped}`: alvos = bordas de clipes, playhead, marcadores de cena, texto; limiar 8 px. Exemplo: bordas em `[0, 102, 213]`, zoom 2 px/quadro, limiar 8 px (4 quadros): `snapFrame(100, …)` → `102`; `snapFrame(150, …)` → `150`, `snapped=false`.
**Verifique:** `pnpm test -- snap` → casos verdes.

**Passo 4 — Marcadores de cena (arquivo: `…/editor/SceneMarkers.tsx`; ~40 min)**
Marcadores por cena (da `scene_boundaries`) na régua; clicar leva o playhead; rótulo com a seção.
**Verifique:** teste de componente.

**Passo 5 — Fechamento (~20 min)**
Gate do frontend · `jest-axe` · revisão do `ui-reviewer` · marcar `- [x] **F3-T15b**` · commit: `feat(editor): playhead sincronizado ao áudio e snap`.

---

### F3-T16a · UI: aparar e dividir
**Branch:** `feat/f3-t16a-trim-split` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T15b, F3-T11b
**Leia antes:** Context7: `@dnd-kit/core` (ou *pointer events* puros) para arrastar bordas.

**Passo 1 — Dividir (arquivo: `…/editor/actions/split.ts`; ~50 min)**
Tecla `S` (ou botão **Dividir**) no playhead: `{"op":"split","clip":<clipe sob o playhead>,"at_frame":<quadro>}`; recusa se o ponto está a menos de 1 quadro da borda (desabilita o botão com `title`).
**Verifique:** teste: playhead no quadro 150 sobre c2 (102–213) envia `split at_frame 150`.

**Passo 2 — Arrastar bordas, `trim` (arquivo: `…/editor/ClipEdgeHandle.tsx`; ~110 min)**
Alças nas bordas do clipe; durante o arrasto mostra a **prévia local** (apenas visual) e o `snap` (T15b); ao soltar envia **uma** operação `trim` com `delta` em quadros inteiros. Teclado: com o clipe focado, `[`/`]` aparam 1 quadro (`Shift` = 1 s) no início/fim.
**Verifique:** teste: arrastar 24 px a 2 px/quadro → `trim delta=12`; soltar fora dos limites → recusa com mensagem.

**Passo 3 — Otimismo seguro (arquivo: `…/editor/useTimeline.ts`; ~70 min)**
Aplica a operação **localmente só para exibir** enquanto o servidor responde (o próprio `apply_op` não existe no cliente: use uma **prévia simples** de trim/split) e, na resposta, **substitui** pelo documento do servidor; em erro (409/422) reverte e mostra o motivo. Nada de estado local divergente.
**Verifique:** teste: servidor devolve 422 → o clipe volta ao tamanho original e aparece o `title` do erro.

**Passo 4 — Desfazer/refazer (arquivo: `…/editor/Toolbar.tsx`; ~50 min)**
`Ctrl+Z`/`Ctrl+Shift+Z` chamam `…/actions/undo|redo` (T11b); botões com `can_undo/can_redo`.
**Verifique:** teste: `Ctrl+Z` chama `undo`.

**Passo 5 — Fechamento (~20 min)**
Gate do frontend · `jest-axe` · revisão do `ui-reviewer` · marcar `- [x] **F3-T16a**` · commit: `feat(editor): aparar e dividir clipes com snap e desfazer`.

---

### F3-T16b · UI: mover, excluir (*ripple*), atalhos, desfazer/refazer
**Branch:** `feat/f3-t16b-move-delete` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T16a

**Passo 1 — Mover com dnd-kit (arquivo: `…/editor/ClipBlock.tsx`; ~120 min)**
`useDraggable` por clipe com `KeyboardSensor` + `PointerSensor`; ao soltar calcula o índice de destino (pelo ponto médio) e envia `{"op":"move","clip":…,"to_index":N}`. Indicador de inserção (linha) durante o arrasto. Teclado: `Alt+←/→` move o clipe focado uma posição.
**Verifique:** teste: soltar o clipe 2 antes do 1 envia `to_index: 0`.

**Passo 2 — Excluir (*ripple*) (arquivo: `…/editor/actions/delete.ts`; ~50 min)**
`Delete`/`Backspace` com clipe selecionado: `delete` com `ripple: true`; `Shift+Delete` deixa o buraco? **Não** (o modelo é magnético): só ripple. `ConfirmDialog` quando o clipe tem texto ou transição ligados.
**Verifique:** teste: `Delete` envia `ripple: true`.

**Passo 3 — Mapa de atalhos (arquivo: `…/editor/shortcuts.ts`; ~60 min)**
Tabela única (também exibida em **Ajuda › Atalhos do editor**): `Espaço` play/pause, `S` dividir, `Delete` excluir, `Ctrl+Z/Shift+Z` desfazer/refazer, `+`/`−` zoom, `←/→` quadro, `Alt+←/→` mover. Desativados em campos de texto (hook da F0-T27).
**Verifique:** teste em tabela: cada atalho dispara a ação (e nenhum dispara dentro de `input`).

**Passo 4 — Autosave visível (arquivo: `…/editor/SaveStatus.tsx`; ~40 min)**
Indicador "Salvo · versão 5" com `aria-live="polite"` (usa `GET versions` e a resposta das operações).
**Verifique:** teste de componente.

**Passo 5 — Fechamento (~20 min)**
Gate do frontend · `jest-axe` · revisão do `ui-reviewer` (teclado completo) · `# TODO(F3-T28)` · marcar `- [x] **F3-T16b**` · commit: `feat(editor): mover, excluir com ripple e atalhos`.

---

### F3-T17 · UI: textos com presets e prévia sobre o player
**Branch:** `feat/f3-t17-text-ui` · **Tempo:** ~6 h (4 passos) · **Depende de:** F3-T12, F3-T15b

**Passo 1 — Trilha e criação de texto (arquivos: `…/editor/text/TextTrack.tsx`, `AddText.tsx`; ~100 min)**
Botão **Adicionar texto** no playhead (`add_text` com 2 s e o preset escolhido); blocos arrastáveis/aparáveis na trilha de texto (reusa `trim` e `move` **para textos** com `clip` = id do texto; estenda a API da T11a com `edge`/`delta` também para `texts[]` se ainda não houver, **com teste**).
**Verifique:** teste: criar texto no quadro 90 envia `add_text start_frame=90`.

**Passo 2 — Presets e edição (arquivo: `…/editor/text/TextInspector.tsx`; ~80 min)**
Escolha de preset (`title`, `lower_third`, `caption_top`) com miniatura, campo de texto (limite 80 caracteres), tamanho de duração. Cores **só** pelo brand kit (sem seletor livre).
**Verifique:** teste: trocar o preset envia a operação de edição de texto.

**Passo 3 — Prévia sobre o player (arquivo: `…/editor/text/TextOverlay.tsx`; ~100 min)**
Sobrepõe o texto (HTML/CSS com os mesmos tamanhos relativos do preset: `height × 0,07`) ao `PreviewPlayer` enquanto o playhead está dentro do intervalo. É **aproximação**; o botão "Renderizar trecho" (T21) mostra o resultado fiel. Aviso discreto "prévia aproximada".
**Verifique:** teste: playhead dentro do intervalo mostra o texto; fora, não.

**Passo 4 — Fechamento (~20 min)**
Gate do frontend · `jest-axe` · revisão do `ui-reviewer` · marcar `- [x] **F3-T17**` · commit: `feat(editor): textos com presets e prévia sobre o player`.

---

### F3-T18 · UI: transições com presets
**Branch:** `feat/f3-t18-transitions-ui` · **Tempo:** ~5 h (4 passos) · **Depende de:** F3-T13, F3-T15b

**Passo 1 — Marcadores de transição (arquivo: `…/editor/transitions/JunctionHandle.tsx`; ~80 min)**
Entre clipes vizinhos aparece um botão **＋** (e um losango quando já há transição). Clicar abre o seletor.
**Verifique:** teste: 3 clipes → 2 pontos de junção.

**Passo 2 — Seletor de presets (arquivo: `…/editor/transitions/TransitionPicker.tsx`; ~90 min)**
Presets: Nenhuma, Fade, Fade preto, Deslizar, Dissolver (apenas os suportados pelo `ffmpeg.lock`; obtenha a lista do backend `GET /api/v1/render/transitions`, que lê o FFmpeg fixado). Duração em quadros (15 por padrão; máx. metade do menor clipe, validado também no cliente com a mesma mensagem). Envia `set_transition`.
Teste: `d` maior que o permitido → botão desabilitado com o motivo.
**Verifique:** `pnpm test -- TransitionPicker` → verde.

**Passo 3 — Representação nas trilhas (arquivo: `…/editor/transitions/TransitionBlock.tsx`; ~60 min)**
Bloco hachurado sobre a junção (padrão **e** rótulo "Fade 0,5 s", nunca só cor). Aviso quando a transição "consome" quadros dos clipes vizinhos (regra do T13: metade de cada lado).
**Verifique:** teste de componente.

**Passo 4 — Fechamento (~20 min)**
Gate do frontend · `jest-axe` · revisão do `ui-reviewer` · marcar `- [x] **F3-T18**` · commit: `feat(editor): transições com presets`.

---

### F3-T19 · Áudio: volume por trilha e clipe, fades, ducking editável
**Branch:** `feat/f3-t19-audio-editing` · **Tempo:** ~6 h (5 passos) · **Depende de:** F3-T15b, F1-T16
**Leia antes:** `docs/plano/F1-3-render.md` (F1-T16: grafo do áudio mestre).

**Passo 1 — Parâmetros editáveis no documento (arquivo: `domain/timeline_doc.py`; ~50 min)**
`audio`: `music_volume` (0–1), `duck_threshold`, `duck_ratio` (1–20), `fade_in_frames`, `fade_out_frames`, e `volume` por clipe (já existe). Operação nova `set_audio` (`{"op":"set_audio","music_volume":0.18,"fade_out_frames":45}`) com inversa e golden test.
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_ops.py -q -k audio` → verde.

**Passo 2 — Refazer o áudio mestre, grafo puro (arquivo: `render/audio_master.py`; ~90 min)**
O grafo da F1-T16 passa a aplicar `volume` **por trecho de narração** (`volume=0.8:enable='between(t,3.4,7.1)'`) e `afade=t=in:st=0:d=1.5` / `afade=t=out:st=<fim-1.5>:d=1.5` na trilha final. As fronteiras **não mudam** (volume e fade não alteram duração) — teste prova que `scene_boundaries` ficam iguais. Golden: `audio_master_edited.json`.
**Verifique:** `uv run pytest tests/unit/render/test_audio_master_graph.py -q` → verde.

**Passo 3 — Re-render só do áudio (arquivo: `pipeline/audio_master.py`; ~60 min)**
Mudança só de áudio refaz `audio.master` (novo `content_hash`) e a **montagem** (`render.assemble`); **os segmentos de vídeo não são re-renderizados** (a prova é contar os jobs `render.segment`: 0). Teste de integração.
**Verifique:** `uv run pytest tests/integration/pipeline/test_audio_only_edit.py -q` → verde.

**Passo 4 — UI de áudio (arquivos: `…/editor/audio/AudioPanel.tsx`, `VolumeSlider.tsx`; ~90 min)**
Painel com sliders nativos (`<input type="range">`, rótulo e valor em texto), fades (segundos → quadros), ducking (limiar e intensidade com **Padrão**). Prévia **aproximada** no navegador via `GainNode` (Web Audio) apenas para volume/fade; ducking só no render fiel (T21) — avisar.
**Verifique:** testes de componente: mover o slider de música envia `set_audio`.

**Passo 5 — Fechamento (~20 min)**
Gates · revisão do `media-pipeline-expert` e do `ui-reviewer` · marcar `- [x] **F3-T19**` · commit: `feat(audio): volume, fades e ducking editáveis com re-render só do áudio`.

---

### F3-T20 · *Rebase* das edições ao regenerar roteiro ou narração
**Branch:** `feat/f3-t20-rebase` · **Tempo:** ~7 h (5 passos) · **Depende de:** F3-T11b
**Leia antes:** `docs/MODELO-DADOS.md` (`timeline_drafts`: `manual_edits`, `based_on_script_id`, `based_on_voiceover_id`), `docs/ARQUITETURA.md` §5.2 (*rebase*).

**Passo 1 — Casar cenas antigas e novas, função pura (arquivo: `domain/timeline_rebase.py`; ~100 min)**
`match_scenes(old_scenes, new_scenes) -> dict[old_id, new_id | None]`: por **igualdade de `content_hash`**, depois por posição **e** similaridade de narração (`SequenceMatcher > 0.7`). Exemplo: roteiro v1 `[hook, A, B, cta]`, v2 `[hook, A', B, C, cta]` → hook→hook, A→A' (similar), B→B, cta→cta, **C novo**.
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_rebase.py -q -k match` → verde.

**Passo 2 — Reaplicar operações (arquivo: `domain/timeline_rebase.py`; ~120 min)**
`rebase(draft, new_doc, mapping) -> RebaseResult(doc, conflicts)`: reaplica `manual_edits` na ordem. Regras:
- operação sobre clipe cuja cena **foi mapeada** → reaplica no novo clipe;
- `trim` com `delta` que excede a **nova** duração → aplica o máximo possível e registra **conflito** `trim_clamped`;
- operação sobre cena **removida** → descartada com conflito `scene_removed`;
- texto/transição presos a cena mapeada → mantidos; presos a removida → conflito;
- cena `locked` (F3-T03) nunca é substituída: casa só pelo mesmo `content_hash`; reescrita, as edições dela viram conflito `scene_locked_changed` (`scene` = id antigo), nunca reaplicadas noutra cena.
Testes em tabela com o exemplo do passo 1 (trim em A, texto em B, transição entre B e C novo → `transition_orphan`).
**Verifique:** `uv run pytest tests/unit/domain/test_timeline_rebase.py -q` → verde.

**Passo 3 — Integração no fluxo (arquivo: `pipeline/timeline.py`; ~60 min)**
Ao regenerar roteiro ou narração com rascunho editado, `timeline.build` roda o *rebase* e cria **nova versão** do rascunho (`based_on_*` atualizados); os conflitos ficam em `document.conflicts[]`. A versão anterior continua acessível (T11b).
Teste de integração com Fakes: editar, regenerar o roteiro → nova versão com as edições preservadas e 1 conflito.
**Verifique:** `uv run pytest tests/integration/pipeline/test_rebase_flow.py -q` → verde.

**Passo 4 — UI de conflitos (arquivos: `frontend/src/features/editor/conflicts/*`; ~90 min)**
Faixa no topo do editor "3 edições precisam de revisão" → lista com ícone **e** texto, ação por item: **Aplicar mesmo assim**, **Descartar**, **Ir para o clipe**. Sem conflitos pendentes, a faixa some.
**Verifique:** teste: descartar remove o item e chama o endpoint.

**Passo 5 — Fechamento (~20 min)**
Gates · revisão do `ui-reviewer` · marcar `- [x] **F3-T20**` · commit: `feat(timeline): rebase das edições ao regenerar roteiro ou narração`.

---

### F3-T21 · "Renderizar trecho" (prévia fiel) + E2E do editor
**Branch:** `feat/f3-t21-render-range-e2e` · **Tempo:** ~7 h (5 passos) · **Depende de:** F3-T16b, F3-T17, F3-T18
**Leia antes:** `docs/ARQUITETURA.md` §5.2 (Renderizar trecho), `docs/plano/F1-4-publicacao-e-ui.md` (F1-T29, padrão de E2E).
**Resultado observável:** o usuário marca um trecho de até 10 s e vê o render **fiel** (mesmo compilador do final).

**Passo 1 — Recorte da timeline, função pura (arquivo: `render/range.py`; ~80 min)**
`slice_timeline(doc, start_frame, end_frame) -> doc`: mantém os clipes que intersectam o intervalo, **apara** os das bordas (via `in_frame`/`frame_count`), reposiciona em 0, preserva textos e transições que caibam; áudio mestre recortado com `-ss/-t` em quadros convertidos para segundos **exatos** (`frame / fps`). Limite 10 s (`DomainError("range.too_long")`).
Teste: intervalo 90–210 sobre c1(0–102), c2(102–213) → c1' (12 quadros), c2' (108 quadros), soma 120.
**Verifique:** `uv run pytest tests/unit/render/test_range.py -q` → verde.

**Passo 2 — Job `render.range` (arquivo: `pipeline/render_range.py`; ~90 min)**
Mesmo caminho do render final (`plan_render` → `render.segment` → `render.assemble`) sobre a timeline recortada, **usando o mesmo cache** (os segmentos idênticos não re-renderizam); saída `retention="ephemeral"` (apagada em 24 h pela limpeza). Prioridade alta (`priority=10`). Endpoint `POST …/timeline/actions/render-range` `{"start_frame","end_frame"}` → 202.
Teste com FFmpeg real curto: trecho de 4 s → MP4 com `nb_read_frames` == 120 e A/V ±1 quadro.
**Verifique:** `uv run pytest tests/integration/pipeline/test_render_range.py -q` → verde.

**Passo 3 — UI (arquivo: `frontend/src/features/editor/RenderRangeButton.tsx`; ~70 min)**
Seleciona o intervalo na régua (arrastar) ou **Renderizar 5 s a partir do playhead**; mostra `JobProgress` e abre o resultado num `<video>` em diálogo. Aviso "prévia fiel; o render final usa o mesmo compilador".
**Verifique:** teste: o botão envia o intervalo em quadros.

**Passo 4 — E2E do editor (arquivos: `frontend/e2e/editor.spec.ts`, `backend/tests/e2e/test_editor_flow.py`; ~120 min)**
Backend com fakes (padrão da F1-T29), FFmpeg real curto. Fluxo: abrir o editor → dividir → aparar → adicionar texto → transição → desfazer → renderizar trecho → render final. Asserts de backend: contagem de segmentos re-renderizados (só os afetados), `nb_read_frames` == `total_frames`, A/V ±1 quadro, **render final == prévia** (quadros do trecho extraído iguais ao mesmo intervalo do final por `sha256` de 3 frames amostrados). Playwright **nos temas claro e escuro** + `axe`.
**Verifique:** `uv run pytest tests/e2e/test_editor_flow.py -q` e `pnpm e2e -g editor` → verdes.

**Passo 5 — Fechamento (~20 min)**
Todos os gates · revisão do `media-pipeline-expert` e do `ui-reviewer` · marcar `- [x] **F3-T21**` · commit: `feat(editor): renderizar trecho com prévia fiel e E2E do editor`. Critério de aceite da F3 (parte do editor): vídeo editado renderiza igual à prévia.
