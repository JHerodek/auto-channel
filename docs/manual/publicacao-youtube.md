---
id: publicacao-youtube
title: Publicação no YouTube
route: /p/:slug/productions/:id/publicacao
order: 29
---

# Publicação no YouTube

Quando a produção está em **Revisão**, você pode publicar pelo Estúdio, em **Pronto para publicar**. Há duas saídas: **agendar no YouTube** ou **exportar para publicação manual**.

## Antes de publicar

![Estúdio, publicação, tema claro](img/publicacao-claro.png)

![Estúdio, publicação, tema escuro](img/publicacao-escuro.png)

1. Responda às perguntas da aba **Conformidade**: conteúdo sintético e público infantil.
2. Confira os metadados na aba **SEO**. O app não agenda com título acima de 100 caracteres.
3. Com um bloqueio de conformidade aberto, as duas ações ficam desabilitadas, e a tela diz o motivo.

## Agendar

Escolha a data e a hora de publicação. O app entende o horário no fuso do seu projeto e confirma antes de enviar. O YouTube publica o vídeo sozinho na data marcada.

## A auditoria da API e o vídeo privado

Enquanto a API do YouTube não tiver a auditoria aprovada pelo Google, o YouTube mantém os vídeos enviados como **privados**, mesmo com data marcada. A tela avisa quando isso acontece. Nesse caso, prefira **Exportar para publicação manual**: você sobe o arquivo pelo próprio YouTube Studio.

## Exportar para publicação manual

**Exportar para publicação manual** cria uma pasta com três arquivos:

- `video.mp4`, o vídeo final;
- `thumbnail.jpg`, a miniatura escolhida;
- `metadados.txt`, com título, descrição, tags, hashtags e as respostas de conformidade.

A pasta fica dentro da pasta de dados do app, em `exports`, com o nome do canal e a data da exportação. A produção passa para **Exportado**, e o Estúdio mostra o caminho da pasta.

## Cota diária

O YouTube limita o trabalho que um aplicativo pode pedir por dia. Quando a cota do dia acaba, a publicação não é cancelada: o app reagenda o envio para o próximo dia e mostra o horário.

Se o horário de publicação marcado já tiver passado antes do novo envio, a publicação falha com "agendamento perdido". Escolha outra data.

## Conexão da conta

Para enviar ao YouTube é preciso conectar a conta do canal. Essa conexão depende das credenciais do Google configuradas no app. Sem a conexão, o agendamento não está disponível, e a exportação manual continua funcionando.

## O que pode dar errado

- **Publicação parada em "Tentar de novo".** Veja a mensagem de falha na Esteira. Token revogado pede reconexão da conta.
- **Vídeo aparece privado no YouTube.** É esperado sem auditoria aprovada. Veja acima.
