# Políticas de conteúdo: regras de guardrail (F1-T07)

Última atualização: 2026-11-18.

Estas regras são uma triagem automática por palavras e padrões, aplicada ao texto do roteiro antes
da aprovação. Elas **não** substituem a revisão humana nem a análise das políticas das plataformas.
A revisão de conformidade pelo agente `platform-compliance` está **pendente**.

## Pacote do nicho saúde e bem-estar

Ativado quando o nicho do projeto contém "saúde", "nutrição" ou "bem-estar" (sem acento).

| Regra | Severidade | Efeito |
|---|---|---|
| `cure_claim` | blocking | Bloqueia a aprovação: alegação de cura |
| `guarantee_claim` | blocking | Bloqueia a aprovação: garantia de resultado |
| `replace_treatment` | blocking | Bloqueia a aprovação: sugere substituir tratamento ou médico |
| `diagnosis` | warning | Só aparece no relatório: diagnóstico do espectador |
| `crisis_terms` | blocking, ou warning se houver canal de apoio (ex.: CVV 188) | Menção a suicídio, automutilação |
| `missing_disclaimer` | blocking | Roteiro sem aviso de que não substitui profissional |

Outros nichos não têm regras fixas nesta versão.

## Regra de aprovação

- Relatório `blocking`: aprovar retorna 409 `guardrails.blocking`, com os trechos indicados.
- Relatório ainda não gerado (roteiro recém-editado): aprovar retorna 409 `guardrails.pending`.
- Relatório `warning` ou `none`: a aprovação é permitida.

Os padrões estão em `backend/src/autochannel/pipeline/guardrails.py`.

## Atribuições de stock (F1-T13)

Clipes baixados do Pexels entram com `attribution_required=true` e o autor e a página de origem
ficam em `assets.source`. A descrição do vídeo deve citar essas atribuições (recomendação do
Pexels; a inclusão automática na descrição é a F1-T22). Licença: "Pexels License".
