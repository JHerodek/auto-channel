# F4, Inteligência (parte 3): fechamento da validação

> Leia primeiro [README.md](README.md), [F4-1](F4-1-analytics-e-insights.md) e [F4-2](F4-2-receita.md). Tarefas: F4-T15 a F4-T21.
> **Origem:** 8 revisões independentes da F4 (código, segurança, conformidade e UI) geraram uma lista de correções. Os itens P0, P1 e P2 corrigíveis já entraram nos PRs #96, #98 e #100. Estas tarefas fecham o que sobrou: a verificação que nunca rodou (faltava o FFmpeg fixado), o diagnóstico do CI e as pendências de código.
> **Regras:** nenhum teste chama API real ou paga. Dinheiro em `Decimal` no backend e string ou BigInt no frontend, nunca `float`. Texto de UI em pt-BR, com chaves novas **anexadas no fim** de `frontend/src/locales/pt-BR.json` (evita conflito entre PRs paralelos). Mudou a API? Regenere o contrato com `cd frontend && pnpm gen:api` no mesmo PR.
> **Não é desta fase:** limites do YPP, política de dados da API, escopos OAuth, divulgação de afiliado e moeda real do canal. Tudo isso depende de conferência online ou de decisão do usuário e fica em "Ações do usuário na Fase 4" no plano. Não altere `YppThresholds` nem invente campo da API do YouTube.
> **Armadilhas já vividas:** (1) depois de mesclar a `main` numa branch, rode `uv run alembic heads` (deve haver **uma** cabeça) e `uv run mypy src`: o merge de texto passou sem erro e deixou duas cabeças do Alembic e um conflito semântico em `publishers/youtube/tokens.py`. (2) Worktrees de subagentes podem partir de um commit antigo e um hook bloqueia `git reset --hard`; use `git merge --ff-only <branch>` num worktree limpo.

---

### F4-T15 · Verificação completa com FFmpeg, e2e dos fluxos novos e diagnóstico do CI
**Branch:** `test/f4-t15-verificacao-completa` · **Tempo:** ~5 h (5 passos) · **Depende de:** F4-T14, F2-T09
**Leia antes:** `docs/plano/README.md` §3 (comandos) e `.github/workflows/ci.yml`.

**Passo 1 — FFmpeg fixado (~15 min)**
`./scripts/fetch-ffmpeg` instala a versão de `ffmpeg.lock` em `tools/ffmpeg/bin`.
**Verifique:** `tools/ffmpeg/bin/ffmpeg -version` mostra a versão do `ffmpeg.lock`.

**Passo 2 — Suíte completa do backend (~40 min, quase tudo de espera)**
Em `backend/`, em segundo plano e com a saída num arquivo (leva ~10 min): `uv sync`, `uv run pytest --cov=autochannel --cov-fail-under=80`, depois `uv run ruff check . && uv run ruff format --check . && uv run mypy src` e `uv run alembic heads`.
No ambiente anterior, 6 testes falhavam só por FFmpeg ausente (`tests/unit/render/test_profile.py`, `tests/integration/api/test_render_transitions.py` e `test_scenes.py::test_uploaded_mp4_becomes_the_scene_clip`); com o FFmpeg devem passar. `tests/integration/pipeline` e `tests/integration/render` nunca rodaram completos.
**Verifique:** tudo verde, cobertura ≥ 80%, e `alembic heads` mostra **uma** cabeça (`e5a9c3b7d1f2`). Falha real vira correção com teste que falhava antes; nunca desabilite nem pule teste.

**Passo 3 — Frontend completo (~30 min)**
Em `frontend/`: `pnpm install`, `pnpm typecheck`, `pnpm lint`, `pnpm test` e `pnpm e2e` (Playwright, temas claro e escuro).
**Verifique:** tudo verde. Anote o total de testes.

**Passo 4 — e2e dos fluxos novos (arquivo: `frontend/e2e/f4-receita-estrategia.spec.ts`; ~120 min)**
Siga o padrão de `frontend/e2e/happy-path.spec.ts`, com dados sintéticos e sem rede real:
- Receita: abrir `/p/:slug/revenue`, **Importar CSV**, escolher um CSV pequeno, ver a prévia (novas, atualizadas, sem mudança), **Confirmar importação** e ver o cartão de receita mudar;
- Estratégia: abrir `/p/:slug/strategy` e navegar pelas 4 abas (Palavras-chave, Horários, Ganchos e CTAs, Monetização), cada uma com o `aria-current` certo.
Rode nos dois temas.
**Verifique:** `pnpm e2e frontend/e2e/f4-receita-estrategia.spec.ts` → verde nos dois temas.

**Passo 5 — Diagnóstico do CI (~60 min)**
Nos PRs #96, #98 e #100 os 4 jobs do CI falharam em ~2 s **sem log** (o download devolve 404), e a `main` também (execuções `CI` 237, 243 e 247; a 231, de 13:39 UTC, foi a última verde). Com acesso ao GitHub, abra a aba Actions e veja o motivo (runner indisponível, faturamento, cota do Actions ou o próprio `ci.yml`).
Se for infraestrutura, **escreva no relatório o que o usuário precisa fazer**; não altere o workflow para esconder a falha. Se for o `ci.yml`, corrija com o motivo no commit.
**Verifique:** um `CI` verde na `main`, ou o relatório com a causa e a ação do usuário.

Fechamento: commit `test(f4): verificação completa com FFmpeg e e2e de receita e estratégia`. Marque `- [x] **F4-T15**`.

---

### F4-T16 · Editar link de afiliado e ações nos estados vazios
**Branch:** `feat/f4-t16-links-e-vazios` · **Tempo:** ~3 h (3 passos) · **Depende de:** F4-T14
**Leia antes:** `docs/UI-UX.md` §4.8, `frontend/src/features/strategy/MonetizationTab.tsx` e `docs/plano/F4-1-analytics-e-insights.md` (T07).

**Passo 1 — Editar link (arquivo: `frontend/src/features/strategy/MonetizationTab.tsx`; ~90 min)**
Hoje a lista só tem criar, ativar/desativar e excluir. Acrescente **Editar** (nome, URL, rede, tags, aviso de divulgação), reaproveitando o formulário de criação e o `PATCH` que já existe no backend (`/api/v1/projects/{project_id}/monetization/links/{link_id}`; confira o caminho em `frontend/src/api/schema.d.ts`). URL só `https://`. Erro do servidor em `role="alert"`. Toast de sucesso. Invalide a consulta do relatório.
Testes (`MonetizationTab.test.tsx`): editar e salvar envia `PATCH` com os campos; URL `http://` mostra erro; falha do servidor mostra a causa.
**Verifique:** `pnpm test src/features/strategy/MonetizationTab.test.tsx` → verde.

**Passo 2 — Ações nos estados vazios (arquivos: `features/analytics/InsightsPanel.tsx`, `features/strategy/KeywordsTab.tsx`; ~60 min)**
Estado vazio com texto e **no máximo uma ação**: Insights vazio leva a "Ver a Analytics do vídeo" (ou explica quando os insights chegam, após o D+7); Palavras-chave vazio tem o botão "Buscar palavras-chave" que dispara a mesma ação do cabeçalho. Use `EmptyState`.
Testes: o botão aparece e dispara a ação.
**Verifique:** `pnpm test src/features/analytics src/features/strategy` → verde.

**Passo 3 — Manual e fechamento (~30 min)**
Atualize `docs/manual/estrategia.md` (editar link e o que cada estado vazio faz). `pnpm lint && pnpm typecheck && python scripts/check_docs.py`. Commit: `feat(strategy): editar link de afiliado e ações nos estados vazios`. Marque `- [x] **F4-T16**`.

---

### F4-T17 · Heatmap por produção e `rate_key` e fuso da receita
**Branch:** `fix/f4-t17-heatmap-e-receita` · **Tempo:** ~4 h (3 passos) · **Depende de:** F4-T14
**Leia antes:** `backend/src/autochannel/domain/timezones.py` (`safe_zone`, `local_date`), `youtube_analytics_rate_key` em `publishers/youtube/analytics.py`.

**Passo 1 — Heatmap sem contar a mesma produção duas vezes (arquivo: `backend/src/autochannel/api/strategy/router.py`; ~90 min)**
O heatmap e a sugestão de horários contam uma linha por publicação: uma produção publicada em duas contas entra duas vezes. Agrupe por `production_id` (média por produção) **antes** de agregar por dia e hora, como já foi feito em `pipeline/strategy/hooks.py`.
Teste: uma produção em duas contas pesa **uma vez** na matriz.
**Verifique:** `uv run pytest tests/integration/api -k posting_times -q` → verde.

**Passo 2 — `rate_key` do Analytics na receita (arquivos: `pipeline/revenue.py`, `api/revenue/router.py`; ~90 min)**
A coleta de receita ainda usa a chave global `youtube_analytics:default`. Use `youtube_analytics_rate_key(account_id)`, como já faz a coleta de analytics, com o mesmo fallback.
Teste: o job de receita sai com a chave da conta; sem conta, com a `default`.
**Verifique:** `uv run pytest tests/integration/pipeline -k revenue -q` → verde.

**Passo 3 — Fuso do projeto na receita (~60 min)**
`api/revenue/*` e `pipeline/revenue.py` calculam "hoje" em UTC. Use `local_date`/`safe_zone` com o `timezone` do projeto (a janela D-3..D-0 e os períodos do painel).
Teste: às 01:00 UTC de 29/12, o projeto em `America/Sao_Paulo` está no dia 28.
**Verifique:** `uv run ruff check . && uv run mypy src && uv run pytest -q tests/unit tests/integration/api -k revenue` → verde. Commit: `fix(f4): heatmap por produção e rate_key e fuso da receita`. Marque `- [x] **F4-T17**`.

---

### F4-T18 · Gasto do mês em decimal e título do vídeo na retenção
**Branch:** `fix/f4-t18-overview-e-retencao` · **Tempo:** ~3 h (3 passos) · **Depende de:** F4-T14
**Leia antes:** `backend/src/autochannel/api/overview/router.py`, `frontend/src/features/overview/OverviewPage.tsx` e `frontend/src/features/revenue/money.ts`.

**Passo 1 — `spent_month_usd` como string decimal (arquivos: `api/overview/router.py`, `OverviewPage.tsx`; ~80 min)**
O contrato devolve `spent_month_usd: number` (float), enquanto `revenue_month_usd` é string. Devolva string decimal (4 casas) no backend e some no frontend sem `float`, com o helper de `features/revenue/money.ts` (BigInt ou centavos).
Testes: a soma de `0.1` e `0.2` dá `0,30`; o backend serializa string.
**Verifique:** `uv run pytest tests/integration/api -k overview -q` e `pnpm test src/features/overview` → verdes.

**Passo 2 — Título do vídeo na curva de retenção (arquivos: `api/analytics/router.py` `PublicationRow`, `features/analytics/AnalyticsPage.tsx`; ~60 min)**
O cabeçalho do gráfico mostra o `external_id`. Inclua o **título** da produção em `PublicationRow` e mostre-o (com o `external_id` só como apoio).
Testes: o schema traz `title`; o cabeçalho mostra o título.
**Verifique:** `pnpm test src/features/analytics` → verde.

**Passo 3 — Contrato e fechamento (~30 min)**
`cd frontend && pnpm gen:api` (o contrato mudou). `pnpm typecheck && pnpm lint`, `uv run ruff check . && uv run mypy src`. Commit: `fix(f4): gasto do mês em decimal e título do vídeo na retenção`. Marque `- [x] **F4-T18**`.

---

### F4-T19 · Moeda de exibição e taxa padrão da receita
**Branch:** `feat/f4-t19-moeda-de-exibicao` · **Tempo:** ~5 h (4 passos) · **Depende de:** F4-T14
**Leia antes:** `RevenueSettings` em `backend/src/autochannel/settings/schemas.py` (**já existe**: `display_currency` e `default_fx_rate`), `GET /api/v1/projects/{project_id}/settings/{namespace}` (confira o parâmetro de leitura resolvida em `schema.d.ts`) e `frontend/src/features/revenue/money.ts` (formatadores já parametrizados por moeda).
> O backend já tem o namespace `revenue`. Falta **ligar o frontend**: o painel mostra sempre USD e a taxa do formulário não é pré-preenchida.

**Passo 1 — Ler as configurações (arquivo: `frontend/src/features/revenue/useRevenueSettings.ts`; ~60 min)**
Hook com o cliente tipado que lê o namespace `revenue` do projeto (valor resolvido: projeto sobre global sobre padrão) e devolve `{ displayCurrency, defaultFxRate }`, com `USD` e `null` como padrão enquanto carrega ou em erro.
Teste: sem configuração devolve USD e `null`; com BRL e `5,2` devolve os valores.
**Verifique:** `pnpm test src/features/revenue/useRevenueSettings.test.ts` → verde.

**Passo 2 — Painel na moeda de exibição (arquivos: `RevenuePage.tsx`, `RevenueChart.tsx`, `MarginChart.tsx`, `ByVideoTable.tsx`; ~120 min)**
Os valores chegam em USD do backend. Com `display_currency = BRL` e `default_fx_rate`, converta **para exibição** com `Decimal` (BigInt, sem `float`) e mostre a moeda e a taxa usada ("convertido a R$ 5,2000 por US$ 1"). Sem taxa, mostre USD e um aviso para informá-la em Configurações. Tooltip e tabela `sr-only` seguem a moeda.
Testes: BRL com taxa converte e mostra o aviso da taxa; BRL sem taxa mostra USD com o aviso; USD não muda.
**Verifique:** `pnpm test src/features/revenue` → verde.

**Passo 3 — Taxa pré-preenchida (arquivo: `ManualEntryDialog.tsx`; ~60 min)**
Moeda do lançamento diferente de USD pré-preenche o campo da taxa com `default_fx_rate` (o usuário pode trocar). Remova o `USD_FORMAT` duplicado e use o formatador de `money.ts`.
Teste: BRL abre com a taxa preenchida; trocar a taxa envia a nova.
**Verifique:** `pnpm test src/features/revenue/ManualEntryDialog.test.tsx` → verde.

**Passo 4 — Manual e fechamento (~40 min)**
`docs/manual/receita.md`: como configurar a moeda e a taxa, e que a taxa é informada pelo usuário (sem consulta a câmbio). `pnpm typecheck && pnpm lint && python scripts/check_docs.py`. Commit: `feat(revenue): painel na moeda de exibição e taxa padrão no lançamento`. Marque `- [x] **F4-T19**`.

---

### F4-T20 · Fechamento da Fase 4
**Branch:** `docs/f4-t20-fechamento` · **Tempo:** ~2 h (4 passos) · **Depende de:** F4-T15, F4-T16, F4-T17, F4-T18, F4-T19

**Passo 1 — Conferir o que ficou do usuário (~40 min)**
Abra "Ações do usuário na Fase 4" em `docs/PLANO-DESENVOLVIMENTO.md` e confirme que **tudo** isto está lá e que nada virou código especulativo: limites do YPP (incluindo o nível antecipado) e a troca de `YPP_VERIFIED_ON` ("pendente"); política de dados e job de expiração de 30 dias; cota do Analytics; escopos OAuth mínimos; divulgação de afiliado e promoção paga; moeda real do canal e o spike F4-T09; decisões de produto (publicações `private_unaudited`, CSV sem ID de vídeo com várias linhas na mesma data, linha "Total" em qualquer coluna e links só `https`).
**Verifique:** cada item tem uma linha na seção; `grep -rn "TODO(F4" backend frontend` só lista `TODO(F4-T09)` ou `TODO(F4-T01)` ligados a itens do usuário.

**Passo 2 — Atualizar o plano (~30 min)**
Atualize o bloco "O que falta fazer na F4" (o que fechou nas T15 a T19 e o que continua do usuário). Marque `- [x]` nas tarefas concluídas.
**Verifique:** `python scripts/check_docs.py` → `documentação consistente`.

**Passo 3 — Manual (~30 min)**
Confira que os capítulos `analytics`, `estrategia` e `receita` não têm mais "Limitação atual" que as T16 a T19 resolveram.
**Verifique:** `grep -n "Limitações atuais" docs/manual/{analytics,estrategia,receita}.md` só lista o que ainda é verdade.

**Passo 4 — Relatório final (~20 min)**
Entregue no chat: o que passou, o que falhou, o que foi corrigido, o CI (verde ou causa e ação do usuário) e a lista do que continua do usuário. Commit: `docs(plano): fechamento da Fase 4`. Marque `- [x] **F4-T20**`.

---

### F4-T21 · Acabamentos de navegação e configuração (opcional, P2)
**Branch:** `feat/f4-t21-acabamentos` · **Tempo:** ~1,5 d (4 passos) · **Depende de:** F4-T19
**Origem:** são limitações que os capítulos do manual (`analytics`, `estrategia` e `receita`) já listam em "Limitações atuais". Não bloqueiam o fechamento da F4 (a T20 não depende desta).
**Leia antes:** `docs/UI-UX.md` §3 (menu lateral), `frontend/src/app/` (layout e menu), `frontend/src/features/settings/` e `frontend/src/features/revenue/ManualEntryDialog.tsx`.

**Passo 1 — Menu lateral (arquivos: `frontend/src/app/`, `frontend/src/locales/pt-BR.json`; ~90 min)**
Hoje Analytics, Estratégia e Receita só abrem pelo endereço (`/p/:slug/analytics`, `/p/:slug/strategy`, `/p/:slug/revenue`) ou por links da Visão Geral. Acrescente os três itens ao menu do projeto, na ordem do `docs/UI-UX.md`, com `aria-current` na rota ativa e ícone decorativo (`aria-hidden`).
Testes: os três links aparecem com o projeto selecionado e levam à rota certa; o item ativo é marcado.
**Verifique:** `pnpm test src/app` → verde.

**Passo 2 — Configurações da receita (arquivo: `frontend/src/features/settings/`; ~120 min)**
O namespace `revenue` (`display_currency` e `default_fx_rate`) existe no backend e o painel já o lê (F4-T19), mas não há onde editá-lo na interface. Crie a seção "Receita" nas configurações do projeto: moeda (USD ou BRL) e taxa (quantas unidades da moeda valem 1 USD, informada pelo usuário, sem consulta a câmbio), com `PUT /api/v1/projects/{project_id}/settings/revenue`, validação de taxa positiva com até 4 casas e erro por campo.
Testes: salvar envia os campos; taxa inválida mostra o erro e não chama o servidor; o painel de Receita reflete a moeda depois de salvar (invalidação).
**Verifique:** `pnpm test src/features/settings src/features/revenue` → verde.

**Passo 3 — Editar e apagar lançamento manual (arquivos: `frontend/src/features/revenue/`; backend em `api/revenue/` se faltar rota; ~150 min)**
A interface só cria lançamentos. Confira em `schema.d.ts` as rotas de edição e exclusão (`/revenue/entries/{entry_id}`); lançamentos importados (API e CSV do Studio) continuam não editáveis (409 do backend). Liste os lançamentos manuais do período (rota paginada por cursor) com **Editar** e **Excluir** (com confirmação), e reutilize o formulário de criação para editar.
Testes: editar envia `PATCH` com os campos; excluir pede confirmação e envia `DELETE`; importados não mostram as ações.
**Verifique:** `pnpm test src/features/revenue` → verde.

**Passo 4 — Manual e fechamento (~40 min)**
Remova de `docs/manual/{analytics,estrategia,receita}.md` as limitações resolvidas ("fora do menu lateral", "moeda e taxa sem tela própria" e "lançamento não se edita"). `pnpm typecheck && pnpm lint && python scripts/check_docs.py`. Commit: `feat(f4): menu lateral, configurações da receita e edição de lançamentos`. Marque `- [x] **F4-T21**`.
