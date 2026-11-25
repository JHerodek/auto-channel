---
id: esteira-calendario
title: Esteira, Kanban e calendário
route: /p/:slug/calendar
order: 26
---

# Esteira, Kanban e calendário

A **Esteira** mostra onde cada vídeo está, do tema à publicação. O **Calendário** mostra quando cada vídeo vai ao ar, em uma grade de mês ou de semana, ou em uma lista. As duas telas usam os mesmos vídeos (produções).

## O que é

- **Kanban:** uma coluna por etapa (Ideias, Roteiro, Produção, Revisão, Agendado, Publicado, Atenção). Cada cartão é uma produção.
- **Lista:** as mesmas produções em uma tabela, com filtro por estado e ordenação por título, estado ou data de atualização.
- **Calendário:** as vistas **Mês**, **Semana** e **Lista** (as publicações do mês em ordem cronológica), com a **semana começando na segunda-feira**, os horários no fuso do projeto (o "hoje" e o mês inicial também seguem esse fuso) e as janelas sugeridas para publicar. A caixa **Plataformas** liga e desliga cada rede (só aparecem as que têm publicação no mês). Um item dentro de uma janela sugerida mostra **★ janela ideal**, em qualquer vista.

Enquanto a tela carrega, um esqueleto cinza ocupa o lugar do conteúdo. A Esteira mostra só o andamento dos trabalhos do projeto aberto. Quando uma ação dá certo (aprovar, arquivar, mover, reagendar), um aviso curto aparece no canto da tela.

## Passo a passo

1. Para **mover um cartão** no Kanban, arraste-o com o mouse, ou use o teclado: **Espaço** para pegar, **setas** para escolher a coluna e **Espaço** para soltar. **Esc** cancela.
2. Se a coluna de destino não for permitida, a tela diz o motivo (por exemplo, "passe pelas etapas anteriores"). Um cartão não pula etapas.
3. Para **ações em massa**, marque os cartões (ou **Selecionar todas**, na Lista) e use **Aprovar pautas**, **Arquivar** ou **Tentar de novo**. Se algum item falhar, a tela diz quantos falharam e o primeiro motivo.
4. Para **reagendar** no calendário, clique em **Reagendar…** no item, escolha data e horário e confirme. Ou arraste o item para outro dia, e confirme no diálogo. O horário é o mesmo, só muda o dia.
5. Horários no passado não são aceitos: escolha uma data e hora futuras.
6. Pelo teclado, entre na grade com **Tab**: as **setas** movem entre os dias, **Home** e **End** vão ao início e ao fim da semana, e **Enter** ou **Espaço** seleciona o dia (a vista Semana mostra a semana do dia selecionado). Dentro de um dia, **Tab** chega aos botões de cada item, e **Reagendar…** funciona com **Enter**. Leitores de tela leem o dia por extenso, com a quantidade de itens.

## O que pode dar errado

- **"Não é possível voltar para…"**: uma produção não volta de etapa pelo arrasto. Abra a produção no Estúdio para refazer a etapa.
- **"Não foi possível reagendar"**: confira a conexão e tente de novo. A data antiga continua valendo.
- **Item "Falhou" no calendário**: a publicação não saiu. Abra o item para ver o motivo e tentar de novo.
- **Esteira vazia**: sem produções, a tela mostra **Ir para as ideias**, de onde sai a primeira produção.
- **Calendário sem itens**: a tela mostra "Nada agendado neste mês" com o botão **Ir para a esteira**. As publicações agendadas aparecem na grade.
