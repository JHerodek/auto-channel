# ADR-017: Receita do YouTube (fonte, métricas e escopo)

- **Status:** Proposto
- **Situação:** bloqueada: sem canal no YPP — aguardando a execução do spike pelo usuário (F4-T09)
- **Data:** 24/11/2026

## Contexto

O painel de receita (F4-T13) precisa de receita por dia e por vídeo. Duas fontes são possíveis: a
YouTube Analytics API com o escopo `yt-analytics-monetary.readonly` (só para canais no Programa de
Parcerias, YPP) e a exportação em CSV do YouTube Studio (F4-T11) ou lançamentos manuais (F4-T12).

A documentação do Google é contraditória sobre a disponibilidade das métricas monetárias em
relatórios de canal (`ids=channel==MINE`). Por isso a decisão depende de um spike com um canal real
do YPP, executado pelo usuário, e não foi tomada ainda.

Documentação de referência: <https://developers.google.com/youtube/analytics/reference/reports/query>
(data de verificação: 24/11/2026; a página não informa cota da Analytics API, e o custo por consulta
não foi confirmado).

## Decisão provisória

Até o spike, as três métricas de receita abaixo são tratadas como **"usar" provisório**, para que a
F4-T10 seja escrita sobre elas. **Não validadas pelo spike:**

- `estimatedRevenue`
- `estimatedAdRevenue`
- `estimatedRedPartnerRevenue`

As demais métricas do spike (`grossRevenue`, `cpm`, `playbackBasedCpm`, `monetizedPlaybacks`,
`adImpressions`) ficam sem decisão e não entram na F4-T10 até o resultado.

Enquanto a hipótese não for validada, a F4-T10 grava dados simulados (fake) e o painel funciona com
CSV e lançamentos manuais.

## Matriz do spike

Pendente. Preencher após a execução de `backend/scripts/spike_revenue.py --account <id>` pelo
usuário, com uma linha por métrica e colunas "canal (dia)" e "por vídeo", conforme a saída do script
(status HTTP e nomes de colunas, sem valores financeiros).

| Métrica | Canal (dia) | Por vídeo | Decisão |
|---|---|---|---|
| estimatedRevenue | — | — | pendente (usar provisório) |
| estimatedAdRevenue | — | — | pendente (usar provisório) |
| estimatedRedPartnerRevenue | — | — | pendente (usar provisório) |
| grossRevenue | — | — | pendente |
| cpm | — | — | pendente |
| playbackBasedCpm | — | — | pendente |
| monetizedPlaybacks | — | — | pendente |
| adImpressions | — | — | pendente |

## Consequências

- Credenciais reais nunca vão para o repositório nem para o chat; o script lê o cofre local.
- Valores do YouTube são estimativas, revisadas por alguns dias. O painel deve mostrá-los como
  estimativa, nunca como valor definitivo.
- Se `estimatedRevenue` falhar nos dois modos, a fonte `youtube_api` é descartada (CSV e manual
  seguem).
- A tabela de decisões da ARQUITETURA §9 (ADR-017, status "Proposto") não foi alterada: a mudança de
  status exige confirmação do usuário.

## Alternativas consideradas

- **Só CSV e lançamentos manuais:** seguro e sem dependência de escopo, mas sem atualização
  automática.
- **Coleta automática pela API sem spike:** descartada, porque a documentação é contraditória.
