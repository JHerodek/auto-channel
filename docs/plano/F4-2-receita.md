# F4, Inteligência (parte 2): painel de receita

> Leia primeiro [README.md](README.md) e [F4-1](F4-1-analytics-e-insights.md). Tarefas: F4-T09 a F4-T14. ADR-017 (`docs/ARQUITETURA.md` §9, "Proposto") e `docs/ARQUITETURA.md` §5.4 (Painel de receita).
> **Regras:** valores do YouTube são **estimativas** revisadas por alguns dias; nunca apresente como definitivos. Nenhum teste chama a API real. Dinheiro em `Decimal`/`Numeric`, nunca `float`. Texto de UI em pt-BR; moeda formatada com `Intl` no fuso/idioma do projeto.

---

### F4-T09 · Spike de receita do YouTube (ação do usuário) + ADR-017
**Tempo:** ~3 h (5 passos) · **Depende de:** F1-T23, F4-T01 · **Executor:** o usuário roda contra o canal **dele no YPP**; o executor prepara o script e registra a decisão
> Sem canal no YPP, esta tarefa **fica bloqueada**: registre "bloqueada: sem canal no YPP" em `docs/adr/0017-receita-youtube.md` (status `Proposto`) e siga para F4-T10 usando só CSV e lançamentos manuais. Credenciais reais **nunca** vão para o repositório nem para o chat.

**Passo 1 — Script de sondagem (arquivo: `backend/scripts/spike_revenue.py`; ~50 min)**
Script **fora da suíte** (não é teste), que recebe o `social_account` do usuário e faz **uma** consulta por conjunto de métricas, imprimindo apenas **o status HTTP e os nomes das colunas devolvidas** (nunca valores financeiros no log do repositório):
```
GET https://youtubeanalytics.googleapis.com/v2/reports
 ids=channel==MINE&startDate=<D-30>&endDate=<D-3>&dimensions=day
 metrics=estimatedRevenue,estimatedAdRevenue,estimatedRedPartnerRevenue,grossRevenue,cpm,playbackBasedCpm,monetizedPlaybacks,adImpressions
```
Roda **por métrica isolada e em grupo** (a API rejeita combinações inválidas com `400 badRequest`), nos modos: canal (`ids=channel==MINE`) e por vídeo (`dimensions=video`). Reuse `get_access_token` (F1-T23).
**Verifique:** `uv run python scripts/spike_revenue.py --help` → mostra uso.

**Passo 2 — Ação do usuário: executar (~30 min)**
O usuário roda `uv run python scripts/spike_revenue.py --account <id>` e cola no chat **apenas** a tabela de saída (métrica → `200`/`400`/`403` + mensagem de erro, sem valores em dinheiro).

**Passo 3 — Interpretar a matriz (~30 min)**
Preencha a tabela de resultado (exemplo do formato esperado):

| Métrica | Canal (dia) | Por vídeo | Observação |
|---|---|---|---|
| `estimatedRevenue` | 200 | 200 | ok |
| `cpm` | 200 | 400 | só no canal |
| `adImpressions` | 403 | 403 | exige escopo/monetização |

Decisão por linha: **usar**, **só no canal** ou **descartar**. Se `estimatedRevenue` falhar nos dois modos, a fonte `youtube_api` é descartada (CSV e manual seguem).
**Verifique:** a tabela tem as 8 métricas × 2 modos.

**Passo 4 — Registrar o ADR (arquivo: `docs/adr/0017-receita-youtube.md`; ~40 min)**
Seções do padrão (Contexto, Decisão, Consequências, Alternativas) + a tabela do passo 3 + data de verificação + link da página oficial. Atualize o status do ADR-017 na tabela da §9 da ARQUITETURA (de "Proposto" para "Aceito" ou "Aceito parcialmente") — **peça ao usuário para confirmar a mudança de decisão** antes de editar a tabela (ponto de parada do README §5, item 3).
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 5 — Fechamento (~10 min)**
Marcar `- [x] **F4-T09**` (ou deixar `- [ ]` com o bloqueio anotado) · commit: `docs(adr): ADR-017 receita do YouTube após spike`. O F4-T10 só implementa as métricas marcadas **usar**.

---

### F4-T10 · `revenue_entries` + coletor diário da API
**Branch:** `feat/f4-t10-revenue-collector` · **Tempo:** ~7 h (6 passos) · **Depende de:** F1-T23, F4-T01 (a validação com conta real fica para a Etapa final)
**Leia antes:** `docs/MODELO-DADOS.md` (`revenue_entries`), `docs/adr/0017-receita-youtube.md`.

**Passo 1 — Modelo e migração (arquivo: `db/models/revenue_entry.py`; ~60 min)**
Campos do modelo de dados; `amount` e `amount_usd` em `Numeric(14, 4)`; `UNIQUE(project_id, source, stream, occurred_on, publication_id)`. **Atenção ao `NULL`:** em SQLite valores nulos são distintos, então `publication_id` nulo (receita do canal) **não** é protegido pelo índice. Use, no serviço, uma chave-sentinela: grave `publication_id` nulo e faça o *upsert* por consulta explícita (`WHERE ... publication_id IS NULL`), com teste. Migração via `/migration`.
**Verifique:** migração ida e volta.

**Passo 2 — *Upsert* idempotente (arquivo: `pipeline/revenue.py`; ~80 min)**
```python
async def upsert_entry(session, e: RevenueEntryIn) -> Literal["inserted", "updated", "unchanged"]: ...
```
Chave natural `(project_id, source, stream, occurred_on, publication_id)`; se existe e os valores mudaram → atualiza (`imported_at = now`); se iguais → `unchanged`. Exemplo: mesma linha duas vezes → `inserted`, depois `unchanged`; valor 12,30 → 12,95 → `updated`.
Testes: os três retornos; `publication_id` nulo respeita a chave; dois projetos com a mesma chave não colidem.
**Verifique:** `uv run pytest tests/integration/pipeline/test_revenue_upsert.py -q` → verde.

**Passo 3 — Janela de regravação D-3..D-0 (arquivo: `pipeline/revenue.py`; ~50 min)**
Função pura `collection_range(now, last_collected: date | None)`: primeira coleta busca até 90 dias (limitado pelo `since` do canal); depois `startDate = hoje − 3 dias` (a receita é revisada, então os últimos 4 dias **são sempre regravados**), `endDate = hoje − 1` (o dia corrente não está fechado). Exemplo: `now=2026-12-10` → `2026-12-07..2026-12-09`.
**Verifique:** testes em tabela (primeira coleta, rotina, `last_collected` antigo preenche o buraco).

**Passo 4 — Cliente de receita (arquivo: `publishers/youtube/revenue.py`; ~110 min)**
Consulta por `dimensions=day` (canal) e por `dimensions=day,video` (por vídeo, **somente se o ADR permitir**), só com as métricas marcadas **usar**; converte `estimatedRevenue` etc. para `Decimal` por string (`Decimal(str(x))`); mapeia `estimatedAdRevenue` → `stream="ads"`, `estimatedRedPartnerRevenue` → `stream="youtube_premium"`; `cpm`, `playbackBasedCpm`, `monetizedPlaybacks`, `adImpressions`, `grossRevenue` vão em `metrics`. Moeda: a API devolve na moeda do canal (`currency` em configuração do projeto; `fx_rate` nulo se for USD).
Erros: **403 / canal fora do YPP** → resultado `NotMonetized` (não é erro). Cassete: JSON de exemplo `{"columnHeaders":[{"name":"day"},{"name":"estimatedRevenue"}],"rows":[["2026-12-07",1.23],["2026-12-08",0.98]]}` → 2 entradas.
**Verifique:** `uv run pytest tests/unit/publishers/youtube/test_revenue.py -q` → verde.

**Passo 5 — Job `revenue.collect` e estado "não monetizado" (arquivo: `pipeline/revenue.py`; ~80 min)**
`@job_handler("revenue.collect")`, diário (agendador), `rate_key` da Analytics, QuotaMeter. Em `NotMonetized`: grava no relatório de estratégia `monetization` do dia `{"monetized": false}` e **não** faz retry nem marca falha. Publica `revenue.updated`.
Teste com Google simulado: 1ª execução insere; 2ª (mesmos dados) `unchanged`; com valor revisado em D-2 → `updated`; resposta 403 → estado "não monetizado", job `succeeded`.
**Verifique:** `uv run pytest tests/integration/pipeline/test_revenue_collect.py -q` → verde.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · revisão do `platform-compliance` · marcar `- [x] **F4-T10**` · commit: `feat(revenue): entradas de receita e coletor diário do YouTube`.

---

### F4-T11 · Importação do CSV do YouTube Studio
**Branch:** `feat/f4-t11-studio-csv` · **Tempo:** ~7 h (6 passos) · **Depende de:** F4-T10
**Leia antes:** exporte um CSV real do Studio (Analytics › Receita › Exportar) **ou** use os exemplos abaixo; **nunca** commite um CSV real: crie fixtures sintéticas.

**Passo 1 — Fixtures sintéticas (arquivos: `backend/tests/fixtures/studio_revenue_ptbr.csv`, `…_en.csv`; ~30 min)**
pt-BR (separador `,` e decimal `.` no export do Studio; confira o arquivo do usuário e ajuste o parser, pois o formato varia):
```
Data,Receita estimada (USD),Receita estimada de anúncios (USD),CPM (USD)
2026-12-07,1.23,1.10,2.40
2026-12-08,0.98,0.90,2.10
```
en:
```
Date,Estimated revenue (USD),Estimated ad revenue (USD),CPM (USD)
2026-12-07,1.23,1.10,2.40
```
Variante com vírgula decimal e `;` (`"1,23"`) para o pt-BR regional.
**Verifique:** os 3 arquivos existem e não contêm dado real.

**Passo 2 — Detecção de cabeçalho e dialeto, função pura (arquivo: `pipeline/revenue_import.py`; ~100 min)**
`detect_dialect(text) -> Dialect(delimiter, decimal, date_format, locale)` com `csv.Sniffer` + heurística (se há `;` ou valores `\d+,\d{2}` → decimal `,`). Mapa de cabeçalhos por idioma: `{"data": "date", "date": "date", "receita estimada": "estimated_revenue", "estimated revenue": "estimated_revenue", "cpm": "cpm", …}` com normalização (minúsculas, sem acento, sem a parte `(USD)`; a **moeda** vem do texto entre parênteses). Cabeçalho desconhecido → coluna ignorada; sem coluna de data ou de receita → `DomainError("import.invalid_csv", …, 422)` listando o que faltou.
Testes: os 3 fixtures; BOM UTF-8; linha de total no fim ("Total") ignorada.
**Verifique:** `uv run pytest tests/unit/pipeline/test_revenue_import_parse.py -q` → verde.

**Passo 3 — Normalização em entradas (arquivo: `pipeline/revenue_import.py`; ~70 min)**
`rows → list[RevenueEntryIn]` com `source="studio_csv"`, `stream="ads"` para a receita de anúncios (e `other` para a diferença receita total − anúncios, se houver), `is_estimated=True`, `currency` da coluna, `amount` em `Decimal` (aceita `"1,23"` e `"1.23"`, e milhares `"1.234,56"`). Se o CSV for **por vídeo** (coluna "Título do vídeo"/"Video title"), liga à `publications` pelo título ou ID (coluna "ID do vídeo"/"Video ID"); sem correspondência → entrada do canal com nota "vídeo não encontrado: <título>".
Exemplo: `"1.234,56"` → `Decimal("1234.56")`.
**Verifique:** testes em tabela de números.

**Passo 4 — Dedupe contra a API (arquivo: `pipeline/revenue_import.py`; ~60 min)**
Regra: CSV e API não se somam. Se já existe entrada `youtube_api` para o mesmo (dia, stream, vídeo), a do CSV **não** é gravada como duplicata: grava com `source="studio_csv"` mas o painel (T13) usa **uma fonte por dia/stream**, com prioridade `manual` > `studio_csv` > `youtube_api` (o Studio é a fonte oficial). Documente a prioridade em `revenue_sources.py` (`pick_effective(entries)`, função pura) com teste: dia com API 1,20 e CSV 1,23 → efetiva 1,23.
**Verifique:** `uv run pytest tests/unit/pipeline/test_revenue_priority.py -q` → verde.

**Passo 5 — Endpoint de importação (arquivo: `api/revenue/imports.py`; ~70 min)**
`POST /projects/{project_id}/revenue/imports` (multipart, até 5 MB, só `.csv`, tipo MIME conferido): **prévia** (`?dry_run=true`) devolve `{"rows": n, "inserted": a, "updated": b, "unchanged": c, "ignored_columns": [...], "warnings": [...]}`; sem `dry_run`, grava e audita (`revenue.import`). Reimportar o mesmo arquivo → tudo `unchanged`.
**Verifique:** teste de API: importar 2×o mesmo fixture → 2ª vez `inserted=0, unchanged=2`; arquivo de 6 MB → 413; `.exe` → 422.

**Passo 6 — Fechamento (~15 min)**
Gate do backend · `# TODO(F4-T14)` · marcar `- [x] **F4-T11**` · commit: `feat(revenue): importação do CSV do YouTube Studio com prévia e dedupe`.

---

### F4-T12 · Lançamentos manuais e conversão de moeda
**Branch:** `feat/f4-t12-manual-entries` · **Tempo:** ~6 h (5 passos) · **Depende de:** F4-T10, F4-T07
**Leia antes:** `docs/MODELO-DADOS.md` (`revenue_entries`, `monetization_links`).

**Passo 1 — Conversão com taxa do usuário, função pura (arquivo: `pipeline/fx.py`; ~40 min)**
```python
def to_usd(amount: Decimal, currency: str, fx_rate: Decimal | None) -> Decimal:
    """fx_rate = quanto vale 1 USD na moeda (ex.: BRL 5,00 por USD). USD não exige taxa."""
```
Exemplo: `to_usd(Decimal("50.00"), "BRL", Decimal("5.00")) == Decimal("10.00")`; `to_usd(Decimal("10"), "EUR", None)` → `DomainError("fx.rate_required")`. Arredonda para 4 casas (`ROUND_HALF_EVEN`). **Sem consulta a serviços de câmbio** (taxa informada pelo usuário; orçamento zero).
**Verifique:** `uv run pytest tests/unit/pipeline/test_fx.py -q` → verde.

**Passo 2 — API de lançamentos (arquivo: `api/revenue/router.py`; ~90 min)**
`POST/GET/PATCH/DELETE /projects/{project_id}/revenue/entries`: corpo `{"stream": "affiliate", "occurred_on": "2026-12-05", "amount": "250.00", "currency": "BRL", "fx_rate": "5.00", "monetization_link_id": "…", "publication_id": null, "note": "Hotmart, 5 vendas"}` → grava `source="manual"`, `is_estimated=false`, `amount_usd` calculado. Streams aceitos: `affiliate`, `sponsorship`, `digital_product`, `memberships`, `other`. Validações: data não futura; `amount > 0`; `monetization_link_id` do mesmo projeto (isolamento); só lançamentos `manual` são editáveis/apagáveis (os importados não). Auditoria.
Testes: o exemplo (→ `amount_usd = 50.00`); link de outro projeto → 404; editar entrada `studio_csv` → 409.
**Verifique:** `uv run pytest tests/integration/api/test_revenue_entries.py -q` → verde.

**Passo 3 — Taxa padrão por projeto (arquivo: `settings/registry.py`; ~30 min)**
Namespace `revenue` (global e projeto): `display_currency: Literal["USD","BRL"] = "USD"`, `default_fx_rate: Decimal | None`. A UI pré-preenche a taxa.
**Verifique:** teste do registro e do resolvedor.

**Passo 4 — Formulário (arquivo: `features/revenue/ManualEntryDialog.tsx`; ~100 min)**
Diálogo com `react-hook-form` + `zod`: fonte, data, valor, moeda, taxa (mostra o equivalente em USD ao vivo), link de afiliado (lista de `monetization_links`) e vídeo opcional. Erros do `problem+json` por campo.
**Verifique:** teste: BRL 50 com taxa 5 mostra "≈ US$ 10,00"; sem taxa, mensagem de erro e botão desabilitado.

**Passo 5 — Fechamento (~15 min)**
Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T12**` · commit: `feat(revenue): lançamentos manuais com conversão de moeda pela taxa do usuário`.

---

### F4-T13 · Painel de Receita
**Branch:** `feat/f4-t13-revenue-dashboard` · **Tempo:** ~7 h (6 passos) · **Depende de:** F4-T10, F4-T12, F4-T08
**Leia antes:** `docs/MODELO-DADOS.md` (RPM e margem não são armazenados: calculados com `analytics_snapshots` e `usage_records`), `docs/UI-UX.md` (`/p/:slug/revenue`), `docs/FRONTEND.md` §7.

**Passo 1 — Agregações, funções puras (arquivo: `pipeline/revenue_metrics.py`; ~110 min)**
```python
def rpm(revenue_usd: Decimal, views: int) -> Decimal | None:   # receita por mil visualizações
def margin(revenue_usd: Decimal, cost_usd: Decimal) -> Decimal
def revenue_per_video(entries, publications) -> list[...]
```
Exemplos: receita 12,40 e 8.000 views → RPM `1,55`; 0 views → `None`; receita 12,40 e custo 3,10 → margem `9,30` (margem% `75,0`). Receita **efetiva** do dia/stream/vídeo vem de `pick_effective` (F4-T11) — nunca soma fontes duplicadas. Custo = soma de `usage_records` (`cost_usd`) do período (F0-T20). Séries por fonte (`youtube_api`, `studio_csv`, `manual`) e por `stream`.
Testes: os exemplos; dois streams somam; dia só com API + dia com CSV → usa a prioridade.
**Verifique:** `uv run pytest tests/unit/pipeline/test_revenue_metrics.py -q` → verde.

**Passo 2 — API (arquivo: `api/revenue/router.py`; ~70 min)**
`GET /projects/{project_id}/revenue/summary?from=&to=` → `{"revenue_usd", "rpm", "cpm_avg", "cost_usd", "margin_usd", "margin_pct", "estimated_share_pct", "monetized": true|false}` (`estimated_share_pct` = fatia da receita que ainda é estimativa), `…/revenue/series?group=stream|source`, `…/revenue/by-video`. Todos filtrados por projeto.
**Verifique:** teste de API com fixture de 3 fontes.

**Passo 3 — Cartões e série (arquivos: `features/revenue/RevenuePage.tsx`, `RevenueChart.tsx`; ~110 min)**
Rota `/p/:slug/revenue`: `StatCard` (receita do mês, RPM, CPM, receita por vídeo, margem), `BarChart` empilhado por fonte com `--chart-1…5` e **legenda em texto**, selo "estimativa" nos valores do YouTube (`aria-label` incluso), botões **Importar CSV** (F4-T11) e **Novo lançamento** (F4-T12). Estado "canal não monetizado": mensagem + links para CSV/manual.
**Verifique:** teste: `monetized=false` mostra o aviso e esconde o RPM; `jest-axe` limpo.

**Passo 4 — Receita × custo (arquivo: `features/revenue/MarginChart.tsx`; ~70 min)**
Linhas de receita e custo por mês e a margem em destaque (verde/vermelho **com sinal e texto**). Moeda de exibição conforme o namespace `revenue` (conversão só para **exibir**, usando a taxa configurada).
**Verifique:** teste: margem negativa exibe "−" e a classe de `--danger`.

**Passo 5 — Tabela por vídeo e consolidada (arquivos: `features/revenue/ByVideoTable.tsx`, `features/overview/OverviewPage.tsx`; ~80 min)**
`DataTable` por vídeo (receita, views, RPM). Na Visão Geral (F4-T08) acrescente o cartão "Receita do mês" consolidado entre projetos (soma em USD) e a margem.
**Verifique:** teste: soma de 2 projetos (10 + 5,50 USD) → "US$ 15,50".

**Passo 6 — Fechamento (~20 min)**
Gates · `# TODO(F4-T14)` · marcar `- [x] **F4-T13**` · commit: `feat(revenue): painel de receita com RPM, margem e receita por vídeo`. Peça revisão ao `ui-reviewer` e ao `platform-compliance` (rotulagem de estimativas).

---

### F4-T14 · Manual: analytics, estratégia e receita
**Branch:** `feat/f4-t14-manual-analytics-revenue` · **Tempo:** ~4 h (4 passos) · **Depende de:** F4-T13, F0-T27
**Leia antes:** os capítulos de `docs/manual/` existentes (tom e formato) e `grep -rn "TODO(F4-T14)" frontend backend`.

**Passo 1 — Capítulos (arquivos: `docs/manual/analytics.md`, `estrategia.md`, `receita.md`; ~140 min)**
Front matter (`id`, `title`, `route`, `order`) em pt-BR, linguagem de usuário, cada um com **o que é, passo a passo, o que pode dar errado**:
- `analytics` (`/p/:slug/analytics`): por que os dados chegam ~2 dias depois, o que significam D+1/D+7/D+28, como ler a curva de retenção e **aplicar um insight ao prompt** (e desfazer);
- `estrategia` (`/p/:slug/strategy`): palavras-chave (custo de cota da fonte YouTube), horários (por que no começo usa os do nicho), ganchos, **estágio do YPP** (limites e data de verificação; a API estima, o Studio é a fonte oficial), links de afiliado **com aviso obrigatório**;
- `receita` (`/p/:slug/revenue`): as 3 fontes, **por que os valores do YouTube são estimativas** e mudam por alguns dias, como exportar e importar o CSV do Studio (passo a passo no Studio), lançamentos manuais e taxa de câmbio informada por você, como ler RPM e margem, o que fazer se o canal não é monetizado.
Remova de `MANUAL_EXEMPT` (em `scripts/check_docs.py`) as rotas que passaram a ter capítulo (peça ao dono do script, não edite se outro agente estiver alterando).
**Verifique:** `python scripts/check_docs.py` → `documentação consistente`.

**Passo 2 — Capturas nos dois temas (arquivos: `docs/manual/img/*.png`; ~60 min)**
Com o app de pé e dados sintéticos, capture com o Playwright as telas Analytics, Retenção, Estratégia e Receita em claro e escuro (`analytics-claro.png`, `analytics-escuro.png` …). Nenhum valor real de receita nem dado pessoal visível.
**Verifique:** os links de imagem resolvem (`check_docs.py`).

**Passo 3 — Ajuda contextual (~30 min)**
Estenda o teste do `?`/`F1` com as 3 rotas novas (cada rota abre o capítulo certo).
**Verifique:** `pnpm test` → verde.

**Passo 4 — Fechamento (~15 min)**
`grep -rn "TODO(F4-T14)"` → **nenhum resultado** · `python scripts/check_docs.py` · marcar `- [x] **F4-T14**` · commit: `docs(manual): analytics, estratégia e receita`.
