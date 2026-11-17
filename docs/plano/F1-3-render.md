# F1, MVP YouTube (parte 3): timeline, áudio mestre, render, legendas, montagem e thumbnails

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F1-T15 a F1-T20.
> **Leia antes de qualquer tarefa desta parte:** `docs/ARQUITETURA.md` §4.4 (estratégia de render, ADR-004) inteira e `.claude/agents/media-pipeline-expert.md`. Ao final de cada tarefa, peça revisão ao agente `media-pipeline-expert`. Para falhas de render use a skill `render-debug`.
> Regras que não se negociam: **áudio mestre primeiro**; segmentos **só de vídeo** com **quadros exatos**; **normalização rígida igual** para todo segmento; `segment_hash` **independente de posição**. Render pesado só em **job** (nunca no processo da API) e com FFmpeg do `ffmpeg.lock`.
> Testes de render usam clipes de 1–3 s gerados com `-f lavfi` (fixtures em `backend/tests/fixtures/media.py`, escopo de sessão). Se o FFmpeg faltar, o teste **falha** com a dica `python scripts/fetch-ffmpeg` (não "pula").

---

### F1-T15 · Spec da Timeline JSON + `timeline.build` (16:9) com grade de quadros
**Branch:** `feat/f1-t15-timeline-spec` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T10, F1-T13
**Leia antes:** `docs/ARQUITETURA.md` §4.4 itens 1 e 2, `docs/MODELO-DADOS.md` (`audio_masters`, `renders`).

**Passo 1 — Grade de quadros, função pura (arquivo: `render/framegrid.py`; ~60 min)**
Regra cumulativa (ADR-004): `frame_i = round(t_i × fps)` e a cena *i* recebe `frame_{i+1} − frame_i` quadros.
```python
def build_frame_grid(boundaries_s: list[float], fps: int) -> list[tuple[int, int]]:
    """boundaries_s = [0, t1, ..., total]. Devolve [(start_frame, frame_count), ...]."""
```
Exemplo (fps 30): `boundaries_s = [0, 3.4, 7.1, 10.0]` → quadros acumulados `[0, 102, 213, 300]` → `[(0, 102), (102, 111), (213, 87)]`; soma = 300 = `round(10.0 × 30)`.
Use `round` de Python? Cuidado: `round(x)` arredonda para o par em empates (0,5). Escreva `int(math.floor(x + 0.5))` para meio **para cima** e teste `build_frame_grid([0, 0.0167, 0.05], 30)`.
Testes (tabela): o exemplo acima; 15 limites irregulares → soma dos `frame_count` **igual** a `round(total × fps)` (propriedade, sem acumular desvio); limites não crescentes → `ValueError`.
**Verifique:** `uv run pytest tests/unit/render/test_framegrid.py -q` → verde.

**Passo 2 — Documento da Timeline (arquivos: `render/timeline.py`, `docs/referencia-tecnica/timeline-render.md`; ~90 min)**
Modelos Pydantic (`version = 1`):
```json
{
  "version": 1, "variant": "long_16x9",
  "profile": {"width": 1280, "height": 720, "fps": 30},
  "audio": {"asset_id": "…", "duration_s": 10.0},
  "scenes": [
    {"scene_id": "…", "index": 0, "start_frame": 0, "frame_count": 102,
     "clip": {"asset_id": "…", "in_s": 0.0, "motion": "fit"},
     "captions": [{"start_s": 0.0, "end_s": 1.4, "text": "Olá, tudo bem?"}],
     "transition_in": null, "transition_out": null}
  ],
  "total_frames": 300
}
```
`motion` ∈ `fit` (vídeo), `ken_burns` (imagem). Crie `docs/referencia-tecnica/timeline-render.md` (pt-BR) com este formato, a regra da grade e o que entra no hash (ver T17a). Teste: serializar e carregar o exemplo acima dá o mesmo objeto; `total_frames` != soma dos `frame_count` → `ValidationError`.
**Verifique:** `uv run pytest tests/unit/render/test_timeline.py -q` → verde.

**Passo 3 — `timeline.build` (arquivo: `pipeline/timeline.py`; ~100 min)**
`@job_handler("timeline.build")`: payload `{"production_id", "variant": "long_16x9"}`. Lê o `audio_masters` da produção (`scene_boundaries`, produzido no T16), monta a lista de limites em segundos, chama `build_frame_grid`, monta o documento com o clipe resolvido de cada cena, grava em `renders` (`status="pending"`, `timeline` congelada, `timeline_hash = sha256(JSON canônico)`) e enfileira `render.segment` (um job por cena; `required_capability="ffmpeg"`). **Os tempos vêm do áudio real medido, nunca do roteiro.**
Teste com um `audio_masters` de fixture (limites `[0, 3.4, 7.1, 10.0]`): `renders.timeline` tem 3 cenas com os `frame_count` do passo 1 e 3 jobs `render.segment` na fila.
**Verifique:** `uv run pytest tests/integration/pipeline/test_timeline_build.py -q` → verde.

**Passo 4 — Imagens e `ken_burns` na spec (~30 min)**
Se o asset da cena for imagem (`kind="image"`), `motion="ken_burns"` com parâmetros fixos (`zoom_start=1.0`, `zoom_end=1.12`). Teste: cena com imagem → `motion == "ken_burns"`.
**Verifique:** teste passa.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · `python scripts/check_docs.py` · marcar `- [x] **F1-T15**` · commit: `feat(render): especificação da Timeline JSON, grade de quadros e job timeline.build`.

---

### F1-T16 · `audio.master`: concatenação, trilha com ducking, `loudnorm`, fronteiras
**Branch:** `feat/f1-t16-audio-master` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T10, F1-T12
**Leia antes:** `docs/ARQUITETURA.md` §4.4 item 1, `docs/MODELO-DADOS.md` (`audio_masters`).

**Passo 1 — Modelo e migração (arquivo: `db/models/audio_master.py`; ~35 min)**
Campos do modelo de dados (`scene_boundaries` em `JSON`: `[{scene_id, start_s, end_s, start_frame, frame_count}]`). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Normalizar cada narração e medir (arquivo: `render/audio_master.py`; ~80 min)**
Converta cada áudio de cena para **WAV 48 kHz estéreo 16-bit** (`-ar 48000 -ac 2 -c:a pcm_s16le`) e meça a duração pelo **número de amostras** (`ffprobe -show_streams` → `duration_ts` com `time_base 1/48000`), não pelo texto. Isso evita erro de arredondamento do MP3. Função `measure_scene_boundaries(wav_paths) -> list[float]` devolve limites acumulados em segundos.
Teste real: 3 tons de 1,0 s / 1,5 s / 0,5 s → limites `[0, 1.0, 2.5, 3.0]` (tolerância 1 ms).
**Verifique:** `uv run pytest tests/integration/render/test_audio_boundaries.py -q` → verde.

**Passo 3 — Mixagem com ducking e `loudnorm` (arquivo: `render/audio_master.py`; ~120 min)**
Monte o *filter graph* como **função pura** que devolve a lista de argumentos (testável por golden). Sem trilha: `concat → loudnorm`. Com trilha:
```
[0:a][1:a]…concat=n=N:v=0:a=1[narr];
[narr]asplit=2[narr_a][narr_b];
[N:a]aloop=loop=-1:size=2e9,volume=0.25[music];
[music][narr_a]sidechaincompress=threshold=0.05:ratio=8:attack=20:release=400[ducked];
[narr_b][ducked]amix=inputs=2:duration=first:normalize=0[mix];
[mix]loudnorm=I=-14:TP=-1.5:LRA=11[out]
```
Saída: `-map "[out]" -ar 48000 -ac 2 -c:a flac` (FLAC: sem perda; o AAC é gerado **uma só vez** na montagem, T19). `-t <duração total da narração>` corta a trilha em loop. O alvo `I=-14` vem de `audio.loudness_lufs` (configurável).
Teste golden (`tests/golden/audio_master_with_music.json`): a lista de argumentos para 3 cenas + trilha. Teste real: 3 tons + trilha → arquivo com duração = soma das narrações (±1 amostra).
**Verifique:** `uv run pytest tests/unit/render/test_audio_master_graph.py tests/integration/render/test_audio_master.py -q` → verde. (Regerar golden só com `UPDATE_GOLDEN=1` e revisão humana do diff.)

**Passo 4 — Job `audio.master` (arquivo: `pipeline/audio_master.py`; ~80 min)**
`@job_handler("audio.master")` (`required_capability="ffmpeg"`): baixa os `scene_audio` do `voiceovers`, mede as fronteiras, mixa, `ingest` do FLAC (`kind="audio"`), calcula `start_frame/frame_count` com `build_frame_grid` (T15) usando o `fps` do perfil, grava `audio_masters` (`content_hash` = hash dos insumos + `mix_params`) e enfileira `timeline.build`. Cache: mesmo `content_hash` → não refaz.
Teste: com Fakes e tons reais curtos, `scene_boundaries` tem N itens com `frame_count` somando `round(total × fps)`; rodar de novo não invoca o FFmpeg (cache).
**Verifique:** `uv run pytest tests/integration/pipeline/test_audio_master_job.py -q` → verde.

**Passo 5 — Trilhas do projeto (~40 min)**
Trilha opcional vem de `brand_kits` (T20) ou de um asset `kind="music"` escolhido na configuração `video` (`music_asset_id`, `music_volume`). Sem trilha, pula o ducking. **Licença** do asset fica em `source.license` (usada pela conformidade, T22).
**Verifique:** teste com e sem trilha.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T16**` · commit: `feat(audio): áudio mestre com ducking, loudnorm e fronteiras medidas`.

---

### F1-T17a · Compilador de segmento só de vídeo
**Branch:** `feat/f1-t17a-segment-compiler` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T12, F1-T15, F1-T16
**Leia antes:** `docs/ARQUITETURA.md` §4.4 itens 3, 6 e 8; `docs/MODELO-DADOS.md` (`render_segments`, regra do `segment_hash`).

**Passo 1 — Modelo `RenderSegment` e migração (arquivos: `db/models/render.py`; ~45 min)**
`renders` e `render_segments` conforme o modelo (índice em `segment_hash`). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — `segment_hash` (arquivo: `render/hashing.py`; ~60 min)**
```python
def segment_hash(scene: SceneSpec, profile: RenderProfile) -> str:
    return sha256_json({
        "clip_asset_sha": scene.clip.asset_sha256, "in_s": scene.clip.in_s, "motion": scene.clip.motion,
        "captions": scene.captions,            # cues LOCAIS (T18)
        "frame_count": scene.frame_count,
        "transition_in": scene.transition_in, "transition_out": scene.transition_out,
        "profile": profile.hash(),             # já inclui a versão do FFmpeg
    })
```
**Não** entram `start_frame`, `index` nem posição. Testes: mover a cena (mudar `start_frame` e `index`) → **mesmo** hash; mudar `frame_count` → hash diferente; mudar uma cue → diferente; mudar o perfil → diferente.
**Verifique:** `uv run pytest tests/unit/render/test_hashing.py -q` → verde.

**Passo 3 — Construtor de comando, função pura (arquivo: `render/ffmpeg/segment.py`; ~120 min)**
```python
def build_segment_command(scene: SceneSpec, profile: RenderProfile, clip: Path, out: Path,
                          ass: Path | None, ffmpeg: str) -> list[str]
```
Esboço para `motion="fit"` (vídeo de 30 fps, 102 quadros):
```
ffmpeg -y -hide_banner -ss {in_s} [-stream_loop -1] -i clip.mp4
  -vf "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,fps=30,setsar=1,format=yuv420p[,ass=seg.ass]"
  -frames:v 102  <normalization_args do perfil>  out.mp4
```
- `-stream_loop -1` **antes** do `-i` quando o clipe é mais curto que `frame_count / fps` (`loop=true` no asset);
- `-frames:v N` é o que **garante** os quadros exatos; nunca confie só em `-t`;
- imagem (`ken_burns`): `-loop 1 -i img.jpg -vf "scale=2560:-2,zoompan=z='min(1.0+0.12*on/{N},1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1280x720:fps=30,format=yuv420p"` com `-frames:v N`;
- `ass=` só entra quando há cues (T18); caminho escapado para o filtro (`:` e `\` em caminhos Windows precisam de escape; teste com `C:\dados\seg.ass`).
Testes golden: `tests/golden/segment_fit.json`, `segment_fit_loop.json`, `segment_ken_burns.json` (a lista de argumentos, com caminhos relativos normalizados). Regerar só com `UPDATE_GOLDEN=1`.
**Verifique:** `uv run pytest tests/unit/render/test_segment_command.py -q` → verde.

**Passo 4 — Execução e checagem de quadros (arquivo: `render/ffmpeg/segment.py`; ~70 min)**
`async def render_segment(...)`: roda via `render/ffmpeg/run.py` (T12) com `timeout`; depois confere com `ffprobe -count_frames -select_streams v:0 -show_entries stream=nb_read_frames` que o arquivo tem **exatamente** `frame_count` quadros; senão `RenderError("render.frame_mismatch")`.
Teste real: cena de 47 quadros a 30 fps → arquivo com 47 quadros.
**Verifique:** `uv run pytest tests/integration/render/test_render_segment.py -q` → verde.

**Passo 5 — Job `render.segment` com cache (arquivo: `pipeline/render_segments.py`; ~80 min)**
`@job_handler("render.segment")` (`required_capability="ffmpeg"`): calcula o `segment_hash`; se já existe `render_segments`/asset com esse hash **em qualquer render do projeto** → só liga o registro (cache entre versões); senão renderiza, `ingest` (`kind="segment"`, `retention="until_published"`), grava. Quando todos os segmentos do render estão prontos, enfileira `render.assemble` (T19). Slots de render: respeite `render.slots` (padrão 1) pela capacidade/concorrência do worker.
Teste: 3 cenas → 3 renders do FFmpeg; **repetir** → 0 renders (cache); mudar o texto de 1 cena → só 1 render.
**Verifique:** `uv run pytest tests/integration/pipeline/test_render_segments_job.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `media-pipeline-expert` · marcar `- [x] **F1-T17a**` · commit: `feat(render): compilador de segmentos só de vídeo com quadros exatos e cache por hash`.

---

### F1-T17b · Golden tests do compilador + concatenação de 15 segmentos sem desvio
**Branch:** `feat/f1-t17b-golden-concat` · **Tempo:** ~4 h (4 passos) · **Depende de:** F1-T17a

**Passo 1 — Fixtures de mídia (arquivo: `backend/tests/fixtures/media.py`; ~50 min)**
Fixtures de sessão que geram com o FFmpeg: `clip_video_3s` (`testsrc2`, 30 fps), `clip_video_vfr` (30→24 fps variável, para provar a normalização), `clip_image` (JPEG), `tone_*`. Cache em `tmp_path_factory`.
**Verifique:** teste que usa cada fixture e confirma a duração com `ffprobe_json`.

**Passo 2 — Cobertura dos golden tests (arquivo: `tests/unit/render/test_segment_command.py`; ~50 min)**
Acrescente casos: com `ass`, com clipe curto (loop), `ken_burns`, perfil 1080p, encoder desconhecido (cai para `libx264`). Cada um com seu JSON.
**Verifique:** `uv run pytest tests/unit/render -q` → verde; `git status` mostra os golden novos (revise o diff).

**Passo 3 — Concatenação de 15 segmentos (arquivo: `tests/integration/render/test_concat_no_drift.py`; ~100 min)**
Renderize 15 segmentos com `frame_count` irregulares (ex.: `[47, 61, 30, 99, 12, 75, 33, 58, 41, 90, 27, 64, 18, 83, 52]`, soma 790) a partir das fixtures (inclua o clipe VFR), concatene com o *concat demuxer* `-c copy` e prove:
- `nb_read_frames` do vídeo final == **790** (exato);
- `duration` do vídeo == `790/30` s (±1 quadro);
- nenhum aviso de timestamps não monotônicos no `stderr`.
Segundo teste: os mesmos 15 com **um** segmento re-renderizado depois (mesmo hash) → arquivo idêntico em quadros.
**Verifique:** `uv run pytest tests/integration/render/test_concat_no_drift.py -q` → 2 passed (tempo típico < 60 s).

**Passo 4 — Fechamento (~10 min)**
Gate do backend · marcar `- [x] **F1-T17b**` · commit: `test(render): golden tests do compilador e concatenação de 15 segmentos sem desvio`.

---

### F1-T18 · Legendas ASS por segmento
**Branch:** `feat/f1-t18-captions` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T09, F1-T17a
**Leia antes:** `docs/ARQUITETURA.md` §4.4 item 4.

**Passo 1 — Formatação de tempo ASS (arquivo: `render/captions.py`; ~30 min)**
`ass_time(seconds) -> str` no formato `H:MM:SS.cc` (centésimos, arredondados com `floor(x*100 + 0.5)`): `ass_time(3.456) == "0:00:03.46"`; `ass_time(62.0) == "0:01:02.00"`; `ass_time(3725.5) == "1:02:05.50"`.
**Verifique:** testes passam.

**Passo 2 — Chunker de cues, função pura (arquivo: `render/captions.py`; ~120 min)**
```python
def chunk_cues(words: list[WordTiming], *, max_chars: int = 42, max_lines: int = 2,
               max_duration_s: float = 3.5) -> list[Cue]
```
Regras: acumula palavras até estourar `max_chars × max_lines` ou `max_duration_s`; **prefere quebrar após pontuação** (`.,;:!?`); nunca deixa uma cue com uma única palavra curta no fim se der para juntar à anterior; a cue vai do `start` da 1ª palavra ao `end` da última. Chame **por cena** (palavras locais): uma frase **nunca atravessa** a fronteira da cena porque o chunker só vê as palavras daquela cena.
Exemplo: palavras de "Olá, tudo bem com você? Hoje vamos falar de sono." (tempos de 0,3 s cada) → 2 cues: `"Olá, tudo bem com você?"` e `"Hoje vamos falar de sono."`.
Testes: o exemplo; texto longo sem pontuação quebra por `max_chars`; lista vazia → `[]`; todas as cues dentro de `[0, duração da cena]`.
**Verifique:** `uv run pytest tests/unit/render/test_captions.py -q` → verde.

**Passo 3 — Escrever o arquivo ASS (arquivo: `render/captions.py`; ~70 min)**
`write_ass(cues, profile, style) -> str` com cabeçalho:
```
[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Outline, Shadow, Alignment, MarginV
Style: Default,Inter,42,&H00FFFFFF,&H00000000,&H80000000,1,3,0,2,48

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:02.10,Default,,0,0,0,,Olá, tudo bem com você?
```
Escape no texto: `\` → `\\`, `{`/`}` → `\{`/`\}`, quebra de linha → `\N`. Tamanho da fonte proporcional à altura (`height × 0,058`); cor e fonte do `brand_kit` quando houver (tokens, T20); `PlayRes` = resolução do perfil.
Teste golden de uma cue conhecida (`tests/golden/captions_basic.ass`).
**Verifique:** `uv run pytest tests/unit/render/test_captions.py -q` → verde.

**Passo 4 — Integrar no segmento (arquivos: `pipeline/timeline.py`, `render/ffmpeg/segment.py`; ~70 min)**
`timeline.build` preenche `captions` de cada cena a partir de `voiceovers.word_timings` (tempo **local**) + `chunk_cues`. O `segment_hash` já inclui as cues; o `render.segment` grava o `.ass` em arquivo temporário e passa ao `build_segment_command`. A fonte (`Inter`) precisa estar disponível ao `ass=`: passe `fontsdir=` (pasta de fontes do app, T20 empacota a Inter; OFL).
Teste real: segmento de 3 s com 1 cue → o quadro do meio, extraído, **difere** do mesmo segmento sem legenda (compare `sha256` dos pixels do frame).
**Verifique:** `uv run pytest tests/integration/render/test_burn_captions.py -q` → verde.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T18**` · commit: `feat(captions): legendas ASS por segmento a partir dos tempos por palavra`.

---

### F1-T19 · `render.assemble`: concat `-c copy` + mux do áudio mestre + checagem de duração
**Branch:** `feat/f1-t19-assemble` · **Tempo:** ~3 h (4 passos) · **Depende de:** F1-T17b, F1-T18
**Leia antes:** `docs/ARQUITETURA.md` §4.4 item 7.

**Passo 1 — Comando de montagem (arquivo: `render/assemble.py`; ~60 min)**
Arquivo de lista (`concat_list.txt`), uma linha por segmento **na ordem da timeline**: `file '/abs/path/seg.mp4'` (escape `'` como `'\''`; caminhos absolutos e `-safe 0`). Comando:
```
ffmpeg -y -f concat -safe 0 -i concat_list.txt -i audio_master.flac
  -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -b:a 192k -movflags +faststart out.mp4
```
Sem `-shortest`. Função pura `build_assemble_command` com teste golden.
**Verifique:** `uv run pytest tests/unit/render/test_assemble_command.py -q` → verde.

**Passo 2 — Checagem de duração (arquivo: `render/assemble.py`; ~40 min)**
Depois de montar, `ffprobe` das **streams** de vídeo e áudio: se `|dur_video − dur_audio| > 1/fps` → `PermanentError("render.av_drift")` e **apaga** a saída. Teste real com um áudio propositalmente 0,5 s maior → falha; com áudio exato → passa.
**Verifique:** `uv run pytest tests/integration/render/test_assemble.py -q` → verde.

**Passo 3 — Job `render.assemble` (arquivo: `pipeline/render_assemble.py`; ~60 min)**
`@job_handler("render.assemble")` (`ffmpeg`): confere que todos os `render_segments` do render estão `done`, monta, `ingest` (`kind="render"`, `retention="until_published"`), preenche `renders.output_asset_id`, `duration_s`, `render_seconds`, `backend="inline"`, marca `done` e aplica `render_ready` (→ `REVIEW`; enfileira SEO e thumbnails, T20/T21).
Teste ponta a ponta com Fakes e FFmpeg real curto (3 cenas de 1–2 s): produção termina em `REVIEW`, MP4 com duração = áudio mestre (±1 quadro).
**Verifique:** `uv run pytest tests/integration/pipeline/test_render_pipeline.py -q` → verde.

**Passo 4 — Fechamento (~15 min)**
Gate do backend · revisão do `media-pipeline-expert` · marcar `- [x] **F1-T19**` · commit: `feat(render): montagem com concat -c copy, mux do áudio mestre e checagem de duração`.

---

### F1-T20 · `brand_kits` + templates de thumbnail (Pillow) + 3 variantes
**Branch:** `feat/f1-t20-thumbnails` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T11
**Leia antes:** `docs/MODELO-DADOS.md` (`brand_kits`, `thumbnail_templates`, `thumbnails`), `docs/FRONTEND.md` §4 (cores).

**Passo 1 — Modelos e migração (arquivos: `db/models/brand_kit.py`, `thumbnail.py`; ~60 min)**
`brand_kits` (`project_id` único), `thumbnail_templates`, `thumbnails`. Migração via `/migration`. API `GET/PUT /projects/{project_id}/brand-kit` (cores `{"primary": "#6c9bcf", "text": "#ffffff", "background": "#181a1e"}`, `guidelines`, assets de logo).
**Verifique:** teste de API: `PUT` e `GET` simétricos; cor inválida (`"azul"`) → 422.

**Passo 2 — Fonte empacotada (arquivos: `render/fonts/`, `THIRD_PARTY_NOTICES.md`; ~30 min)**
Inclua a fonte **Inter** (SIL Open Font License) em `backend/src/autochannel/render/fonts/` com o texto da licença ao lado, e registre no `THIRD_PARTY_NOTICES.md`. **Pergunte ao usuário** se prefere outra fonte antes de commitar o binário.
**Verifique:** `ls backend/src/autochannel/render/fonts` mostra os `.ttf` e `OFL.txt`.

**Passo 3 — Texto que cabe na caixa (arquivo: `render/thumbnails/text.py`; ~70 min)**
`fit_text(draw, text, font_path, box_w, box_h, max_lines=3) -> (font, lines)`: **busca binária** do maior tamanho de fonte (de 20 a 220 px) tal que as linhas quebradas (por largura medida com `font.getbbox`) caibam na caixa; quebra só em espaços.
Testes: texto curto → fonte grande; "Como dormir melhor todos os dias sem remédio" em caixa 600×300 → `max_lines` respeitado e o `getbbox` total ≤ caixa.
**Verifique:** `uv run pytest tests/unit/render/test_thumb_text.py -q` → verde.

**Passo 4 — Renderizador com 3 layouts (arquivo: `render/thumbnails/render.py`; ~110 min)**
`render_thumbnail(layout, text, base_image, brand) -> bytes` (JPEG 1280×720). Layouts fixos (camadas em `thumbnail_templates.layers`): `text_left` (texto à esquerda sobre degradê escuro), `text_bottom` (faixa inferior), `big_number` (primeira palavra numérica gigante). Camadas: fundo (frame do vídeo, escurecido 35%), overlay, texto com contorno, logo no canto. **Qualidade:** JPEG `quality=88`, `optimize=True`; se passar de 2 MB (limite do YouTube), reduz a qualidade em passos de 4 até caber.
Testes: cada layout gera 1280×720; tamanho ≤ 2 MB; pixel do canto do logo diferente do fundo; saída **determinística** (mesma entrada → mesmo `sha256`).
**Verifique:** `uv run pytest tests/unit/render/test_thumb_render.py -q` → verde.

**Passo 5 — Job `thumbnail.generate` (arquivo: `pipeline/thumbnails.py`; ~80 min)**
`@job_handler("thumbnail.generate")`: (1) LLM com o template `thumbnail_text` → 3 textos de **até 4 palavras** (`ThumbnailTextOut`); (2) frame-base: extrai um quadro do render (ou de uma cena do `hook`); (3) renderiza as 3 variantes, `ingest` (`kind="thumbnail"`), grava `thumbnails` (`variant_index` 0..2). A variante 0 fica `is_selected`. API: `GET /productions/{id}/thumbnails`, `POST …/thumbnails/{id}/actions/select`.
Teste com `FakeLLMProvider`: 3 variantes, uma selecionada; escolher outra troca a seleção.
**Verifique:** `uv run pytest tests/integration/pipeline/test_thumbnails.py -q` → verde.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T20**` · commit: `feat(thumbnails): brand kit, templates em camadas e 3 variantes com Pillow`.
