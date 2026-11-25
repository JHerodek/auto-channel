# Prompt de passagem: fechamento da Fase 4

Prompt para colar numa **outra máquina ou sessão** do Claude Code e continuar o trabalho de validação da Fase 4. Ele não depende do histórico da conversa: tudo o que a sessão precisa está aqui e nas fichas. O trabalho de código está dividido nas tarefas F4-T15 a F4-T20, em [F4-3-fechamento.md](F4-3-fechamento.md).

## Como usar

1. Clone o repositório e deixe a sessão na `main` atualizada.
2. Cole o bloco abaixo como primeira mensagem.
3. Para uma rodada mais curta, peça só "Parte 1 e Parte 3" (verificação e fechamento) e deixe a Parte 2 para depois.

## Prompt

````text
Repositório JHerodek/auto-channel, branch main atualizada.
Leia CLAUDE.md, docs/plano/README.md (§3 comandos e §5 regras), docs/plano/F4-3-fechamento.md
(as fichas das tarefas F4-T15 a F4-T20) e a seção "Ações do usuário na Fase 4" em
docs/PLANO-DESENVOLVIMENTO.md.

MISSÃO: encerrar a Fase 4 no que depende de código e de verificação, seguindo as fichas
F4-T15 a F4-T20 na ordem: um passo por vez, rodando o "Verifique:" de cada um. O que depende
de conta externa ou de decisão do usuário NÃO é seu: fica na Etapa final, e você só confere
que está registrado (F4-T20).

CONTEXTO (já feito, não refaça; confira na main):
- PR #96 (P0): sandbox do Jinja, atraso de 2 dias na coleta do Analytics, fonte de receita
  escolhida por dia, 403 de cota como RetryableError, ImportCsvDialog e StrategyLayout.
- PR #98 (P1 e P2): cerca de 50 correções de backend, frontend, contrato e manual.
- PR #100: hotfix de duas cabeças do Alembic e da purga na revogação (tokens.py).

PARTE 1: verificação que nunca rodou (F4-T15)
O ambiente anterior não tinha o FFmpeg fixado (./scripts/fetch-ffmpeg). Rode a suíte completa
do backend, o frontend completo, o e2e e crie o e2e da importação do CSV e das 4 abas da
Estratégia. Seis testes falhavam só por FFmpeg ausente e devem passar agora.
O CI dos PRs #96, #98 e #100 falhou em ~2 s SEM log, e a main também (execuções 237, 243 e
247). Se tiver acesso ao GitHub, descubra a causa. Se for infraestrutura, diga ao usuário o
que ele precisa fazer; não altere o workflow para esconder a falha.
Corrija bug real com teste que falhava antes. Nunca desabilite nem pule teste.

PARTE 2: pendências de código (F4-T16 a F4-T19), cada uma com teste de regressão
- T16: editar link de afiliado e ações nos estados vazios de Insights e Palavras-chave.
- T17: heatmap sem contar a mesma produção duas vezes; rate_key do Analytics e fuso do
  projeto na receita.
- T18: gasto do mês em decimal na Visão Geral (contrato: string, não number) e título do
  vídeo na curva de retenção. Regenere o contrato (cd frontend && pnpm gen:api).
- T19: ligar o painel de Receita às configurações revenue.display_currency e
  revenue.default_fx_rate. Elas JÁ EXISTEM no backend (settings/schemas.py); falta o frontend.

PARTE 3: fechamento (F4-T20)
Confira que a seção "Ações do usuário na Fase 4" tem TUDO o que é do usuário: limites do YPP
(incluindo nível antecipado) e a troca de YPP_VERIFIED_ON; política de dados e job de
expiração de 30 dias; cota do Analytics; escopos OAuth mínimos; divulgação de afiliado e
promoção paga; moeda real do canal e o spike F4-T09; decisões de produto (private_unaudited,
CSV sem ID de vídeo com várias linhas na mesma data, linha "Total" em qualquer coluna, links
só https). NÃO altere os limites numéricos do YPP nem invente campo da API do YouTube.
Marque as tarefas concluídas, rode python scripts/check_docs.py e entregue o relatório final
(o que passou, o que falhou, o que foi corrigido, o CI e o que continua do usuário).

REGRAS
- Siga o CLAUDE.md: nunca chame API real ou paga em testes, nunca publique de verdade, nenhum
  segredo em código ou commit, e rode lint, typecheck e testes antes de dar por concluído.
- PRs pequenos, um por tarefa ou grupo coerente, Conventional Commits, a partir da main.
  NÃO faça merge: quem aprova é o usuário.
- Depois de mesclar a main numa branch, rode `uv run alembic heads` (uma cabeça só) e
  `uv run mypy src`: o merge de texto já passou sem erro com duas cabeças do Alembic.
- Mudou a API? Regenere o contrato no mesmo PR. Chaves novas de pt-BR.json: anexe no fim.
- Dinheiro em Decimal no backend e string ou BigInt no frontend, nunca float.
- Em dúvida ou na 2ª falha da mesma tarefa, pare e pergunte (docs/plano/README.md §5).
````
