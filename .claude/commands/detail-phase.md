---
description: Escreve as fichas passo a passo (para o Haiku) de uma fase do plano. Use com um modelo maior (Sonnet/Opus)
argument-hint: "<fase, ex.: F2> [revisar]"
---

Fase: $ARGUMENTS

**Modo `revisar`** (segundo argumento): as fichas da fase já existem. Não reescreva: confira cada uma contra o código real (nomes, assinaturas, caminhos, fixtures), confirme as APIs de bibliotecas no Context7, corrija divergências no próprio arquivo, liste o que mudou em "Divergências" no fim e rode `python scripts/check_docs.py`.

Objetivo (modo normal): gerar em `docs/plano/` as fichas de execução de **todas** as tarefas da fase, no mesmo padrão das fichas da F0, para que um modelo pequeno (Haiku) as execute sem improvisar.

1. Leia `docs/plano/README.md` (formato, regras, gates) e **uma ficha existente** de `docs/plano/F0-*.md` como modelo de tom e detalhe.
2. Leia as tarefas da fase em `docs/PLANO-DESENVOLVIMENTO.md` e os docs que elas citam (`ARQUITETURA`, `MODELO-DADOS`, `UI-UX`, `FRONTEND`).
3. **Leia o código real** que as fases anteriores entregaram (nomes de módulos, assinaturas, fixtures de teste, helpers). Use nomes reais, não os do plano. Se algo do plano não bate com o código, registre no fim do arquivo em "Divergências" e proponha o ajuste.
4. Para cada tarefa, escreva `### Fx-Txx · título` com: branch, tempo, dependências, "Leia antes", resultado observável, **3 a 7 passos** (cada um: o que fazer com **exemplo concreto** de código, JSON ou tabela de casos; `Verifique:` com comando e saída esperada; "Se falhar" quando houver armadilha conhecida) e fechamento (gate, docs, `- [x]`, mensagem de commit). Passo = ≤ ~30 min, ≤ 3 arquivos novos, uma verificação.
5. Marque explicitamente "Ação do usuário" onde houver conta, chave, push, assinatura ou decisão que só ele toma. Marque onde pedir revisão aos agentes (`security-auditor`, `ui-reviewer`, `platform-compliance`, `media-pipeline-expert`).
6. Divida em arquivos de ~10 tarefas (`docs/plano/F1-1-….md`). Atualize a tabela da §7 do `docs/plano/README.md` e as referências em `docs/PLANO-DESENVOLVIMENTO.md`.
7. Rode `python scripts/check_docs.py` (ele exige uma seção `### Fx-Txx` por tarefa da fase) e corrija.
8. Não implemente nada, não faça commit.
