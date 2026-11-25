# Prompt para continuar e encerrar o trabalho da revisão da Fase 3

Cole o texto abaixo em uma sessão nova do Claude Code, neste repositório (`JHerodek/auto-channel`).

````text
Você vai continuar e ENCERRAR o trabalho de correção da auditoria da Fase 3 do Auto-Channel. Leia CLAUDE.md e .claude/rules/*.md antes de tudo. Responda ao usuário em português do Brasil.

## Situação (25/11/2026)

- Branch de trabalho: `claude/beautiful-dijkstra-6cbw68`, que deve partir da `main` atual (reinicie-a a partir da `main` se o PR que a carregava já tiver sido mesclado). Os PRs #90, #91 e #99 já foram mesclados na `main`.
- O **PR #99** (cor dos segmentos, crossfade de áudio, Pixabay conferido e cache de 24 h, lista de transições vinda do servidor, e2e do editor, imagens do manual) foi **mesclado em 25/11/2026 com o CI vermelho por queda do GitHub Actions**, não por código.
- O **CI do GitHub Actions caiu no repositório inteiro** em 25/11/2026 (jobs morrem em 2 a 4 s, sem passos nem logs, até na `main`). Não era problema de código. Verifique se voltou.
- Validação local do conteúdo do #99, feita antes do último merge da `main` nele (a suíte completa do backend não foi repetida depois): backend 2188 testes (cobertura 86,21%), frontend 682 testes (ramos 80,55%), Playwright 12 passaram nos dois temas.
- A lista do que falta está em `docs/PLANO-DESENVOLVIMENTO.md`, na Etapa final, subseção "Pendências da revisão da Fase 3".

## O que fazer, nesta ordem

1. **CI da `main`.** Veja se o GitHub Actions voltou (`mcp__github__actions_list` com `list_workflow_runs`; jobs que morrem em 2 a 4 s, sem logs, indicam o problema do runner/conta). Se voltou, reexecute o CI da `main` e confirme os 4 jobs verdes (backend, frontend, desktop, docs). Se falhar por código, leia o log e corrija. Nunca pule nem desligue teste para ficar verde. Se não voltou, avise o usuário (Settings → Billing, githubstatus.com) e siga para o passo 2 usando só os gates locais.
2. **Trabalho parcial não revisado.** Três agentes foram interrompidos no meio. O que eles tinham está em `docs/plano/handoff-f3/*.patch` (contra a ponta de `claude/beautiful-dijkstra-6cbw68` no commit `bb9d05f`). Trate como RASCUNHO NÃO REVISADO: leia cada patch inteiro antes de aplicar (`git apply --3way --check` primeiro), não confie nos testes que vierem nele, e rode os gates. Conteúdo aproximado:
   - `editor-rebase-juncoes.patch`: autosave por inatividade (`domain/timeline_drafts.py`, `api/timeline.py`), mensagem ao mover clipe com transição (`domain/timeline_ops.py`) e testes.
   - `stock-youtube-comfyui.patch`: download de Pexels/Pixabay com erros tratados (`providers/stock/download.py`, `pexels.py`, `pixabay.py`) e paginação da anti-duplicata do YouTube (`publishers/youtube/comments.py`, `pipeline/engagement.py`), com testes.
   - `cenas-comentarios-historico.patch`: `scene_id` no contrato do roteiro (`api/scripts/router.py`, `ScenesTab`), restaurar versão do editor no `HistoryTab` e começo de `api/engagement/router.py`. Inclui `frontend/openapi.json` e `schema.d.ts`: regenere com `pnpm gen:api` em vez de confiar no patch.
   Se algum patch não aplicar limpo ou parecer errado, refaça o item do zero, em vez de remendar.
3. **Itens de código restantes** (lista completa na Etapa final do plano): para cada um, confirme no código se ainda existe, escreva o teste de regressão que falhe antes da correção, corrija, e commite pequeno (Conventional Commits). Sem decisão do usuário, NÃO faça: curva do crossfade (hoje `tri`), conversão de gamute, prioridade `preferred` do `AutoRules`.
4. **Atualize o plano:** ao concluir um item, remova-o da subseção "Pendências da revisão da Fase 3" (Etapa final) e rode `python scripts/check_docs.py`.
5. **Valide tudo** (comandos abaixo) e abra um PR novo para o que sobrar, descrevendo o que foi testado e o que não foi.

## Regras do projeto (resumo)

- Não chame APIs reais nem pagas em testes (use fakes ou cassetes). Não publique de verdade em rede social. Nenhum segredo em código, docs, testes ou commits.
- Toda tabela de domínio tem `project_id`; toda consulta é filtrada por projeto. Chamada a provedor externo só dentro de job e via limitador.
- Textos de UI em pt-BR via `frontend/src/locales/pt-BR.json`; tokens CSS, sem cores hardcoded; dados do servidor pelo cliente tipado (TanStack Query), sem `fetch` solto.
- Mudou algo visível? Atualize o capítulo do manual em `docs/manual/`. Mudou contrato de API? Rode `pnpm gen:api` em `frontend/` e commite `openapi.json` e `schema.d.ts`.
- Conventional Commits; um commit pequeno por correção; teste de regressão por bug.

## Gates (rode exatamente estes; o CI roda os mesmos)

```bash
# Backend (em backend/), com o FFmpeg fixado
export FFMPEG_PATH=<repo>/tools/ffmpeg/bin/ffmpeg FFPROBE_PATH=<repo>/tools/ffmpeg/bin/ffprobe
uv run ruff check . && uv run ruff format --check . && uv run mypy   # mypy SEM caminho: inclui os testes
uv run pytest --cov=autochannel --cov-fail-under=80                  # ~13 min

# Frontend (em frontend/)
pnpm install --frozen-lockfile && pnpm gen:api && pnpm lint && pnpm typecheck && pnpm test:coverage
pnpm exec playwright test --trace off --timeout=180000               # e2e, claro e escuro

python scripts/check_docs.py
```

Armadilhas já encontradas:
- `mypy src` NÃO basta: o CI roda `mypy` sem caminho e pega erros em testes.
- O FFmpeg fixado não vem instalado: rode `./scripts/fetch-ffmpeg` (precisa de rede). Sem `FFPROBE_PATH` os testes de mídia falham com "FFmpeg não encontrado".
- Playwright exige as portas 5173 e 8000 livres. Cheque com `curl --noproxy '*' http://127.0.0.1:5173/` (o comando `ss` pode não existir) e com `lsof -nP -iTCP:5173 -sTCP:LISTEN`. Um `vite` órfão de uma sessão anterior já travou o e2e. Em ambiente com proxy de saída, exporte `NO_PROXY=127.0.0.1,localhost`.
- Depois do Playwright, apague `frontend/test-results/` (o Prettier reclama dele).
- As capturas do manual só rodam com `MANUAL_CAPTURE=1 pnpm exec playwright test --project=light manual-captures`.
- Teste intermitente conhecido, não reproduzido: `tests/integration/pipeline/test_range_e2e.py::test_range_across_a_transition_matches_the_final_frame_by_frame` falhou uma única vez com `assert render is not None`.
- O `context7` e o `WebFetch` podem estar sem rede. `curl` pelo proxy da sessão funciona para hosts liberados.

## Encerramento

Termine quando: (a) o CI da `main` estiver verde, ou o motivo de não estar estiver registrado ao usuário; (b) cada item da subseção "Pendências da revisão da Fase 3" estiver feito (e removido do plano) ou mantido com o motivo; (c) os gates acima passarem no estado final; (d) tudo estiver commitado e enviado para a branch de desenvolvimento. Entregue ao usuário um resumo com: o que foi feito, comandos e resultados reais, o que ficou pendente e por quê. Sobre o que depende de conta, chave ou GPU (F3-T24 e as validações reais de Pixabay, Veo e YouTube): não tente contornar; deixe na Etapa final.
````
