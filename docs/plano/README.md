# Fichas de execução (para modelos pequenos, como o Haiku)

> O `docs/PLANO-DESENVOLVIMENTO.md` diz **o quê** e **em que ordem**. Estas fichas dizem **como**, em passos pequenos com exemplos, comandos e o resultado esperado de cada um.
> Quem executa: um modelo pequeno que segue a ficha à risca. Quem planeja e revisa: um modelo maior ou o próprio usuário.

## 1. Regras de ouro

> **Regra de ordem:** tarefa que exige você (instalar e testar na sua máquina, chave real, conta ou assinatura de serviço) não bloqueia o restante. A parte de código é feita e verificada; o passo que depende de você vai para a **Etapa final**, no fim do plano.

1. **Uma tarefa por vez, um passo por vez.** Termine o passo, rode a verificação dele, só então siga. Nunca junte passos.
2. **Leia antes de escrever.** Abra os arquivos citados em "Leia antes". Se um arquivo da ficha não existe, **pare** (regra 9): outra tarefa deveria tê-lo criado.
3. **Copie o esboço, depois adapte.** Os blocos de código são esboços corretos na intenção. Antes de usar uma API de biblioteca, confirme a assinatura atual no **Context7** (`resolve-library-id` → `query-docs`). Se divergir do esboço, vale o Context7.
4. **Escopo fechado.** Só crie ou edite os arquivos que o passo lista (mais seus testes). Não renomeie, não "melhore" código vizinho, não adicione dependência que a ficha não cita.
5. **Teste junto com o código.** Cada passo com lógica traz o teste no mesmo passo. Sem teste, o passo não está pronto.
6. **A verificação é obrigatória.** Cada passo termina com `Verifique:`. Rode o comando e compare com o resultado esperado. Cole no relatório a **saída real**, nunca "deve passar".
7. **Nunca finja.** Se algo falhou, diga que falhou e mostre a saída. Não apague teste, não afrouxe `mypy`/`ruff`, não baixe a cobertura mínima para passar.
8. **Nada de rede real nem segredo.** Testes usam fakes. Chaves, tokens e senhas de exemplo são sempre inventados (`"test-key-0000"`). Nunca grave segredo em arquivo versionado.
9. **Pare e pergunte** nos casos da §5. Perguntar custa pouco; adivinhar custa um PR inteiro.
10. **Não faça commit nem push** sem o usuário pedir. Ao final da tarefa, proponha a mensagem de commit.

## 2. Formato de uma ficha

```
### F0-Txx · Título (igual ao do plano)
Branch · Tempo · Depende de
Leia antes: arquivos/seções
Resultado observável: o que dá para ver funcionando ao final
Passo 1 — título curto (arquivos; ~tempo)
   Faça: instruções + esboço
   Verifique: comando → saída esperada
   Se falhar: causa mais provável
...
Fechamento: gate de qualidade + docs + marcar [x] + mensagem de commit
```

- **Passo** = no máximo ~30 min, até 3 arquivos novos (sem contar testes) e uma verificação objetiva.
- **Gate** = conjunto de comandos da §3. Roda no fim de **cada tarefa** (e sempre que o passo disser).

## 3. Comandos de qualidade (gates)

Os comandos rodam a partir da pasta da parte. Use o terminal Bash (Git Bash); em PowerShell troque `&&` por `;`.

| Parte | Comando único (gate) | O que significa "verde" |
|---|---|---|
| Backend (`backend/`) | `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest --cov=autochannel --cov-fail-under=80` | 0 erros; testes passam; cobertura ≥ 80% |
| Frontend (`frontend/`) | `pnpm lint && pnpm typecheck && pnpm test` | 0 erros; testes passam; cobertura ≥ 80% |
| Desktop (`desktop/`) | `pnpm lint && pnpm typecheck && pnpm test` | idem |
| Documentação (raiz) | `python scripts/check_docs.py` | termina com `documentação consistente` |

Formatar automaticamente (permitido): `uv run ruff format .` e `pnpm prettier --write .`. Corrigir lint simples: `uv run ruff check . --fix`.

## 4. Convenções que o executor mais erra

- **Idioma:** identificadores, nomes de arquivo, tabelas, enums, comentários e **nomes de teste** em inglês (`test_reserve_returns_each_job_once`). Textos de UI, mensagens de erro ao usuário e documentação em pt-BR.
- **Onde ficam os testes (backend):** `backend/tests/unit/<espelho de src>/test_*.py` (sem banco), `backend/tests/integration/...` (com SQLite em **arquivo** temporário via fixture `tmp_path`, nunca `:memory:`), `backend/tests/e2e/`.
- **Onde ficam os testes (frontend):** `Componente.test.tsx` ao lado do componente.
- **Data e hora:** sempre UTC, com `datetime.now(UTC)`. Funções que dependem de "agora" recebem `now: datetime` por parâmetro, para o teste passar uma data fixa (sem biblioteca de relógio).
- **Erros de domínio:** `raise DomainError(code="project.slug_taken", title="Slug já existe", status=409)`. Nunca `raise HTTPException` fora de `api/`.
- **Todo SQL pelo SQLAlchemy** (sem texto solto, exceto `PRAGMA`). Tipos portáveis: `Uuid`, `JSON`, `DateTime(timezone=True)`, `Numeric`.
- **Toda tabela de domínio** herda `ProjectScopedMixin` (coluna `project_id`, FK com `ondelete="CASCADE"`, índice).
- **TODO:** só no formato `# TODO(F1-T13): …` com o ID de uma tarefa real do plano.
- **Branch:** `feat/<id-minúsculo>-<slug>` a partir da `main` (ex.: `feat/f0-t07-database`). Commits em Conventional Commits.
- **Migração:** depois de alterar um modelo, use a skill `/migration` (gera, revisa e testa `upgrade`/`downgrade`).
- **Dependência nova:** só as que a ficha cita. Instale com `uv add <pacote>` (backend) ou `pnpm add <pacote>` (frontend), nunca editando o lockfile à mão.

## 5. Quando parar e perguntar ao usuário

Pare e descreva o problema (o que tentou, a saída do erro, as opções) quando:

1. A ficha, o plano e a arquitetura **se contradizem** (cite os trechos).
2. A verificação falha **duas vezes** depois de correções diferentes.
3. For preciso **mudar** uma decisão de ADR, o modelo de dados ou a API já publicada.
4. Faltar uma **dependência não listada**, uma conta, uma chave ou uma ação humana (console do Google, GitHub Pages, assinatura).
5. A tarefa pedir algo **destrutivo** (apagar dados, `git reset --hard`, reescrever histórico) ou **externo** (publicar, chamar API real, `git push`).
6. A API de uma biblioteca no Context7 for **muito diferente** do esboço (nova versão maior).
7. O passo exigir mais de ~30 min ou mais de 3 arquivos: peça para dividir.

## 6. Relatório ao fim de cada tarefa

```
Tarefa: F0-Txx · título
Passos concluídos: 1–N (liste)
Arquivos criados/alterados: (lista)
Gate: <comando> → <saída real resumida: X testes, cobertura Y%>
Docs atualizados: (quais) · check_docs: documentação consistente
Pendências / dúvidas: (ou "nenhuma")
Mensagem de commit proposta: feat(escopo): …
```

## 7. Fichas por fase

| Fase | Arquivos | Situação |
|---|---|---|
| F0, Fundação | [F0-1-base.md](F0-1-base.md) (T01–T12) · [F0-2-fila-e-ui.md](F0-2-fila-e-ui.md) (T13a–T21) · [F0-3-login-manual-externa.md](F0-3-login-manual-externa.md) (T22–T27) | escritas |
| F1, MVP YouTube | [F1-1-ia-e-roteiro.md](F1-1-ia-e-roteiro.md) (T01–T07) · [F1-2-voz-e-midia.md](F1-2-voz-e-midia.md) (T08–T14) · [F1-3-render.md](F1-3-render.md) (T15–T20) · [F1-4-publicacao-e-ui.md](F1-4-publicacao-e-ui.md) (T21–T32) | escritas **sem o código da F0 pronto**: conferir os nomes reais (aviso no topo de F1-1) e, se divergirem, ajustar a ficha |
| F2, App desktop | [F2-1-electron-e-backend.md](F2-1-electron-e-backend.md) (T01–T09) · [F2-2-instalador-e-reparo.md](F2-2-instalador-e-reparo.md) (T10a–T18) | escritas sem o código anterior: revisar antes de começar |
| F3, Produção avançada | [F3-1-render-incremental.md](F3-1-render-incremental.md) (T01–T10) · [F3-2-editor-de-timeline.md](F3-2-editor-de-timeline.md) (T11a–T21) · [F3-3-video-por-ia.md](F3-3-video-por-ia.md) (T22–T28) | idem; APIs de Veo/ComfyUI/xfade/dnd-kit **não** foram conferidas no Context7 |
| F4, Inteligência | [F4-1-analytics-e-insights.md](F4-1-analytics-e-insights.md) (T01–T08) · [F4-2-receita.md](F4-2-receita.md) (T09–T14) · [F4-3-fechamento.md](F4-3-fechamento.md) (T15–T20) | idem; spike de receita (T09) é ação do usuário |
| F5, Omnichannel | [F5-1-publishers.md](F5-1-publishers.md) (T01–T07) · [F5-2-quota-ui-e-guias.md](F5-2-quota-ui-e-guias.md) (T08–T13) · [F5-3-correcoes-da-revisao.md](F5-3-correcoes-da-revisao.md) (T14–T33) | idem; limites das plataformas são spikes |
| F6, Nuvem (opcional) | [F6-1-agente-storage-lambda.md](F6-1-agente-storage-lambda.md) (T01a–T03b) · [F6-2-infra-e-custos.md](F6-2-infra-e-custos.md) (T04a–T06) | **revisadas contra o código em 24/11/2026** (seção "Divergências" no fim de cada arquivo); nenhum `apply`/`aws` sem ação do usuário |

**Fichas de fases futuras são rascunhos verificados só contra a documentação.** Antes de executar a primeira tarefa de uma fase, um modelo maior roda `/detail-phase <fase> revisar` (confere nomes reais do código, APIs no Context7, e corrige a ficha).

`scripts/check_docs.py` confere que toda tarefa de uma fase com ficha tem a sua seção `### Fx-Txx` nestes arquivos.

## 8. Decisões de adaptação já tomadas (para não rediscutir)

- Reserva de job: **um `UPDATE … RETURNING` com subconsulta** é atômico no SQLite. O `BEGIN IMMEDIATE` entra por evento no engine (processo único, ver F0-T13a) e a T14 passa a reservar com `UPDATE` condicional (`WHERE status = 'queued'`). O teste de concorrência é o juiz.
- `attempts` sobe **ao reservar**; quando o rate limiter adia um job, a tentativa é devolvida (F0-T14).
- Cliente da API: `openapi-typescript` + `openapi-fetch` + `openapi-react-query` (tipos e hooks do TanStack Query gerados do OpenAPI; F0-T17a).
- APScheduler fixado em `>=3.10,<4` (a 4.x tem API diferente).
- Escopo global em `settings` usa `scope_id` nulo; a unicidade do global é garantida no serviço (F0-T12).
