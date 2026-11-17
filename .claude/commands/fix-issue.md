---
description: Corrige uma issue do GitHub ou um bug descrito, com teste de regressão
argument-hint: "<número da issue | descrição do bug>"
---

Corrija: $ARGUMENTS

1. Se for número, leia a issue pelo MCP do GitHub (título, corpo, comentários). Se for texto, use-o como relato.
2. Reproduza: localize o código envolvido e escreva primeiro um **teste que falha** demonstrando o bug (sem chamar APIs reais; use fakes ou cassetes).
3. Encontre a causa raiz (não trate só o sintoma) e aplique a menor correção correta, seguindo `.claude/rules/`.
4. Rode lint, typecheck e testes da parte afetada; a cobertura deve continuar ≥ 80%.
5. Se a correção mudar comportamento documentado, atualize `docs/`.
6. Crie a branch `fix/<slug>` e proponha a mensagem de commit em Conventional Commits (`fix(<escopo>): …`, com `Closes #N` se for issue). **Só faça commit ou push se eu pedir.**
7. Resuma em pt-BR: causa, correção, teste adicionado e resultado real dos comandos.
