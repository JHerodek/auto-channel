# F4, Inteligência (parte 1): analytics, insights, palavras-chave, horários, YPP e Visão Geral

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F4-T01 a F4-T08. Pressupõe F0 a F3 concluídas (em especial F1-T23 OAuth, F1-T24a/b publisher e QuotaMeter, F0-T20 `usage_records`).
> **Regras desta parte:** nunca chamar a YouTube Analytics API real em teste (só `httpx.MockTransport` e cassetes sem segredos); toda chamada vai dentro de job, com `rate_key` e QuotaMeter; texto de UI em pt-BR; gráficos só com tokens `--chart-*` (sem cor literal). Peça revisão ao `ui-reviewer` nas telas e ao `platform-compliance` onde a ficha disser.

---

### F4-T01 · Coleta do YouTube Analytics (D+1 / D+7 / D+28)
**Branch:** `feat/f4-t01-analytics-collect` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T24a, F1-T23
**Leia antes:** `docs/MODELO-DADOS.md` (`analytics_snapshots`, `publications`), `docs/ARQUITETURA.md` §4.1 (`analytics.collect`) e §5.5 (cota). Documentação oficial: YouTube Analytics API, método `reports.query` (confirme parâmetros e métricas atuais).
**Resultado observável:** para uma publicação com data fixa, o job grava 3 snapshots (`d1`, `d7`, `d28`) com views, watch time, CTR e curva de retenção, usando só respostas simuladas.

**Passo 1 — Modelo e migração (arquivo: `db/models/analytics_snapshot.py`; ~40 min)**
Campos do modelo de dados (`window` ∈ `d1|d7|d28|daily`, `retention_curve` em `JSON`). Acrescente `UNIQUE(publication_id, window)` para o *upsert* (as janelas `daily` não entram: use `captured_at` na chave só para elas, no serviço). Migração via `/migration`.
**Verifique:** `uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head` → sem erro.

**Passo 2 — Agenda das janelas, função pura (arquivo: `pipeline/analytics_schedule.py`; ~50 min)**
```python
WINDOWS = {"d1": 1, "d7": 7, "d28": 28}

def due_windows(published_at: datetime, collected: set[str], now: datetime) -> list[str]:
    """Janelas cuja data (published_at + N dias, às 00:00 UTC do dia seguinte) já passou e ainda não foram coletadas."""
```
Exemplo: `published_at = 2026-12-01T15:00Z`, `collected = {"d1"}`, `now = 2026-12-09T10:00Z` → `["d7"]`; `now = 2026-12-30T10:00Z` → `["d7", "d28"]`. O YouTube Analytics tem atraso de ~48 h para alguns dados: a coleta só roda **2 dias após** o fim da janela (`lag_days=2`, passado pelo agendador; `due_windows` puro usa `lag_days=0`, e o exemplo acima vale com 0).
Testes em tabela com esses casos + publicação ainda não publicada (`published_at=None`) → `[]`.
**Verifique:** `uv run pytest tests/unit/pipeline/test_analytics_schedule.py -q` → verde.

**Passo 3 — Cliente do `reports.query` (arquivo: `publishers/youtube/analytics.py`; ~110 min)**
`GET https://youtubeanalytics.googleapis.com/v2/reports` com `Authorization: Bearer <get_access_token(account)>` e parâmetros:
```
ids=channel==MINE
startDate=2026-12-01&endDate=2026-12-08
dimensions=video
filters=video==<external_id>
metrics=views,estimatedMinutesWatched,averageViewDuration,averageViewDurationPercentage,likes,comments,shares,subscribersGained
```
Impressões e CTR (`impressions`, `impressionsClickThroughRate`) e a curva de retenção (`dimensions=elapsedVideoTimeRatio`, `metrics=audienceWatchRatio,relativeRetentionPerformance`, `filters=video==<id>`) são **consultas separadas**; confirme na doc quais métricas aceitam quais dimensões e registre no cabeçalho do arquivo a data de verificação. A resposta tem `columnHeaders` e `rows`: faça um parser que monta `dict` por nome de coluna (nunca por posição fixa).
Exemplo de resposta simulada: `{"columnHeaders":[{"name":"views"},{"name":"estimatedMinutesWatched"}],"rows":[[1240, 3110]]}` → `{"views": 1240, "estimatedMinutesWatched": 3110}`. Sem `rows` (vídeo sem dados) → `{}` e snapshot com zeros.
Erros: 403 `insufficientPermissions` → `PermanentError("youtube.analytics_scope_missing")` (pede reconexão); 429 → `RateLimited`; 401 → renova token uma vez (F1-T23 passo 5).
Testes com `httpx.MockTransport`: parser, 403, 429, ausência de linhas.
**Verifique:** `uv run pytest tests/unit/publishers/youtube/test_analytics.py -q` → verde. `grep -rn "youtubeanalytics" tests | grep -v MockTransport` → nada.
Se falhar: coluna inesperada no `columnHeaders` → o parser deve ignorá-la (não lançar).

**Passo 4 — Cota e `rate_key` (arquivo: `publishers/quota.py`; ~30 min)**
A Analytics API tem cota própria, separada da Data API. Acrescente a regra `YOUTUBE_ANALYTICS = QuotaRule("youtube_analytics", daily_limit=<valor da doc>, costs={"reports.query": 1}, reset_tz="America/Los_Angeles")` (confirme o limite atual na doc oficial e deixe a data de verificação num comentário). O `rate_key` do job é `youtube_analytics:<cliente>`.
**Verifique:** teste unitário: 3 consultas por publicação consomem 3 unidades.

**Passo 5 — Job `analytics.collect` (arquivo: `pipeline/analytics.py`; ~110 min)**
`@job_handler("analytics.collect")`: payload `{"publication_id", "window"}` (`required_capability="io"`). Resolve a conta (`social_accounts`), pede o token, chama o cliente (métricas + retenção + impressões), grava o snapshot por *upsert* (mesma chave → atualiza, não duplica), registra uso (`quota_units`) e publica `analytics.updated`. Agendador (F0-T15): job diário `analytics.schedule` que, para cada publicação `published`, usa `due_windows` e enfileira o que falta com `idempotency_key = sha256(f"{publication_id}:{window}")`.
Teste com Google simulado: publicação de 29 dias atrás → 3 jobs enfileirados; rodar o agendador de novo → 0 novos; rodar `analytics.collect` duas vezes → 1 linha.
**Verifique:** `uv run pytest tests/integration/pipeline/test_analytics_collect.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · revisão do `platform-compliance` (uso de dados de Analytics, política de dados de usuário do Google) · marcar `- [x] **F4-T01**` · commit: `feat(analytics): coleta do YouTube Analytics em D+1, D+7 e D+28`.

---

### F4-T02a · Tela Analytics: cartões, série temporal e tabela
**Branch:** `feat/f4-t02a-analytics-ui` · **Tempo:** ~6 h (5 passos) · **Depende de:** F4-T01
**Leia antes:** `docs/FRONTEND.md` §4 (tokens `--chart-*`), §7 (`StatCard`, `DataTable`), §8 (dados), `docs/UI-UX.md` (`/p/:slug/analytics`).

**Passo 1 — API de leitura (arquivo: `api/analytics/router.py`; ~70 min)**
`GET /projects/{project_id}/analytics/summary?from=2026-11-01&to=2026-11-30` → `{"views", "watch_time_min", "avg_view_pct", "subs_gained", "ctr", "deltas": {"views_pct": 12.5, ...}}` (delta contra o período anterior de mesmo tamanho). `GET …/analytics/series?metric=views&granularity=day` → `[{"date", "value"}]`. `GET …/analytics/publications` (paginado, ordenável por `views`, `avg_view_pct`, `ctr`).
**Verifique:** teste de API com snapshots de fixture: soma e delta conferem (ex.: períodos 100 e 112 views → `views_pct == 12.0`).

**Passo 2 — Tokens de gráfico (arquivo: `frontend/src/styles/tokens.css`; ~20 min)**
Defina `--chart-1` a `--chart-5` nos dois temas (contraste AA contra `--surface`) e mapeie em `@theme inline` (`--color-chart-1: var(--chart-1)` …). Nenhuma cor literal nos componentes.
**Verifique:** `grep -rnE "#[0-9a-fA-F]{3,6}" frontend/src --include=*.tsx` → nada.

**Passo 3 — `StatCard` e série temporal (arquivos: `components/StatCard.tsx`, `features/analytics/ViewsChart.tsx`; ~100 min)**
```bash
cd frontend && pnpm add recharts
```
`StatCard` (título, valor, delta com ícone **e** sinal, anel opcional). `ViewsChart` com `LineChart` do Recharts: `stroke="var(--chart-1)"`, eixo de datas com `Intl.DateTimeFormat` no fuso do projeto, `aria-label` e uma **tabela alternativa** oculta visualmente para leitores de tela. Respeita `prefers-reduced-motion` (`isAnimationActive={false}`).
**Verifique:** teste de componente: `StatCard` com delta negativo mostra "−" e a classe de `--danger`; `jest-axe` sem violações.

**Passo 4 — Página (arquivo: `features/analytics/AnalyticsPage.tsx`; ~100 min)**
Rota `/p/:slug/analytics`: seletor de período (7/28/90 dias, na URL `?range=28d`), 4 `StatCard`, o gráfico, `DataTable` por publicação com ordenação. `EmptyState` ("Os dados chegam 2 dias após a publicação") quando não há snapshots. Atualiza por SSE (`analytics.updated`), sem polling.
**Verifique:** teste com dados mockados: trocar `range` refaz a consulta com `from/to` certos.

**Passo 5 — Fechamento (~20 min)**
Gates do backend e do frontend · `# TODO(F4-T14)` manual · marcar `- [x] **F4-T02a**` · commit: `feat(analytics): tela Analytics com cartões, série temporal e tabela`. Peça revisão ao `ui-reviewer`.

---

### F4-T02b · Curva de retenção com marcadores de cena
**Branch:** `feat/f4-t02b-retention-curve` · **Tempo:** ~5 h (4 passos) · **Depende de:** F4-T02a
**Leia antes:** `docs/MODELO-DADOS.md` (`audio_masters.scene_boundaries`, `analytics_snapshots.retention_curve`).

**Passo 1 — Alinhar curva e cenas, função pura (arquivo: `pipeline/retention.py`; ~70 min)**
A curva do YouTube vem em **razão do tempo** (`elapsedVideoTimeRatio` de 0,01 a 1,00, 100 pontos). Converta as fronteiras das cenas (segundos) em razão: `ratio = start_s / duration_s`.
```python
def scene_markers(boundaries: list[dict], duration_s: float) -> list[Marker]: ...
def drop_per_scene(curve: list[float], markers: list[Marker]) -> list[SceneDrop]: ...
```
Exemplo: duração 300 s, cenas em `[0, 45, 150, 300]`; curva `[1.0, ... ]` com retenção 0,82 em 15% (45 s) e 0,55 em 50% (150 s) → queda da cena 2 = `0,82 − 0,55 = 0,27`. `SceneDrop(scene_id, start_ratio, retention_at_start, retention_at_end, drop)`.
Testes: o exemplo; curva vazia → `[]`; cena de 1 ponto da curva não divide por zero.
**Verifique:** `uv run pytest tests/unit/pipeline/test_retention.py -q` → verde.

**Passo 2 — Endpoint (arquivo: `api/analytics/router.py`; ~40 min)**
`GET /productions/{id}/analytics/retention` → `{"curve": [...], "markers": [...], "drops": [...]}` usando o snapshot mais recente com curva e o `audio_masters` da produção.
**Verifique:** teste de API com fixture do exemplo acima.

**Passo 3 — Gráfico com marcadores (arquivo: `features/analytics/RetentionChart.tsx`; ~100 min)**
`AreaChart` (`--chart-2`) + `ReferenceLine` verticais por cena com rótulo "Cena N" e destaque (`--warning`) na maior queda. Ao clicar num marcador, mostra o texto da narração da cena (leitura, vinda do roteiro). Aba "Analytics" no Estúdio da produção (`?tab=history` existe; crie o bloco dentro dela ou a aba `analytics` se o sitemap permitir: **não crie rota nova sem checar `docs/UI-UX.md` §2**, pergunte se divergir).
**Verifique:** teste: a maior queda recebe o destaque; tabela alternativa tem N linhas.

**Passo 4 — Fechamento (~15 min)**
Gates · marcar `- [x] **F4-T02b**` · commit: `feat(analytics): curva de retenção com marcadores de cena`. Peça revisão ao `ui-reviewer`.

---

### F4-T03 · Insights de retenção + "aplicar ao prompt"
**Branch:** `feat/f4-t03-retention-insights` · **Tempo:** ~6 h (5 passos) · **Depende de:** F4-T01, F1-T03
**Leia antes:** `docs/ARQUITETURA.md` §5.1 (laço de retenção), `docs/MODELO-DADOS.md` (`strategy_reports`, `prompt_templates`), skill `prompt-engineering`.
**Resultado observável:** o insight "ganchos que começam com pergunta retêm mais" vira uma instrução no prompt do roteiro e muda o texto gerado (verificado com o `FakeLLMProvider` pela presença da instrução no prompt enviado).

**Passo 1 — Esquema e template (arquivos: `providers/llm/prompts/schemas.py`, seed `retention_analysis.json`; ~60 min)**
```python
class InsightOut(BaseModel):
    finding: str = Field(min_length=10)            # "Queda de 27% na cena 2 (explicação)"
    evidence: list[str]                             # ["cena 2: 0,82 → 0,55"]
    recommendation: str                             # frase imperativa curta
    prompt_instruction: str = Field(max_length=300)  # texto pronto para entrar no prompt do roteiro
class InsightBatch(BaseModel):
    insights: list[InsightOut] = Field(min_length=1, max_length=5)
```
Seed do `retention_analysis` (pt-BR) recebe `drops` (de F4-T02b), `hook_text`, `duration_s`, `views`; exige que cada insight cite evidência numérica recebida (sem inventar números).
**Verifique:** teste valida a seed contra as variáveis (renderiza com exemplos).

**Passo 2 — Job `insights.generate` (arquivo: `pipeline/insights.py`; ~100 min)**
Roda quando existe snapshot `d7` com curva: monta o contexto, chama o LLM (`FakeLLMProvider` em teste), valida, grava `strategy_reports` (`kind="retention_insights"`, `period`, `content`, `model`, `applied=False`). Rejeita (descarta) insights cuja `evidence` contenha número que **não** está nos `drops` enviados (checagem por regex dos números).
Teste: Fake devolve 2 insights, um com número inventado ("queda de 90%") → só 1 gravado.
**Verifique:** `uv run pytest tests/integration/pipeline/test_insights.py -q` → verde.

**Passo 3 — Aplicar ao prompt (arquivo: `pipeline/insights.py`; ~80 min)**
`apply_insight(session, project_id, report_id, insight_index)`: cria **nova versão** do override do projeto do template `script_long` (F1-T03; nunca altera a versão anterior) acrescentando ao `system_prompt` um bloco `Diretrizes aprendidas:\n- <prompt_instruction>`; marca o relatório `applied=True`; audita (`insight.apply`). Desfazer: `revert` volta a ativar a versão anterior.
Teste: aplicar → `get_active_template(kind="script_long")` do projeto contém a instrução e a versão sobe de 1 para 2; reverter → volta à 1; o `script.generate` seguinte envia o texto no prompt (verifique em `fake.calls`).
**Verifique:** teste passa.

**Passo 4 — API e UI (arquivos: `api/insights/router.py`, `features/analytics/InsightsPanel.tsx`; ~100 min)**
`GET /projects/{project_id}/insights`, `POST …/insights/{id}/actions/apply`, `…/actions/revert`. Painel com cada insight (achado, evidência, botão **Aplicar ao prompt** com `ConfirmDialog` mostrando o texto que será incluído) e selo "Aplicado".
**Verifique:** testes de componente: confirmar chama `apply`; selo aparece depois.

**Passo 5 — Fechamento (~15 min)**
Gates · marcar `- [x] **F4-T03**` · commit: `feat(insights): insights de retenção e aplicação ao prompt versionado`.

---

### F4-T04 · Palavras-chave e tendências
**Branch:** `feat/f4-t04-keywords` · **Tempo:** ~5 h (5 passos) · **Depende de:** F1-T01
**Leia antes:** `docs/ARQUITETURA.md` §5.4 (fontes plugáveis; `search.list` custa 100 unidades), `docs/MODELO-DADOS.md` (`strategy_reports`).

**Passo 1 — Porta `KeywordSource` (arquivo: `pipeline/strategy/keywords.py`; ~40 min)**
```python
class KeywordSource(Protocol):
    name: str
    async def suggest(self, seed: str, *, language: str, limit: int = 20) -> list[KeywordHit]: ...
@dataclass(frozen=True)
class KeywordHit:
    term: str
    source: str
    popularity: float | None   # 0..1, se a fonte informar
```
Fontes: `LLMKeywordSource` (usa o `LLMProvider`, sem custo de cota), `YouTubeSuggestSource` (`search.list`, **opt-in**, 100 unidades por chamada, passa pelo QuotaMeter) e `FakeKeywordSource`.
**Verifique:** `uv run mypy` verde.

**Passo 2 — Pontuação e deduplicação, função pura (arquivo: `pipeline/strategy/keywords.py`; ~70 min)**
`rank(hits, existing_titles) -> list[RankedKeyword]`: normaliza (minúsculas, sem acento), funde duplicatas somando fontes, `score = 0,6·popularidade_média + 0,4·(nº de fontes / total de fontes)`, e **penaliza** (−0,3) termos já usados em títulos existentes.
Exemplo: "como dormir melhor" (fontes LLM e YouTube, popularidade 0,8 e 0,6) → `0,6·0,7 + 0,4·1,0 = 0,82`; se já existe vídeo com esse título → `0,52`.
Testes: o exemplo; termos com acento/caixa diferente fundem em um.
**Verifique:** `uv run pytest tests/unit/pipeline/test_keywords_rank.py -q` → verde.

**Passo 3 — Job `strategy.keywords` (arquivo: `pipeline/strategy/keywords.py`; ~70 min)**
Payload `{"project_id", "seed"}`; escolhe as fontes ativas nas configurações; grava `strategy_reports` (`kind="keywords"`). O YouTube só roda se `strategy.youtube_suggest = true` (padrão `false`), com aviso de custo de cota na UI.
Teste com `FakeKeywordSource` e `FakeLLMProvider`: relatório gravado com ranking ordenado; fonte YouTube desligada → 0 chamadas.
**Verifique:** `uv run pytest tests/integration/pipeline/test_strategy_keywords.py -q` → verde.

**Passo 4 — Tela Estratégia › Palavras-chave (arquivos: `features/strategy/KeywordsTab.tsx`; ~90 min)**
Campo de tema, botão **Pesquisar** (job + `JobProgress`), tabela ordenável, ação **Criar ideia** (cria `ideas` com `source="trend"`). Rota `/p/:slug/strategy`.
**Verifique:** teste: **Criar ideia** chama o endpoint com a palavra-chave.

**Passo 5 — Fechamento (~15 min)**
Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T04**` · commit: `feat(strategy): palavras-chave com fontes plugáveis e ranking`.

---

### F4-T05 · Heatmap de horários + sugestão de agendamento
**Branch:** `feat/f4-t05-posting-times` · **Tempo:** ~6 h (5 passos) · **Depende de:** F4-T01
**Leia antes:** `docs/ARQUITETURA.md` §5.4 (Horários: 12h–15h e 18h–21h até haver 4 semanas de dados próprios).

**Passo 1 — Agregação, função pura (arquivo: `pipeline/strategy/posting_times.py`; ~100 min)**
```python
def heat_matrix(posts: list[PostPerf], tz: str) -> list[list[float | None]]:
    """7 linhas (seg..dom) × 24 colunas (hora local). Valor = média de views em D+7 normalizada 0..1; None = sem dados."""
```
`PostPerf(published_at_utc, views_d7)`. Converta para o fuso do projeto (`zoneinfo`), agrupe por (dia da semana, hora), média por célula, normalize dividindo pela maior média. Exemplo numérico: 3 posts terça 12h com views `[100, 140, 120]` (média 120) e 2 posts quinta 19h com `[240, 240]` (média 240) → célula quinta 19h = 1,0; terça 12h = 0,5; demais `None`.
Testes: o exemplo; post às 23:30 UTC com fuso America/Sao_Paulo cai na hora local 20; mudança de dia no fuso.
**Verifique:** `uv run pytest tests/unit/pipeline/test_posting_times.py -q` → verde.

**Passo 2 — Sugestão com *fallback* do nicho (arquivo: `pipeline/strategy/posting_times.py`; ~70 min)**
`suggest_slots(posts, tz, now, count=3)`: com **menos de 4 semanas de dados** (primeiro post há < 28 dias) **ou menos de 8 posts**, devolve os padrões do nicho (janelas 12h–15h e 18h–21h, dias úteis) marcando `source="niche_default"`; senão as `count` melhores células com pelo menos 2 posts (`source="own_data"`), sem repetir o mesmo dia, e **sempre no futuro** a partir de `now`.
Exemplo: dados insuficientes e `now = terça 10:00` → `[terça 12:00, terça 18:00, quarta 12:00]`.
Testes: ambos os ramos; células com 1 post ignoradas.
**Verifique:** testes passam.

**Passo 3 — API (arquivo: `api/strategy/router.py`; ~40 min)**
`GET /projects/{project_id}/strategy/posting-times` → `{"matrix", "suggestions", "sample_size", "source"}`.
**Verifique:** teste de API com fixture.

**Passo 4 — Heatmap e integração ao agendar (arquivos: `features/strategy/PostingTimesTab.tsx`, `features/production/publish/FinalApproval.tsx`; ~110 min)**
Grade 7×24 com intensidade por token (escala sequencial de `--chart-1` com opacidade), **valores também em texto** (tooltip e `aria-label` "terça 12h: 120 views em média"); células `None` com padrão tracejado. No painel de aprovação final (F1-T26b) substitui a sugestão fixa do nicho pelas `suggestions` e mostra "baseado em N vídeos".
**Verifique:** testes de componente: célula sem dado tem texto "sem dados"; `jest-axe` limpo.

**Passo 5 — Fechamento (~15 min)**
Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T05**` · commit: `feat(strategy): heatmap de horários e sugestão de agendamento`. Peça revisão ao `ui-reviewer`.

---

### F4-T06 · Ganchos e CTAs com desempenho
**Branch:** `feat/f4-t06-hooks-ctas` · **Tempo:** ~5 h (4 passos) · **Depende de:** F4-T01
**Leia antes:** `docs/ARQUITETURA.md` §5.4 (biblioteca de ganchos e CTAs).

**Passo 1 — Extração e classificação (arquivo: `pipeline/strategy/hooks.py`; ~80 min)**
Do roteiro, o gancho é a cena `hook` e o CTA a cena `cta`. Classifique o gancho por **tipo** com regras simples (função pura): `question` (termina com `?` ou começa com "Você sabia"), `statistic` (contém número seguido de `%` ou "pessoas"), `story` ("Imagine", "Era uma vez"), `claim` (resto). Exemplos: "Você já acordou cansado?" → `question`; "80% das pessoas dormem mal" → `statistic`.
**Verifique:** `uv run pytest tests/unit/pipeline/test_hooks_classify.py -q` → verde (≥ 8 casos).

**Passo 2 — Desempenho, função pura (arquivo: `pipeline/strategy/hooks.py`; ~70 min)**
Por tipo: média de `avg_view_pct` e de retenção aos 15 s (da curva: ponto 15 s / duração) entre as produções publicadas, com `n` (amostras). Só mostra tipos com `n ≥ 3`; `n < 3` aparece como "poucos dados".
Exemplo: `question`: `[0,52, 0,48, 0,56]` → média 0,52 (n=3); `statistic`: `[0,40, 0,44]` → "poucos dados".
**Verifique:** testes passam.

**Passo 3 — API e tela (arquivos: `api/strategy/router.py`, `features/strategy/HooksTab.tsx`; ~100 min)**
`GET /projects/{project_id}/strategy/hooks` → tabela de tipos, desempenho e os melhores exemplos reais (texto do gancho + `avg_view_pct`). Botão **Usar como diretriz** reaproveita `apply_insight` (F4-T03) com a instrução "Prefira ganchos do tipo pergunta".
**Verifique:** teste: **Usar como diretriz** gera nova versão do template.

**Passo 4 — Fechamento (~15 min)**
Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T06**` · commit: `feat(strategy): biblioteca de ganchos e CTAs com desempenho medido`.

---

### F4-T07 · Monetização: estágio frente ao YPP, plano e links de afiliado
**Branch:** `feat/f4-t07-monetization-stage` · **Tempo:** ~6 h (5 passos) · **Depende de:** F4-T01, F1-T21
**Leia antes:** `docs/MODELO-DADOS.md` (`monetization_links`), `docs/ARQUITETURA.md` §5.4. **Confirme na página oficial do Programa de Parcerias do YouTube os limites atuais** (hoje: o nível por anúncios exige 1.000 inscritos e 4.000 horas públicas de exibição em 12 meses, ou 10 milhões de visualizações de Shorts em 90 dias; há também um nível inicial com limites menores para assinaturas/fãs) e registre **a data de verificação** no código e em `docs/conformidade/politicas-plataformas.md`. Peça revisão ao `platform-compliance`.

**Passo 1 — Limites configuráveis (arquivo: `pipeline/strategy/monetization.py`; ~40 min)**
```python
@dataclass(frozen=True)
class YppThresholds:
    subscribers: int = 1000
    watch_hours_12m: int = 4000
    shorts_views_90d: int = 10_000_000
    verified_on: str = "2026-11-17"   # atualizar após conferir
```
Os limites ficam no namespace de configuração `strategy` (global), editáveis, **não** fixos no código: mudam com o tempo.
**Verifique:** teste: sobrescrever `subscribers=500` muda o resultado do passo 2.

**Passo 2 — Cálculo do estágio, função pura (arquivo: `pipeline/strategy/monetization.py`; ~80 min)**
`ypp_progress(subs, watch_hours_12m, shorts_views_90d, thresholds) -> YppProgress` com `pct_subscribers`, `pct_hours`, `pct_shorts`, `eligible_long`, `eligible_shorts`, `eta_days` (extrapolação linear do ritmo dos últimos 28 dias; `None` se o ritmo é ≤ 0).
Exemplo: 640 inscritos e 1.900 h → 64% e 47,5%; ritmo de +40 inscritos e +150 h por 28 dias → `eta_days` limitado pelo mais lento: horas faltam 2.100 / (150/28) ≈ 392 dias.
Testes: elegível exatamente nos limites; ritmo zero → `eta_days=None`; Shorts à parte.
**Verifique:** `uv run pytest tests/unit/pipeline/test_ypp.py -q` → verde.

**Passo 3 — Coleta de inscritos e horas (arquivo: `publishers/youtube/analytics.py`; ~70 min)**
Consulta de canal (`dimensions` vazio, `metrics=subscribersGained,subscribersLost,estimatedMinutesWatched`, janela de 365 dias) e total atual de inscritos via `channels.list?part=statistics&mine=true` (1 unidade; QuotaMeter). Guarda um `strategy_reports` (`kind="monetization"`) por dia. **Aviso na UI:** a API traz horas totais do canal; o YouTube conta só **exibição pública** — o número é uma estimativa e o Studio é a fonte oficial.
**Verifique:** testes com MockTransport.

**Passo 4 — Plano por estágio e links (arquivos: `pipeline/strategy/monetization.py`, `api/monetization/router.py`; ~90 min)**
Plano em texto por faixa (`<25%`: "foque em retenção e frequência", `25–75%`: "…", `≥75%`: "prepare a solicitação"), gerado por regra (sem LLM). CRUD de `monetization_links` (`name`, `url` validada `http(s)`, `network`, `disclosure_text`, `is_active`); `GET /projects/{project_id}/monetization`. Os links ativos entram no bloco de descrição do SEO (F1-T21) **sempre com** o `disclosure_text` (aviso de afiliado); sem aviso → 422.
**Verifique:** teste: link sem `disclosure_text` → 422; descrição do SEO inclui link + aviso.

**Passo 5 — Tela e fechamento (arquivo: `features/strategy/MonetizationTab.tsx`; ~90 min)**
Barras de progresso (rótulo em texto + `role="progressbar"`), plano, tabela de links. Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T07**` · commit: `feat(strategy): estágio do YPP, plano de monetização e links de afiliado`.

---

### F4-T08 · Visão Geral global (projetos, custos, cotas, disco, alertas)
**Branch:** `feat/f4-t08-global-overview` · **Tempo:** ~6 h (5 passos) · **Depende de:** F0-T20, F4-T01, F1-T28
**Leia antes:** `docs/UI-UX.md` (`/` Visão Geral), `docs/FRONTEND.md` §7 (`StatCard`, `ActivityFeed`).

**Passo 1 — Agregador (arquivo: `api/overview/router.py`; ~100 min)**
`GET /api/v1/overview` → por projeto: `{"project", "productions_by_status", "pending_approvals", "spent_month_usd", "budget_pct", "views_28d"}`; global: `quota` (YouTube Data e Analytics usadas/limite), `disk` (uso/cota, estado), `alerts[]` (`budget_alert`, `quota_exhausted`, `disk_alert`, `token_revoked`, `job_dead`). Reaproveite os serviços existentes (orçamento F0-T20, cota F1-T24b, disco F1-T28); **nada de SQL duplicado**.
Teste: projeto com orçamento em 85% → alerta `budget_alert`; conta `revoked` → `token_revoked`.
**Verifique:** `uv run pytest tests/integration/api/test_overview.py -q` → verde.

**Passo 2 — Cartões e lista de projetos (arquivo: `features/overview/OverviewPage.tsx`; ~100 min)**
Rota `/`: `StatCard` de custo do mês, cota, disco; cartão por projeto (cor `--accent` do projeto, aprovações pendentes, link para a Esteira).
**Verifique:** teste: cartão de projeto leva a `/p/<slug>/pipeline`.

**Passo 3 — Alertas e atividade (arquivos: `features/overview/AlertsPanel.tsx`, `ActivityFeed.tsx`; ~80 min)**
Alertas com ícone, texto e ação ("Reconectar YouTube", "Liberar espaço"); `ActivityFeed` alimentado por SSE (jobs concluídos, falhas, publicações). Integra o `FirstVideoChecklist` (F1-T32).
**Verifique:** teste: evento `job.updated` com `dead` adiciona item ao feed.

**Passo 4 — Cota e tempo real (~40 min)**
Invalide o cache da Visão Geral nos eventos `quota.exhausted`, `storage.alert`, `analytics.updated`.
**Verifique:** teste com `EventSource` falso.

**Passo 5 — Fechamento (~20 min)**
Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T08**` · commit: `feat(overview): Visão Geral global com custos, cotas, disco e alertas`. Peça revisão ao `ui-reviewer`.
