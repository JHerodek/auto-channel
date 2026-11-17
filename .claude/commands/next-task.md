---
description: Implementa a próxima tarefa do plano (ou a indicada) seguindo a ficha passo a passo
argument-hint: "[ID da tarefa, ex.: F0-T07] (opcional)"
---

Tarefa: $ARGUMENTS

Você executa tarefas por **fichas passo a passo** (`docs/plano/`). Siga na ordem, sem pular.

1. **Escolha a tarefa.** Abra `docs/PLANO-DESENVOLVIMENTO.md`. Sem ID, pegue a **primeira** tarefa `- [ ]` cujas dependências estejam todas `- [x]` (P0 > P1 > P2 na fase atual). Confira `git worktree list` e `git branch`: se outra branch/worktree já trabalha nessa tarefa, **pare e avise**.
2. **Abra a ficha.** Procure `### <ID>` em `docs/plano/*.md` (comece por `docs/plano/README.md`: regras de ouro, gates e quando parar). Se a tarefa **não tem ficha**, pare e diga: "sem ficha; rode `/detail-phase <fase>`".
3. **Mostre o plano ao usuário** em 5 linhas: ID, objetivo, nº de passos, arquivos principais, pontos de "Ação do usuário". Só pergunte se houver ambiguidade real ou ponto de parada (README §5).
4. **Leia** os docs de "Leia antes" da ficha e `.claude/rules/`. Para qualquer API de biblioteca, confirme no Context7 antes de usar o esboço.
5. **Branch:** crie a da ficha (`feat/<id>-<slug>`) a partir da `main`, se ainda não estiver nela.
6. **Execute passo a passo.** Para cada passo: (a) faça só o que ele pede, com o teste; (b) rode o `Verifique:`; (c) se passar, avance; se falhar, aplique "Se falhar" e tente de novo; na **2ª falha**, pare e pergunte. Registre a saída real de cada verificação.
7. **Fechamento da ficha:** gate de qualidade da parte alterada (README §3), docs afetados, `python scripts/check_docs.py`, marcar `- [x]` no plano.
8. **Relatório** no modelo de `docs/plano/README.md` §6, incluindo a mensagem de commit proposta (Conventional Commits). **Só faça commit/push se o usuário pedir.**

Nunca: afrouxar lint/tipos/cobertura, apagar teste que falha, chamar API real, gravar segredo, ou fazer algo fora do escopo do passo.
