# F3, Produção avançada (parte 3): vídeo por IA (opcional, desligado por padrão) e manual

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F3-T22 a F3-T28.
> **Regras desta parte (críticas):**
> - Vídeo por IA vem **desligado** (`video_gen.enabled=False`). **Veo é pago** (exceção explícita ao orçamento zero): **nunca** gerar de verdade em teste, nunca sem confirmação do usuário na UI, sempre com custo estimado visível e **teto mensal** (F0-T20).
> - ComfyUI é local e gratuito; **não** instalar o ComfyUI nem baixar modelos (fora do escopo).
> - Testes usam **só fakes** (`FakeVideoGenProvider`, servidor HTTP simulado com `httpx.MockTransport`/`respx`). Marque qualquer teste real com `@pytest.mark.live` (fora da suíte padrão) e **não rode sem o usuário pedir**.
> - **APIs mudam:** modelos, parâmetros e preços do Veo, e os nós/workflows do ComfyUI, **precisam ser conferidos no Context7 e na página oficial** (registre a data de verificação). Preço e modelo ficam **editáveis** nas configurações.
> - Todo vídeo gerado por IA conta como **conteúdo sintético** (F1-T22: `synthetic_content`).
> Revisões: `platform-compliance` (T25), `ui-reviewer` (T25, T26), `security-auditor` (T23, T24: chave, URL e download de arquivos).

---

### F3-T22 · Porta `VideoGenProvider` + fake + job `assets.generate_video`
**Branch:** `feat/f3-t22-videogen-port` · **Tempo:** ~6 h (5 passos) · **Depende de:** F1-T13, F0-T20
**Leia antes:** `docs/ARQUITETURA.md` §5.2 (Vídeo por IA), `docs/MODELO-DADOS.md` (`scenes`: `visual_source`, `video_prompt`, `video_gen_provider`), `docs/plano/F1-2-voz-e-midia.md` (F1-T13: `assets.resolve`, mezzanine).
**Resultado observável:** com `FakeVideoGenProvider`, uma cena `ai_video` gera um clipe, que cai no mesmo caminho de um clipe de stock.

**Passo 1 — Porta (arquivo: `providers/video/port.py`; ~50 min)**
Geração de vídeo é **operação longa**: submete e consulta, não bloqueia.
```python
@dataclass(frozen=True)
class VideoGenRequest:
    prompt: str
    duration_s: float          # alvo; o provedor pode arredondar
    width: int
    height: int
    seed: int | None = None

@dataclass(frozen=True)
class VideoGenHandle:
    provider: str
    operation_id: str          # id opaco do provedor (persistido no job para retomar)

@dataclass(frozen=True)
class VideoGenStatus:
    state: Literal["pending", "running", "succeeded", "failed", "cancelled"]
    progress: float | None = None
    error: str | None = None

class VideoGenProvider(Protocol):
    name: str
    def estimate_cost_usd(self, req: VideoGenRequest) -> float: ...
    async def submit(self, req: VideoGenRequest) -> VideoGenHandle: ...
    async def poll(self, handle: VideoGenHandle) -> VideoGenStatus: ...
    async def download(self, handle: VideoGenHandle, dest: Path) -> Path: ...
    async def cancel(self, handle: VideoGenHandle) -> None: ...
```
Erros: reaproveite `RateLimited`, `ProviderUnavailable`, `ProviderAuthError` (F1-T01) e acrescente `ContentBlocked` (filtro de segurança do provedor; **permanente**).
**Verifique:** `uv run mypy` → sem erros.

**Passo 2 — `FakeVideoGenProvider` (arquivo: `providers/video/fake.py`; ~60 min)**
`submit` devolve um handle; `poll` retorna `pending` → `running` → `succeeded` em chamadas sucessivas (configurável: `steps=3`, ou `fail_at`, `block=True` para `ContentBlocked`); `download` gera, com o FFmpeg do lock, um clipe `testsrc2` da duração pedida (`-f lavfi`). `estimate_cost_usd = duration_s × price_per_second` (parâmetro, padrão 0,05). Registra `calls`.
Teste: 3 `poll` até `succeeded`; o arquivo baixado tem a duração pedida (`ffprobe_json`).
**Verifique:** `uv run pytest tests/unit/providers/video -q` → verde.

**Passo 3 — Registro e escolha por cena (arquivo: `providers/registry.py`; ~50 min)**
`ProviderRegistry.video_gen(project_id, name: str | None)`: `name` vem de `scenes.video_gen_provider` (cena) → senão o primeiro disponível de `video_gen.preferred` (projeto) → senão `None` (sem provedor: cai para stock/imagem). Mapa de fábricas `{"veo": …, "comfyui": …, "fake": …}`; `"fake"` só em `dev`/teste. Teste: cena com `video_gen_provider="comfyui"` ignora o preferido do projeto; sem nada configurado → `None`.
**Verifique:** teste passa.

**Passo 4 — Job `assets.generate_video` (arquivo: `pipeline/video_gen.py`; ~130 min)**
Payload `{"scene_id"}` (um job por cena; `required_capability="gpu"` para ComfyUI, `"io"` para Veo). Fluxo **retomável**:
1. calcula `cache_key = sha256(prompt + duration + width + height + provider + modelo/workflow)`; se já existe asset com esse `source.cache_key` → reutiliza (custo zero);
2. `estimate_cost_usd` → `ctx.require_budget(provider, custo)` (F0-T20) → `PermanentError("budget.exceeded")` se bloquear;
3. `submit` e **grava `operation_id` no `result` parcial do job** antes de aguardar (se o app reiniciar, o retry **retoma** o `poll` em vez de pagar de novo);
4. laço de `poll` com intervalo crescente (5 → 15 → 30 s), respeitando timeout (`video_gen.timeout_min`, padrão 15) e **cancelamento** (job cancelado → `cancel`);
5. `download` → mezzanine (F1-T13, reescala/corta para a duração da cena) → `ingest` (`kind="video"`, `source` com `provider`, `model`, `prompt`, `cache_key`, `synthetic: true`, `cost_usd`);
6. `record_usage` (provedor `veo`, métrica `api_calls`/`quota_units` e `cost_usd` real) e grava `resolved_asset_id` da cena.
`ContentBlocked` → `PermanentError("video_gen.blocked")` e a cena fica com a mensagem para a UI sugerir "usar stock".
Testes com `FakeVideoGenProvider`: sucesso; **repetir não gera** (cache); orçamento estourado não chama `submit`; reinício no meio (job reexecutado com `operation_id` já gravado) → **0 novas chamadas** a `submit`; `block=True` → cena marcada.
**Verifique:** `uv run pytest tests/integration/pipeline/test_video_gen.py -q` → verde.

**Passo 5 — Fechamento (~20 min)**
Gate do backend · `grep -rn "generate_videos\|googleapis\|8188" tests | grep -v "Mock\|fake"` → nada · marcar `- [x] **F3-T22**` · commit: `feat(videogen): porta VideoGenProvider, fake e job assets.generate_video retomável`.

---

### F3-T23 · Adaptador Veo (namespace `video_gen`, custo estimado, `usage_records`)
**Branch:** `feat/f3-t23-veo` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T22
**Leia antes:** `docs/MODELO-DADOS.md` (`settings`: exemplo do namespace `video_gen`), `docs/ARQUITETURA.md` §5.2 (Vídeo por IA). **Context7 / documentação oficial do Gemini API para Veo (confirme modelo, parâmetros, limites de duração/resolução, retenção do arquivo gerado e preço atuais; anote a data).** O SDK `google-genai` expõe a geração de vídeo como operação longa (`client.models.generate_videos(...)` → operação → consultar até concluir → baixar o arquivo); confirme os nomes exatos na versão instalada.

**Passo 1 — Esquema do namespace `video_gen` (arquivo: `settings/schemas.py`; ~60 min)**
Escopos **só global e projeto** (F0-T12). Campos (todos com padrão seguro):
```json
{"enabled": false, "preferred": ["comfyui", "veo"], "auto_scenes": ["hook"], "timeout_min": 15,
 "comfyui": {"url": "http://127.0.0.1:8188", "workflow": "wan22_5b_t2v@v1", "resolution": "720p"},
 "veo": {"model": "", "resolution": "720p", "aspect": "16:9", "clip_seconds": 5, "audio": false,
         "price_per_second_usd": 0.05, "max_seconds_per_production": 10, "monthly_cap_usd": 5}}
```
`veo.model` **vazio por padrão** (o usuário informa o nome oficial atual; validação: obrigatório se `enabled` e `veo` estiver em `preferred`). `price_per_second_usd` e `monthly_cap_usd` ≥ 0; `max_seconds_per_production` ≥ `clip_seconds`. Teste: `enabled=true` com Veo preferido e modelo vazio → 422 `setting.invalid`.
**Verifique:** `uv run pytest tests/unit/settings/test_video_gen_schema.py -q` → verde.

**Passo 2 — Espelhar o teto em `budgets` (arquivo: `settings/service.py`; ~50 min)**
Ao salvar `video_gen` com `monthly_cap_usd`, grava/atualiza a linha de `budgets` com `provider="veo"` (mensal, `on_exceed="block_paid"`, `alert_pct=80`) para o projeto (ou todos, no global) — **única fonte do gasto = `usage_records`** (MODELO-DADOS). Teste: mudar o teto no setting atualiza o `budgets`.
**Verifique:** `uv run pytest tests/integration/settings/test_veo_budget_mirror.py -q` → verde.

**Passo 3 — Custo estimado e limites, função pura (arquivo: `providers/video/veo.py`; ~60 min)**
`estimate_cost(req, cfg) = clip_seconds_efetivos × price_per_second_usd`; `clip_seconds_efetivos = min(req.duration_s, cfg.clip_seconds)` (o clipe do Veo é curto; a cena **repete/estica** o resto via `-stream_loop`, F1-T17a). `max_seconds_per_production`: soma dos segundos já gerados na produção + o novo ≤ limite, senão `PermanentError("video_gen.production_limit")`.
Exemplo: `clip_seconds=5`, `price=0.05`, cena de 8 s → custo `0,25`; terceira cena (já 10 s gerados, limite 10) → bloqueada.
**Verifique:** `uv run pytest tests/unit/providers/video/test_veo_cost.py -q` → verde.

**Passo 4 — Adaptador (arquivo: `providers/video/veo.py`; ~140 min)**
`VeoProvider(api_key, cfg, client_factory=None)` (cliente injetável; **nenhum teste toca a rede**). `submit` → `generate_videos(model=cfg.model, prompt=…, config={aspect_ratio, resolution, duration_seconds, generate_audio…})` (**nomes e opções conforme o SDK atual**); guarda o nome da operação como `operation_id`; `poll` → `operations.get`; `download` → baixa o arquivo gerado para `dest` (o arquivo no servidor do Google **expira** em poucas horas/dias: baixe logo). Mapeie: 429 → `RateLimited`, filtro de segurança → `ContentBlocked`, 401/403 → `ProviderAuthError`, 5xx → `ProviderUnavailable`. Chave da credencial `gemini` (a mesma do LLM, ou `veo` própria se existir). `rate_key = f"veo:<credential_id>"` com `rpm`/`concurrency=1` padrão conservador.
Testes com `client_factory` falso (classe com `generate_videos`, `get`, `download` simulados): ciclo completo; `ContentBlocked`; 429.
**Verifique:** `uv run pytest tests/unit/providers/video/test_veo.py -q` → verde.

**Passo 5 — Uso e custo reais (arquivo: `pipeline/video_gen.py`; ~50 min)**
Depois do download, `record_usage(provider="veo", metric="api_calls", quantity=1, cost_usd=custo)` (o custo real = segundos efetivos × preço do setting). A tela de uso (F0-T20) já soma por provedor. Teste: 2 cenas → 2 registros e `spent_usd("veo")` = 0,50.
**Verifique:** `uv run pytest tests/integration/pipeline/test_veo_usage.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `security-auditor` (chave nunca em log; arquivo baixado só para o diretório do storage) · registrar em `docs/conformidade/politicas-plataformas.md` (conteúdo sintético; política do Veo) com a data · marcar `- [x] **F3-T23**` · commit: `feat(veo): adaptador Veo com custo estimado, teto mensal e uso registrado`.

---

### F3-T24 · Adaptador ComfyUI: URL, workflows versionados, timeout e cancelamento
**Branch:** `feat/f3-t24-comfyui` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T22
**Leia antes:** `docs/ARQUITETURA.md` §4.5 (capacidade `gpu`), §5.2. **Documentação oficial do ComfyUI (API/servidor; confirme rotas e formato do workflow "API format" atuais).** Rotas usuais: `POST /prompt` (envia `{"prompt": <workflow>, "client_id": "<uuid>"}` → `prompt_id`), `GET /history/{prompt_id}` (saídas quando conclui), `GET /view?filename=&subfolder=&type=output` (baixar arquivo), `POST /interrupt` (cancela o que roda), `POST /queue` com `{"delete": [prompt_id]}` (remove da fila), WebSocket `/ws?clientId=` (progresso). **Não instale o ComfyUI nem modelos.**

**Passo 1 — Workflows versionados (arquivos: `providers/video/comfy_workflows/*.json`, `…/loader.py`; ~80 min)**
Cada workflow é o JSON do **formato de API** do ComfyUI com **marcadores** onde entram os parâmetros: `"text": "{{prompt}}"`, `"width": "{{width}}"`, `"height": "{{height}}"`, `"length": "{{frames}}"`, `"seed": "{{seed}}"`. Arquivos: `wan22_5b_t2v@v1.json`, `ltx_video_t2v@v1.json` (**esqueletos** com os nós conforme a documentação atual; o usuário ajusta nomes de modelo/checkpoint no ComfyUI dele). `load_workflow("wan22_5b_t2v@v1")` e `render_workflow(wf, params)` substituem marcadores (valores numéricos viram números); marcador sem valor → `DomainError("comfy.missing_param")`. Versão no nome: workflows **não são editados**, só ganham `@v2`.
Testes: marcadores substituídos; JSON resultante válido; workflow desconhecido → erro claro.
**Verifique:** `uv run pytest tests/unit/providers/video/test_comfy_workflows.py -q` → verde.

**Passo 2 — Quadros e duração, função pura (arquivo: `providers/video/comfyui.py`; ~40 min)**
`frames_for(duration_s, fps)`: Wan 2.2 5B tipicamente a **24 fps** e comprimentos do tipo `4n+1` (confirme na doc do workflow): `frames_for(5.0, 24) == 121`. Teste em tabela (3 durações).
**Verifique:** teste passa.

**Passo 3 — Cliente HTTP (arquivo: `providers/video/comfyui.py`; ~130 min)**
`ComfyUIProvider(base_url, workflow_name, client=None)` (`httpx.AsyncClient` injetável): `submit` → `POST /prompt` (guarda `prompt_id` como `operation_id`); `poll` → `GET /history/{id}`: vazio = `pending/running`; com `outputs` e status `success` = `succeeded`; com `status_str == "error"` = `failed` (mensagem de `messages`). `download` → localiza o arquivo de vídeo em `outputs` (`gifs`/`videos`/`images` conforme o nó de saída) e baixa com `GET /view`. `cancel` → `POST /interrupt` (se estiver rodando) e `POST /queue {"delete":[id]}` (se estiver na fila). `estimate_cost_usd = 0`. Conexão recusada → `ProviderUnavailable("ComfyUI não está rodando em <url>")`.
Testes com `httpx.MockTransport` simulando o servidor: submit→history vazio→history com saída→`/view` baixa bytes; erro de execução; conexão recusada; cancel chama as duas rotas.
**Verifique:** `uv run pytest tests/unit/providers/video/test_comfyui.py -q` → verde.

**Passo 4 — Segurança da URL (arquivo: `providers/video/comfyui.py`; ~50 min)**
A `url` vem do usuário: aceite só `http(s)://127.0.0.1`, `localhost` ou **IP privado** (10/8, 172.16/12, 192.168/16) por padrão; qualquer outro host exige `video_gen.comfyui.allow_remote=true` (aviso na UI). Nunca siga redirecionamentos para fora do host. Limite o tamanho do download (500 MB). Teste: `http://169.254.169.254` e `http://evil.example` → `DomainError("comfy.url_not_allowed")`.
**Verifique:** `uv run pytest tests/unit/providers/video/test_comfy_url.py -q` → verde.

**Passo 5 — Timeout e cancelamento no job (arquivo: `pipeline/video_gen.py`; ~50 min)**
O `assets.generate_video` já faz `poll` com timeout; no estouro chama `cancel` e falha com `RetryableError("video_gen.timeout")` (no máximo 1 retry). Se o job é cancelado pelo usuário, `cancel` é chamado **antes** de sair. Teste com o servidor simulado lento: estoura o timeout → `POST /interrupt` registrado.
**Verifique:** `uv run pytest tests/integration/pipeline/test_comfy_timeout.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `security-auditor` · marcar `- [x] **F3-T24**` · commit: `feat(comfyui): adaptador ComfyUI com workflows versionados, timeout e cancelamento`.

---

### F3-T25 · Origem do visual por cena + "Gerar com IA" (custo, confirmação, conteúdo sintético)
**Branch:** `feat/f3-t25-scene-visual-source` · **Tempo:** ~7 h (6 passos) · **Depende de:** F3-T23, F3-T03, F1-T22
**Leia antes:** `docs/UI-UX.md` (aba Cenas), `docs/plano/F3-1-render-incremental.md` (F3-T03).

**Passo 1 — Endpoint de estimativa (arquivo: `api/scenes/router.py`; ~60 min)**
`POST /scenes/{id}/actions/estimate-video` → `{"provider": "veo", "cost_usd": 0.25, "seconds": 5, "month_spent_usd": 1.10, "month_cap_usd": 5.00, "would_exceed": false, "needs_confirmation": true}` (usa `estimate_cost_usd` e `check_budget`; **não** chama o provedor). Teste de API com Fake.
**Verifique:** `uv run pytest tests/integration/api/test_estimate_video.py -q` → verde.

**Passo 2 — Gerar exige confirmação explícita (arquivo: `api/scenes/router.py`; ~60 min)**
`POST /scenes/{id}/actions/generate-video` `{"provider": "veo", "confirmed_cost_usd": 0.25}`: se o provedor é **pago** (`estimate > 0`), recusa (`409 video_gen.confirmation_required`) quando `confirmed_cost_usd` é ausente ou **menor** que a estimativa atual (o preço pode ter mudado entre o diálogo e o clique). Define `visual_source="ai_video"`, `video_prompt` e enfileira `assets.generate_video`. Marca a produção com `synthetic_content` pendente de declaração (F1-T22).
Testes: sem confirmação → 409; com valor menor → 409; correto → 202 e 1 job; orçamento estourado → 409 `budget.exceeded`.
**Verifique:** `uv run pytest tests/integration/api/test_generate_video.py -q` → verde.

**Passo 3 — Origem do visual na aba Cenas (arquivo: `frontend/src/features/production/scenes/VisualSource.tsx`; ~90 min)**
Seletor por cena: **Stock**, **Imagem por IA**, **Vídeo por IA**, **Meu arquivo** (T03). Escolher **Vídeo por IA** só aparece se `video_gen.enabled`; senão, o item vem desabilitado com `title` "Ative em Configurações › Vídeo por IA". Campo `video_prompt` (sugerido a partir de `visual_prompt`).
**Verifique:** teste: com `enabled=false` a opção está desabilitada.

**Passo 4 — Diálogo de custo (arquivo: `…/scenes/GenerateVideoDialog.tsx`; ~90 min)**
`ConfirmDialog` mostra **provedor, segundos, custo estimado em USD, gasto do mês e teto** (barra de uso com texto) e o aviso "Conteúdo gerado por IA será marcado como sintético". Botão **Gerar (US$ 0,25)** (valor no rótulo); para ComfyUI (custo 0) o texto muda para "Usa a GPU local; pode demorar". Estourar o teto: botão desabilitado com o motivo e link para o orçamento.
**Verifique:** testes: `would_exceed` desabilita o botão; confirmar envia `confirmed_cost_usd` igual ao exibido.

**Passo 5 — Marcação de conteúdo sintético (arquivos: `domain/compliance.py`, `pipeline/seo.py`; ~60 min)**
Qualquer cena `ai_video`/`ai_image` torna `synthetic_disclosure` **obrigatória** (F1-T22) e o `seo.generate` acrescenta a linha de divulgação ("Este vídeo contém trechos gerados por IA") quando o usuário confirma. Teste: produção com 1 cena `ai_video` → compliance FAIL até responder; resposta `synthetic_content=true` → OK e a descrição contém a linha.
**Verifique:** `uv run pytest tests/unit/domain/test_compliance.py -q -k synthetic` → verde.

**Passo 6 — Fechamento (~20 min)**
Gates · revisão do `platform-compliance` e do `ui-reviewer` · `jest-axe` · `# TODO(F3-T28)` · marcar `- [x] **F3-T25**` · commit: `feat(scenes): origem do visual por cena e geração de vídeo por IA com custo e confirmação`.

---

### F3-T26 · Teste de conexão do ComfyUI com GPU/VRAM detectada no desktop
**Branch:** `feat/f3-t26-comfy-check` · **Tempo:** ~3 h (4 passos) · **Depende de:** F3-T24, F2-T07
**Leia antes:** `docs/PLANO-DESENVOLVIMENTO.md` (F2-T07: detecção de GPU/VRAM no desktop). Rota do ComfyUI `GET /system_stats` (dispositivos, VRAM) — confirme na documentação.

**Passo 1 — Verificação no backend (arquivo: `providers/video/comfyui.py`; ~60 min)**
`async def check_connection() -> ConnectionReport`: `GET /system_stats` → `{"reachable": true, "version": "…", "devices": [{"name", "vram_total_mb", "vram_free_mb"}]}`; registra o **workflow escolhido existe** (arquivo carregável) e se há VRAM suficiente (≥ 8 GB recomendado; **aviso**, não bloqueio). Inacessível → `reachable=false` com a dica "Abra o ComfyUI e confira a URL".
Teste com `MockTransport`: normal; 6 GB → aviso `low_vram`; recusa de conexão.
**Verifique:** `uv run pytest tests/unit/providers/video/test_comfy_check.py -q` → verde.

**Passo 2 — Registrar como testador de credencial/configuração (arquivo: `api/settings/video_gen.py`; ~40 min)**
`POST /api/v1/settings/video_gen/actions/test-comfyui` devolve o relatório. Reaproveite a política de URL do T24 passo 4.
**Verifique:** teste de API.

**Passo 3 — UI (arquivos: `frontend/src/features/settings/video-gen/*`; ~80 min)**
Rota `/settings/video` (ou a seção de vídeo por IA): interruptor geral (desligado), prioridade `ComfyUI → Veo`, campos (URL, workflow), botão **Testar conexão** com resultado em texto + ícone (GPU, VRAM livre, avisos). No desktop, compara a GPU detectada na F2-T07 com a do ComfyUI e mostra divergência.
**Verifique:** testes de componente: resultado `low_vram` mostra o aviso e **não** impede salvar.

**Passo 4 — Fechamento (~15 min)**
Gates · `jest-axe` · revisão do `ui-reviewer` · `# TODO(F3-T28)` · marcar `- [x] **F3-T26**` · commit: `feat(comfyui): teste de conexão com GPU e VRAM detectadas`.

---

### F3-T27 · Regra automática por tipo de cena (ComfyUI → Veo → stock) respeitando o orçamento
**Branch:** `feat/f3-t27-auto-visual-rule` · **Tempo:** ~3 h (4 passos) · **Depende de:** F3-T25, F3-T24
**Leia antes:** `docs/MODELO-DADOS.md` (`settings`: `auto_scenes`, `preferred`).

**Passo 1 — Decisão, função pura (arquivo: `pipeline/visual_rule.py`; ~70 min)**
```python
def choose_visual(scene_section: str, cfg: VideoGenSettings, state: AutoState) -> VisualChoice
```
Regras: se `cfg.enabled` e `scene_section ∈ cfg.auto_scenes` (padrão `["hook"]`): percorre `cfg.preferred` na ordem; ComfyUI só se `state.comfy_reachable`; Veo só se `state.budget_ok` **e** `state.production_seconds_left ≥ clip_seconds`; **o primeiro que servir vence**; nada serve → `stock`. Cena `locked` ou com `asset_override_id` → **não muda**. Nunca escolhe provedor pago sem orçamento.
Tabela de casos: (hook, ComfyUI ok) → comfyui; (hook, ComfyUI fora, Veo com orçamento) → veo; (hook, ambos fora) → stock; (body, qualquer) → stock; (hook, `enabled=false`) → stock; (hook, cena travada) → mantém.
**Verifique:** `uv run pytest tests/unit/pipeline/test_visual_rule.py -q` → verde.

**Passo 2 — Aplicar no `assets.resolve` (arquivo: `pipeline/assets.py`; ~60 min)**
Antes de buscar stock, chama `choose_visual`; se a escolha é IA, enfileira `assets.generate_video` (T22) e a cena só é considerada resolvida quando ele termina; **falha da IA → cai para stock automaticamente** (mensagem em `progress_message`: "Vídeo por IA indisponível; usando stock"). A decisão automática de **provedor pago** continua exigindo o custo dentro do teto mensal **mas não pede confirmação por cena**: exige o opt-in explícito `video_gen.auto_paid=true` (padrão `false`; sem ele, Veo **nunca** é escolhido automaticamente, só manualmente pela T25).
Testes com Fakes: `auto_paid=false` + só Veo → stock; `auto_paid=true` + orçamento ok → Veo; IA falha → stock.
**Verifique:** `uv run pytest tests/integration/pipeline/test_auto_visual.py -q` → verde.

**Passo 3 — UI (arquivo: `frontend/src/features/settings/video-gen/AutoRules.tsx`; ~50 min)**
Escolha de quais seções são automáticas (`hook`, `summary`, `cta`), prioridade e o interruptor **"Permitir Veo automático (gasta dinheiro)"** com texto de risco e teto mostrado ao lado.
**Verifique:** teste: ligar `auto_paid` mostra o aviso e exige confirmar.

**Passo 4 — Fechamento (~15 min)**
Gates · revisão do `ui-reviewer` · marcar `- [x] **F3-T27**` · commit: `feat(videogen): regra automática por tipo de cena respeitando o orçamento`.

---

### F3-T28 · Manual: cenas, editor de timeline, vídeo por IA, comentários
**Branch:** `feat/f3-t28-manual-advanced` · **Tempo:** ~6 h (4 passos) · **Depende de:** F3-T21, F3-T25, F0-T27
**Leia antes:** `docs/ARQUITETURA.md` §6.1 (ADR-018), os capítulos de `docs/manual/`, e `grep -rn "TODO(F3-T28)"` (todos os pontos deixados nas tarefas da F3).

**Passo 1 — Capítulos (arquivos: `docs/manual/*.md`; ~210 min)**
Com front matter (`id`, `title`, `route`, `order`), pt-BR, linguagem de usuário, "o que é · passo a passo · o que pode dar errado":
1. `cenas` (`/p/:slug/productions`; trocar termo, escolher resultado, subir seu clipe, travar cena, re-render só do que mudou);
2. `editor-de-timeline` (aparar, dividir, mover, excluir, texto, transição, volume; **tabela de atalhos**; desfazer; renderizar trecho; conflitos ao regenerar roteiro);
3. `video-por-ia` (o que é, **desligado por padrão**, ComfyUI local x Veo pago, como estimar e confirmar o custo, teto mensal, conteúdo sintético, o que fazer quando o provedor bloqueia ou falha);
4. `comentarios` (varredura, riscos, nunca responder sozinho a temas de saúde/crise, aprovar e enviar);
5. `esteira-calendario` (Kanban, Lista, ações em massa, atalhos, calendário e reagendar);
6. `shorts` (Short derivado, fundo borrado x corte, publicação).
Atualize `solucao-de-problemas` e `glossario` (Junção, Proxy, Rascunho, *Rebase*).
Remova de `MANUAL_EXEMPT` (em `scripts/check_docs.py`) as rotas que ganharam capítulo.
**Verifique:** `python scripts/check_docs.py` → `documentação consistente`.

**Passo 2 — Capturas (arquivos: `docs/manual/img/*.png`; ~90 min)**
Playwright com fakes nos **dois temas** (editor com 3 clipes e uma transição; diálogo de custo; aba Cenas). Sem dados pessoais nem chave.
**Verifique:** links de imagem resolvem (`check_docs.py`).

**Passo 3 — Ajuda contextual e atalhos (~50 min)**
Garanta que `?`/`F1` abre o capítulo certo em cada nova rota e que **Ajuda › Atalhos do editor** usa a mesma tabela de `shortcuts.ts` (T16b). Teste do painel estendido.
**Verifique:** `pnpm test` verde.

**Passo 4 — Fechamento (~15 min)**
`grep -rn "TODO(F3-T28)"` → **nenhum resultado** · `python scripts/check_docs.py` · marcar `- [x] **F3-T28**` · commit: `docs(manual): cenas, editor de timeline, vídeo por IA, comentários e Shorts`.
