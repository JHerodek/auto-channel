---
description: Implementa a próxima tarefa do plano de desenvolvimento (ou a tarefa indicada)
argument-hint: "[ID da tarefa, ex.: F0-T03] (opcional)"
---

Tarefa: $ARGUMENTS

1. Abra `docs/PLANO-DESENVOLVIMENTO.md`. Se nenhum ID foi passado, escolha a **primeira** tarefa `- [ ]` cujas dependências estejam todas `- [x]`, priorizando P0 > P1 > P2 dentro da fase atual.
2. Mostre a tarefa escolhida (ID, descrição, dependências, arquivos) e um plano curto de implementação. Se houver ambiguidade real, pergunte antes de codar.
3. Leia os docs relevantes (`ARQUITETURA`, `MODELO-DADOS`, `UI-UX`) e as regras em `.claude/rules/`. Consulte a documentação atual das bibliotecas via Context7 quando usar APIs externas.
4. Crie a branch `feat/<id-minúsculo>-<slug>` (ex.: `feat/f0-t03-frontend-skeleton`).
5. Implemente com testes (nada de APIs reais), mantendo a tarefa pequena: um PR.
6. Rode lint, typecheck e testes; corrija até passar. Informe a saída real.
7. Cumpra a DoD (§8 do plano): atualize docs/ADR se necessário e marque a tarefa como `- [x]` no plano.
8. Proponha a mensagem de commit em Conventional Commits. **Só faça commit se eu pedir.**
