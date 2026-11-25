---
id: publicacoes
title: Publicações
route: /p/:slug/distribution
order: 30
---

# Publicações

A tela **Publicações** mostra tudo o que está agendado ou foi enviado para as redes do projeto, em uma só lista. Cada linha é uma publicação: uma produção, em uma conta, em um formato.

A lista mostra 50 publicações por vez: use **Carregar mais** para ver as mais antigas. Se os filtros de plataforma e status não encontrarem nada, **Limpar filtros** volta à lista completa. Ao cancelar ou tentar de novo, um aviso confirma a ação. Nos botões desativados, passe o mouse para ver o motivo.

## O que é a matriz de distribuição

Uma produção pode ir para várias redes ao mesmo tempo. O app cria **uma publicação por conta e por formato**. Por exemplo, uma produção com render vertical (9:16) pode ir para o TikTok e para o Instagram, cada um com a sua legenda.

Se uma publicação não pode sair, o app mostra o motivo, em vez de falhar em silêncio. Os motivos mais comuns são:

- **Falta o render vertical (9:16)** ou o horizontal (16:9), exigido pela rede.
- **A conta não está conectada**: reconecte-a antes de agendar.
- **A rede ainda não está disponível** no app.

## Como agendar em várias redes

1. Abra a produção e, na aba **Distribuição**, abra a matriz.
2. Marque as redes e os formatos desejados. Cada rede mostra se está pronta ou bloqueada, com o motivo.
3. Escolha a data e a hora. O horário segue o fuso do seu projeto.
4. Confirme. Cada publicação recebe o próprio título e legenda, ajustados à rede.

Você não consegue agendar a mesma produção duas vezes para a mesma conta e o mesmo formato. Se precisar mudar o horário, cancele a publicação antes.

## Os status

| Status | O que significa |
|---|---|
| Na fila | Aguardando o envio ou a liberação da cota |
| Enviando | O app está enviando o vídeo para a rede |
| Agendada na rede | A própria rede publica no horário marcado |
| Privada (sem auditoria) | Publicada, mas privada: o app ainda não tem a auditoria da rede (TikTok) |
| Publicada | A rede recebeu e publicou o vídeo |
| Falhou | Algo impediu a publicação. A coluna **Erro** diz o que aconteceu |

## A barra de cota

Cada conta tem um limite de publicações por dia (ou em 24 horas, em algumas redes). A barra mostra quanto já foi usado e o horário em que o limite reinicia. Quando a barra enche, o app reagenda sozinho as publicações que não couberam, para o primeiro horário liberado.

## O que fazer quando a cota acaba

Você não precisa fazer nada. A publicação fica com o aviso **"cota esgotada; reagendado para <hora>"** e sai sozinha no horário liberado. Se a publicação tinha um horário marcado que já passou, ela aparece com **"agendamento perdido"**: escolha um novo horário e confirme.

## Por que o app precisa estar aberto em algumas redes

No TikTok e no Instagram, a rede não agenda o post. Quem publica no horário é o próprio app. Por isso, **o app precisa estar aberto** no horário marcado. Se ele estiver fechado, a publicação sai quando você o abrir de novo, se o horário ainda valer.

No YouTube, a própria rede publica no horário, e o app pode ficar fechado. No Facebook, o agendamento nativo só vale depois que a Meta confirmar esse comportamento.

## Cancelar e tentar de novo

- **Cancelar:** disponível para publicações **na fila** ou **agendadas na rede**. Pede confirmação. Uma publicação já enviada ou publicada não pode ser cancelada pelo app.
- **Tentar de novo:** disponível para publicações com status **Falhou**. Use depois de resolver a causa (por exemplo, reconectar a conta).

Para remover um vídeo já publicado, use o painel da própria rede.
