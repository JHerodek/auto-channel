# F1, MVP YouTube (parte 2): voz, alinhamento, storage, perfil de render, stock e storyboard

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F1-T08 a F1-T14.
> FFmpeg e ffprobe: use sempre o binário do `ffmpeg.lock` (`tools/ffmpeg/`). O caminho vem de `render/ffmpeg/binaries.py` (criado no T12); antes dele, os testes de voz usam só o `Fake`.

---

### F1-T08 · Porta `TTSProvider` + Edge-TTS + Piper (áudio por cena)
**Branch:** `feat/f1-t08-tts` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T06
**Leia antes:** `docs/ARQUITETURA.md` §5.2 (TTS), ADR-016. Context7: biblioteca `edge-tts` (eventos `WordBoundary`), `piper-tts`.
**Resultado observável:** `synthesize("Olá, mundo")` devolve áudio, duração e (no Edge) tempos por palavra; o Fake gera áudio sem rede.

**Passo 1 — Porta e tipos (arquivo: `providers/tts/port.py`; ~35 min)**
```python
@dataclass(frozen=True)
class WordTiming:
    word: str
    start_s: float
    end_s: float

@dataclass(frozen=True)
class TTSResult:
    audio_path: Path          # arquivo temporário; quem chama move para o storage
    mime: str
    duration_s: float
    word_timings: list[WordTiming] | None   # None = o provedor não fornece (Piper)
    characters: int

class TTSProvider(Protocol):
    name: str
    supports_word_timings: bool
    async def synthesize(self, text: str, *, voice_id: str, rate: float = 1.0,
                         pitch: float = 0.0, out_dir: Path) -> TTSResult: ...
```
Erros: `VoiceNotInstalled`, reaproveite `ProviderUnavailable`/`RateLimited` do T01.
**Verifique:** `uv run mypy` → sem erros.

**Passo 2 — `FakeTTSProvider` (arquivo: `providers/tts/fake.py`; ~40 min)**
Gera um WAV de silêncio com `wave` (stdlib): duração = `max(0.5, len(text) / 15)` s (≈15 caracteres/s), 24 kHz mono 16-bit; `word_timings` distribui as palavras de forma uniforme na duração (o Fake **tem** timings, para testar o caminho nativo) — um parâmetro `with_timings=False` simula o Piper.
Teste: `"Olá mundo"` (9 caracteres) → duração 0,6 s; 2 palavras; `word_timings[0].start_s == 0`; último `end_s ≈ duração`.
**Verifique:** `uv run pytest tests/unit/providers/tts -q` → verde.

**Passo 3 — Edge-TTS (arquivo: `providers/tts/edge.py`; ~110 min)**
```bash
cd backend && uv add edge-tts
```
Use `edge_tts.Communicate(text, voice, rate="+10%", pitch="+0Hz", boundary="WordBoundary")` e `stream()`: chunks `type == "audio"` vão para o arquivo MP3; chunks `type == "WordBoundary"` trazem `offset` e `duration` em **unidades de 100 ns** (`start_s = offset / 10_000_000`). Converta `rate` 1.0 → `"+0%"`, 1.1 → `"+10%"`. A duração real vem do `ffprobe` (T12 fornece o helper; até lá, some `offset+duration` do último boundary e **marque `# TODO(F1-T12)` para trocar pelo ffprobe**). O serviço é não oficial (risco registrado no plano): qualquer exceção de rede vira `ProviderUnavailable`.
Teste **sem rede**: injete um `communicate_factory` falso que emite chunks de áudio e 3 `WordBoundary` (`offset=0, duration=3_000_000`, …) e confira os `WordTiming` (`end_s == 0.3`). Nunca chame o serviço real em teste.
**Verifique:** `uv run pytest tests/unit/providers/tts/test_edge.py -q` → verde.

**Passo 4 — Piper (arquivo: `providers/tts/piper.py`; ~90 min)**
`PiperProvider(models_dir: Path, piper_bin: str)` executa o Piper em **subprocess** (`asyncio.create_subprocess_exec`, nunca `shell=True`), texto via stdin, saída WAV. `voice_id` = nome do modelo (`pt_BR-faber-medium`); se `models_dir/<voice_id>.onnx` não existe → `VoiceNotInstalled` (o download com licença exibida é a F2-T15). `supports_word_timings = False`, `word_timings=None`.
Teste: injete um executável falso (`python -c` que escreve um WAV) via parâmetro `piper_bin`; voz ausente → `VoiceNotInstalled`.
**Verifique:** testes passam.

**Passo 5 — Registro e fechamento (arquivo: `providers/registry.py`; ~40 min)**
`ProviderRegistry.tts(project_id)` resolve `voice.provider` (`edge|piper|fake`) por mapa de fábricas. Gate do backend · marcar `- [x] **F1-T08**` · commit: `feat(tts): porta TTSProvider com Edge-TTS, Piper e fake`.

---

### F1-T09 · Porta `AlignmentProvider` + faster-whisper
**Branch:** `feat/f1-t09-alignment` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T08
**Leia antes:** ADR-016 (`docs/ARQUITETURA.md` §9), §5.2 (Alinhamento). Context7: `faster-whisper` (`WhisperModel`, `word_timestamps=True`).

**Passo 1 — Porta e normalização (arquivos: `providers/align/port.py`, `providers/align/text.py`; ~50 min)**
```python
class AlignmentProvider(Protocol):
    name: str
    async def align(self, audio_path: Path, text: str, *, language: str) -> list[WordTiming]: ...
```
`normalize_token(w)`: minúsculas, sem acentos (`unicodedata.NFKD`), sem pontuação. `tokenize(text) -> list[str]` por espaço, preservando a palavra original para a legenda.
Teste: `normalize_token("Atenção,") == "atencao"`.
**Verifique:** testes passam.

**Passo 2 — Casamento texto × transcrição, função pura (arquivo: `providers/align/matching.py`; ~100 min)**
```python
def match_words(script_words: list[str], heard: list[WordTiming]) -> list[WordTiming]:
    """Cada palavra do ROTEIRO recebe o tempo da palavra OUVIDA correspondente."""
```
Algoritmo: normalize ambos; `difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()`; em `equal` e em `replace` de mesmo tamanho copie os tempos 1:1; para palavras do roteiro **sem par** (`delete` ou `replace` desigual), interpole linearmente entre o fim da palavra anterior e o início da próxima; palavras ouvidas sem par (`insert`) são ignoradas. O resultado tem **exatamente** `len(script_words)` itens, monotônico (`start` nunca decresce).
Exemplo concreto:
- roteiro: `["Olá", "tudo", "bem", "com", "você"]`
- ouvido: `Olá 0.0–0.4`, `tudo 0.4–0.7`, `bem 0.7–1.0`, `você 1.2–1.6` (faltou "com")
- saída: "com" interpolada entre 1.0 e 1.2 (ex.: `1.0–1.2`); "você" `1.2–1.6`.
Testes: o exemplo acima; transcrição idêntica; transcrição vazia (todas interpoladas na duração total, distribuição uniforme); palavra trocada ("bem"→"ben") ainda casa por `replace`.
**Verifique:** `uv run pytest tests/unit/providers/align -q` → verde, com monotonicidade conferida em todos os casos.

**Passo 3 — Adaptador faster-whisper (arquivo: `providers/align/whisper.py`; ~90 min)**
```bash
uv add faster-whisper
```
`WhisperAligner(model_size="small", compute_type="int8", model_dir: Path, model_factory=None)`. Carregamento **sob demanda** (a primeira chamada baixa o modelo para `model_dir`; é a única rede permitida, e só fora dos testes). Roda em `asyncio.to_thread` (CPU). `transcribe(audio, language=..., word_timestamps=True, vad_filter=False)` → `heard`; chama `match_words`.
Teste com `model_factory` falso que devolve segmentos prontos (sem baixar modelo): confere que o resultado tem o tamanho do roteiro.
**Verifique:** testes passam; `grep -rn "download" tests/unit/providers/align` → nada que baixe modelo.

**Passo 4 — `FakeAlignmentProvider` e registro (arquivos: `providers/align/fake.py`, `providers/registry.py`; ~30 min)**
Distribui as palavras uniformemente na duração do áudio (lida do WAV). `ProviderRegistry.aligner()` escolhe por `voice.aligner` (`whisper|fake`, padrão `whisper`).
**Verifique:** teste do registro.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · registrar em `THIRD_PARTY_NOTICES.md` o faster-whisper (MIT) e o modelo (verifique a licença do modelo escolhido) · marcar `- [x] **F1-T09**` · commit: `feat(align): alinhamento com faster-whisper e casamento com o roteiro`.

---

### F1-T10 · `voice_profiles` + jobs `voice.synthesize` e `voice.align` + `voiceovers`
**Branch:** `feat/f1-t10-voice-jobs` · **Tempo:** ~7 h (5 passos) · **Depende de:** F1-T08, F1-T09, F1-T11
> Esta ficha usa o `StorageBackend` do T11. **Execute o T11 antes** (a dependência foi acrescentada à tarefa no plano).
**Leia antes:** `docs/MODELO-DADOS.md` (`voice_profiles`, `voiceovers`).

**Passo 1 — Modelos e migração (arquivos: `db/models/voice_profile.py`, `voiceover.py`; ~60 min)**
`voice_profiles` e `voiceovers` conforme o modelo de dados. Em `voiceovers`, acrescente `scene_audio` (`JSON`: `[{"scene_id", "asset_id", "duration_s"}]`) e deixe `audio_asset_id` **nulo** (a concatenação é feita no `audio.master`, T16); documente em `MODELO-DADOS.md`. Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Perfil de voz (arquivo: `api/voice_profiles/router.py`; ~40 min)**
CRUD aninhado em `/projects/{project_id}/voice-profiles`; só um `is_default` por projeto (ao marcar outro, o anterior desmarca na mesma transação). Sem perfil padrão, `voice.synthesize` falha com `PermanentError("voice.no_profile")`.
**Verifique:** teste: marcar o 2º como padrão desmarca o 1º.

**Passo 3 — `voice.synthesize` (arquivo: `pipeline/voice.py`; ~120 min)**
Payload `{"production_id"}`. Para cada cena do script atual: chave de cache `sha256(narration_text + provider + voice_id + rate + pitch)`; se já há asset com essa origem, **reaproveita**; senão `tts.synthesize` → move para o storage (T11, `kind="audio"`, `retention="until_published"`) → registra. Ao fim grava/atualiza o `voiceovers` com `scene_audio` e `characters`, registra uso (`tts_chars`) e enfileira `voice.align`. Progresso por cena (`ctx.progress(i/n)`).
Teste com `FakeTTSProvider`: 3 cenas → 3 assets; **rodar de novo não chama o TTS** (cache; confira `fake.calls`); alterar o texto de 1 cena → só 1 nova chamada.
**Verifique:** `uv run pytest tests/integration/pipeline/test_voice.py -q` → verde.

**Passo 4 — `voice.align` (arquivo: `pipeline/voice.py`; ~80 min)**
Para cada cena: se `supports_word_timings` e o `TTSResult` trouxe timings (guardados no `source` do asset), use-os; senão `aligner.align(audio, narration_text)`. Monte `word_timings` do `voiceovers` como `[{"w", "start", "end", "scene"}]` com tempo **local à cena** (o tempo absoluto vem do `audio.master`, T16). Valide: nº de palavras por cena == nº de palavras do `narration_text`.
Teste: voz com timings nativos **não** chama o aligner; Piper-like (sem timings) chama; contagem de palavras confere.
**Verifique:** testes passam.

**Passo 5 — Fechamento (~20 min)**
Gate do backend · marcar `- [x] **F1-T10**` · commit: `feat(voice): perfis de voz, síntese por cena com cache e alinhamento`.

---

### F1-T11 · Porta `StorageBackend` (local) + `assets` com dedupe por SHA-256
**Branch:** `feat/f1-t11-storage-assets` · **Tempo:** ~5 h (5 passos) · **Depende de:** F0-T07
**Leia antes:** `docs/ARQUITETURA.md` §4.7, `docs/MODELO-DADOS.md` (`assets`).

**Passo 1 — Modelo `Asset` e migração (arquivo: `db/models/asset.py`; ~50 min)**
Campos do modelo de dados; `UNIQUE(project_id, sha256)`. Agora crie a FK pendente de `scenes.resolved_asset_id` (T06) → `assets` (migração separada, em modo batch). Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — Porta e `LocalStorage` (arquivos: `storage/port.py`, `storage/local.py`; ~90 min)**
```python
class StorageBackend(Protocol):
    async def put_file(self, src: Path, key: str) -> None: ...     # copia/move de forma atômica
    def local_path(self, key: str) -> Path: ...                    # só LocalStorage; S3 baixa (F6)
    async def delete(self, key: str) -> None: ...
    async def exists(self, key: str) -> bool: ...
```
Chave: `projects/<project_id>/<kind>/<sha[:2]>/<sha><ext>`. **Segurança de caminho:** `_resolve(key)` rejeita chave absoluta ou com `..` e confere que o caminho resolvido está dentro da raiz (`DomainError("storage.invalid_key")`). Escrita atômica: grava em `<destino>.tmp` e `os.replace`. Raiz: `data/storage` (config `STORAGE_ROOT`).
Testes: `put_file` cria o arquivo; chave `../x` → erro; falha no meio da cópia não deixa o destino final.
**Verifique:** `uv run pytest tests/unit/storage -q` → verde.

**Passo 3 — Ingestão com dedupe (arquivo: `storage/assets.py`; ~80 min)**
`ingest(session, storage, project_id, src: Path, kind, *, source: dict, retention, metadata)`: calcula SHA-256 em blocos de 1 MiB; se já existe `(project_id, sha256)` → devolve o asset existente (e **apaga** o `src` se for temporário); senão `put_file` + linha em `assets` (`size_bytes`, `mime` por `mimetypes`, `duration_s/width/height` quando o chamador passar). Depois que o T12 existir, preencher metadados com ffprobe (`# TODO(F1-T12)`).
Teste: ingerir o mesmo arquivo duas vezes → 1 linha e 1 arquivo; arquivos diferentes com o mesmo nome → 2 assets.
**Verifique:** `uv run pytest tests/integration/storage -q` → verde.

**Passo 4 — Servir asset por HTTP (arquivo: `api/assets/router.py`; ~50 min)**
`GET /api/v1/projects/{project_id}/assets/{asset_id}/content` com `FileResponse` (o Starlette atende `Range`, necessário para `<audio>` e `<video>`); confira que o asset pertence ao projeto (isolamento) → senão 404. Cabeçalho `Content-Type` do `mime`; `X-Content-Type-Options` já vem da T09.
Teste: `Range: bytes=0-99` → 206 com 100 bytes; asset de outro projeto → 404.
**Verifique:** teste de API passa.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · marcar `- [x] **F1-T11**` · commit: `feat(storage): StorageBackend local e assets com dedupe por SHA-256`.

---

### F1-T12 · Perfil de render + helpers de FFmpeg
**Branch:** `feat/f1-t12-render-profile` · **Tempo:** ~4 h (5 passos) · **Depende de:** F0-T02
**Leia antes:** `docs/ARQUITETURA.md` §4.4 (itens 2 e 3), ADR-004, ADR-015, `.claude/agents/media-pipeline-expert.md`.

**Passo 1 — Localizar o FFmpeg (arquivo: `render/ffmpeg/binaries.py`; ~40 min)**
`ffmpeg_path()` / `ffprobe_path()`: variável `FFMPEG_PATH`/`FFPROBE_PATH` → senão `tools/ffmpeg/bin/…` (raiz do repo) → senão `DomainError("render.ffmpeg_missing", …)` com a dica `python scripts/fetch-ffmpeg`. `ffmpeg_version()` lê `ffmpeg.lock` (campo `version`, usada no `segment_hash`).
**Verifique:** teste: `FFMPEG_PATH` apontando para arquivo inexistente → erro claro.

**Passo 2 — Execução segura (arquivo: `render/ffmpeg/run.py`; ~60 min)**
`async def run(args: list[str], *, timeout_s: float) -> Completed` com `asyncio.create_subprocess_exec` (lista de argumentos; **nunca** `shell=True`), captura `stderr` (últimas 4 KB no erro), mata o processo no `timeout` e levanta `RenderError` (retryável) com o comando redigido (sem caminhos de usuário além do necessário). `ffprobe_json(path)` devolve o JSON de `-show_streams -show_format -of json`.
Teste real e curto: gerar 1 s de áudio com `-f lavfi -i sine=frequency=440:duration=1` e conferir `duration` ≈ 1,0 via `ffprobe_json`.
**Verifique:** `uv run pytest tests/integration/render/test_run.py -q` → verde (usa o FFmpeg do lock; falha com mensagem clara se ausente).

**Passo 3 — `RenderProfile` (arquivo: `render/profile.py`; ~70 min)**
```python
@dataclass(frozen=True)
class RenderProfile:
    width: int = 1280
    height: int = 720
    fps: int = 30
    encoder: str = "libx264"
    preset: str = "veryfast"
    crf: int = 23
    gop: int = 60            # 2 s em 30 fps; keyframe no 1º quadro
    pix_fmt: str = "yuv420p"
    h264_profile: str = "high"
    h264_level: str = "4.1"
    timescale: int = 90000

    def normalization_args(self) -> list[str]: ...
    def hash(self) -> str: ...        # sha256 do JSON canônico + ffmpeg_version()
```
`normalization_args()` para `libx264`:
```
-c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p -profile:v high -level 4.1
-r 30 -fps_mode cfr -video_track_timescale 90000
-x264-params keyint=60:min-keyint=60:scenecut=0:open-gop=0 -an
```
Encoder de hardware (`h264_nvenc`, `h264_qsv`, `h264_amf`): só se `render.encoder` pedir **e** aparecer em `ffmpeg -encoders`; senão **cai para `libx264`** (registrar aviso). Os parâmetros ficam em um dicionário por encoder; o hash inclui o encoder.
Testes: `hash()` estável entre execuções; mudar `fps` muda o hash; encoder desconhecido → `libx264`.
**Verifique:** `uv run pytest tests/unit/render/test_profile.py -q` → verde.

**Passo 4 — Perfil a partir das configurações (arquivo: `render/profile.py`; ~40 min)**
`profile_from_settings(render_settings, video_settings)`: o namespace `render` (global) traz `preset`, `slots`, `encoder`; `video` traz `resolution` (`720p` → 1280×720, `1080p` → 1920×1080) e `fps`. Acrescente `encoder: str = "libx264"` e `crf: int = 23` ao `RenderSettings`.
**Verifique:** teste: `video.resolution="1080p"` → 1920×1080.

**Passo 5 — Fechamento (~15 min)**
Gate do backend · trocar os `# TODO(F1-T12)` de T08/T11 por chamadas ao `ffprobe_json` (cada um com seu teste ajustado) · marcar `- [x] **F1-T12**` · commit: `feat(render): perfil de render com normalização rígida e helpers do FFmpeg fixado`. Peça revisão ao agente `media-pipeline-expert`.

---

### F1-T13 · Porta `StockMediaProvider` + Pexels + job `assets.resolve`
**Branch:** `feat/f1-t13-stock-pexels` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T06, F1-T11, F1-T12
**Leia antes:** `docs/ARQUITETURA.md` §4.7 (original de stock), `docs/ARQUITETURA.md` §5.2. Context7/documentação oficial da API do Pexels (confirme campos atuais).

**Passo 1 — Porta (arquivo: `providers/stock/port.py`; ~30 min)**
```python
@dataclass(frozen=True)
class StockCandidate:
    external_id: str
    preview_url: str
    download_url: str
    width: int
    height: int
    duration_s: float
    author: str
    page_url: str
    license: str                 # texto curto, ex.: "Pexels License"
    attribution_required: bool

class StockMediaProvider(Protocol):
    name: str
    async def search(self, query: str, *, min_width: int, orientation: str,
                     per_page: int = 10) -> list[StockCandidate]: ...
    async def download(self, candidate: StockCandidate, dest: Path) -> Path: ...
```
**Verifique:** `uv run mypy` → sem erros.

**Passo 2 — Adaptador Pexels (arquivo: `providers/stock/pexels.py`; ~90 min)**
`GET https://api.pexels.com/videos/search?query=<q>&orientation=landscape&per_page=10` com o cabeçalho `Authorization: <chave>` (sem `Bearer`). Cada vídeo tem `video_files[]` com `width`, `height`, `link`, `file_type`. **Escolha a variante:** a de menor `width` que seja `>= profile.width`; se nenhuma, a maior disponível. Nunca o 4K quando o perfil é 720p. Mapeie 429 → `RateLimited`, 401/403 → `ProviderAuthError`. `httpx.AsyncClient` injetável.
Teste com `httpx.MockTransport` e JSON fixo: 3 variantes (640, 1280, 3840 de largura) com perfil 720p → escolhe a de 1280; 429 → `RateLimited`.
**Verifique:** `uv run pytest tests/unit/providers/stock -q` → verde.

**Passo 3 — `FakeStockProvider` (arquivo: `providers/stock/fake.py`; ~45 min)**
`search` devolve 3 candidatos sintéticos; `download` **gera** um clipe de teste com o FFmpeg (`-f lavfi -i testsrc2=size=1280x720:rate=30:duration=4 -pix_fmt yuv420p`). Serve ao E2E (T29) sem rede.
**Verifique:** teste: o arquivo baixado tem 4 s e 1280×720 (via `ffprobe_json`).

**Passo 4 — *Mezzanine* (arquivo: `render/ffmpeg/mezzanine.py`; ~70 min)**
Recorta só o trecho necessário (`duração da cena + 1 s` de margem) e reescala para o perfil, **re-codificando** de forma leve (`-an -c:v libx264 -crf 18 -preset veryfast -vf scale=W:H:force_original_aspect_ratio=increase,crop=W:H`), porque `-c copy` não corta com precisão fora de keyframes. O original baixado é apagado em seguida.
Teste real: clipe de 4 s → mezzanine de 2 s com largura 1280.
**Verifique:** teste passa.

**Passo 5 — Job `assets.resolve` (arquivo: `pipeline/assets.py`; ~110 min)**
Payload `{"production_id", "scene_ids": null}` (nulo = todas). Para cada cena sem `resolved_asset_id` e sem `asset_override_id`: busca por `visual_query_en`; filtra candidatos já usados **na mesma produção** (não repetir clipe); exige `duration_s >= target_duration_s` (senão aceita o mais longo e marca `loop=true` no `source`); baixa, faz *mezzanine*, `ingest` (`kind="video"`, `source` com `provider`, `external_id`, `author`, `page_url`, `license`, `attribution_required`), grava `resolved_asset_id`. `rate_key = "pexels:<credential_id>"` (limite padrão `rpm=200`). Sem resultado → tenta a consulta simplificada (2 primeiras palavras); se ainda nada → falha **a cena** (marca em `progress_message`) sem derrubar as outras, e o job termina `PermanentError` listando as cenas sem mídia. Ao concluir e com a voz pronta, aplica `storyboard_ready` (ver T14).
Teste com `FakeStockProvider`: 3 cenas → 3 `resolved_asset_id` distintos; **rodar de novo** não baixa nada; uma consulta sem resultado → erro listando só essa cena.
**Verifique:** `uv run pytest tests/integration/pipeline/test_assets_resolve.py -q` → verde.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · registrar atribuições no `docs/conformidade/politicas-plataformas.md` (Pexels: atribuição recomendada) · marcar `- [x] **F1-T13**` · commit: `feat(stock): porta StockMediaProvider, Pexels, fake e job assets.resolve`.

---

### F1-T14 · Storyboard (pôster por cena + legenda + narração sincronizada)
**Branch:** `feat/f1-t14-storyboard` · **Tempo:** ~7 h (5 passos) · **Depende de:** F1-T10, F1-T13, F0-T17a
**Leia antes:** `docs/ARQUITETURA.md` §5.2 (Storyboard), `docs/UI-UX.md` (aba Storyboard).

**Passo 1 — Pôsteres (arquivo: `pipeline/storyboard.py`; ~60 min)**
Após `assets.resolve` e `voice.align` concluídos para a produção (o último a terminar dispara), gere o **pôster** de cada cena: um frame JPEG do meio do clipe (`ffmpeg -ss <meio> -i clip -frames:v 1 -vf scale=640:-2 -q:v 4`), `ingest` como `kind="image"`, `retention="ephemeral"`. Quando todos existem, aplique `storyboard_ready`. Idempotente (`idempotency_key` por produção + hashes das cenas).
Teste: com Fakes, após os dois jobs a produção fica em `STORYBOARD_REVIEW` (com portão) ou já com `audio.master` na fila (sem portão).
**Verifique:** `uv run pytest tests/integration/pipeline/test_storyboard.py -q` → verde.

**Passo 2 — API do storyboard (arquivo: `api/productions/storyboard.py`; ~50 min)**
`GET /productions/{id}/storyboard` → `[{"scene_id", "position", "section", "caption_text", "poster_url", "audio_url", "audio_duration_s", "clip_url", "attribution": {...}}]`. URLs apontam para o endpoint de assets (T11). **Trocar clipe:** `POST /scenes/{id}/actions/search` (`{"query": "calm sea"}`) → 202 `{"job_id"}` (chama o provedor **dentro de um job**: `assets.resolve` com `mode="search"`; resultado em `candidates` no resultado do job); `POST /scenes/{id}/actions/pick` (`{"external_id"}`) → job que baixa só esse clipe. Acrescente `"search"` à lista `ACTIONS` do `scripts/check_docs.py` se citar `assets.search`.
**Verifique:** teste de API: busca → candidatos no resultado do job; escolher → `resolved_asset_id` muda e o `content_hash` da cena também.

**Passo 3 — Player sincronizado (arquivos: `frontend/src/features/production/storyboard/*`; ~150 min)**
Grade de cartões (pôster, seção, legenda). Reprodução: um `<audio>` toca as narrações **em sequência**: ao `ended` de uma cena, troca o `src` para a próxima e destaca o cartão; clicar em um cartão toca a partir dele; a legenda da cena atual aparece sobre o pôster. Controles por teclado (espaço = play/pause, setas = cena anterior/próxima), `aria-live` para a cena atual.
**Verifique:** teste de componente com `HTMLMediaElement` simulado (`vi.spyOn(HTMLMediaElement.prototype, 'play')`): `ended` avança o destaque para a cena 2.

**Passo 4 — Trocar clipe e aprovar (arquivos: `frontend/.../storyboard/SwapClip.tsx`; ~80 min)**
Botão **Trocar clipe** → campo de busca → `…/actions/search` → mostra os candidatos (preview) via SSE → **Usar este** (`…/actions/pick`). Botão **Aprovar storyboard** (só quando o projeto exige o portão, `automation` do projeto) → `POST …/actions/approve-storyboard`.
**Verifique:** testes de componente (busca, escolha, aprovar).

**Passo 5 — Fechamento (~20 min)**
Gates do backend e do frontend · `# TODO(F1-T31)` manual (Produção › Storyboard) · marcar `- [x] **F1-T14**` · commit: `feat(storyboard): prévia estática com narração sincronizada e troca de clipe`. Peça revisão ao agente `ui-reviewer`.
