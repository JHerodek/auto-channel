---
id: producao
title: Produção no Estúdio
route: /p/:slug/productions/:id
order: 28
---

# Produção no Estúdio

O **Estúdio** é onde você acompanha e revisa uma produção, da pauta ao vídeo pronto. Abra-o pela Esteira, em **Abrir Estúdio**.

No topo ficam o título, a situação atual e as ações permitidas nesse momento.

## Roteiro

![Estúdio, aba Roteiro, tema claro](img/estudio-roteiro-claro.png)

![Estúdio, aba Roteiro, tema escuro](img/estudio-roteiro-escuro.png)

A aba **Roteiro** mostra as cenas, cada uma com a narração e a legenda.

1. Revise o texto de cada cena. Você pode editar a narração e a legenda.
2. Salve as mudanças com **Salvar nova versão**. Cada salvamento cria uma versão nova; as anteriores ficam no histórico.
3. Confira a **Verificação do roteiro**. Ela aponta problemas, com o texto e a cor, e cada item leva à cena afetada.
4. Quando não houver bloqueio, clique em **Aprovar roteiro**. O botão fica desabilitado enquanto há bloqueio, e a tela diz o motivo.
5. **Regenerar roteiro** cria um roteiro novo a partir da mesma pauta. Pede confirmação, e a versão atual continua no histórico.

## Narração e render

![Estúdio, aba Narração, tema claro](img/estudio-narracao-claro.png)

![Estúdio, aba Narração, tema escuro](img/estudio-narracao-escuro.png)

A aba **Narração** toca o áudio de cada cena e permite **Regenerar narração**, que volta para a fila. Abaixo fica o **Render final**: quando o vídeo está pronto, você assiste ali. Antes disso, a tela mostra "Aguardando render".

## Thumbnails, SEO e conformidade

- **SEO**: título, descrição, tags e hashtags, com contadores e os limites do YouTube.
- **Thumbnails**: escolha uma das variantes ou gere outras.
- **Geração que falhou**: se o SEO ou as thumbnails não puderem ser gerados com a produção em revisão, a produção continua em revisão e a aba mostra um aviso vermelho ("A geração de SEO falhou" / "A geração de thumbnails falhou. Gere de novo."). Em Thumbnails, use **Regenerar thumbnails**; em SEO, use **Gerar de novo** (ou preencha os campos à mão e salve uma nova versão). **Gerar de novo** só funciona com a produção em revisão, cria uma nova versão do SEO (as anteriores ficam no histórico) e fica desabilitado enquanto a geração está na fila ou em andamento. O aviso some quando uma nova geração entra na fila ou termina, ou quando você salva o SEO.
- **Conformidade**: responda às perguntas sobre conteúdo sintético e público infantil. Veja a publicação em **Publicação no YouTube**.

## Storyboard e histórico

Na aba **Storyboard** você vê a prévia das cenas, com a narração tocando junto, antes do render. Para trocar o clipe de uma cena, escolha a cena e use **Trocar clipe**: não precisa esperar o render. Se o projeto exige aprovação do storyboard, o botão de aprovar aparece quando a produção chega a essa etapa.

A aba **Histórico** mostra a linha do tempo da produção (roteiro, SEO, voz, render, aprovações), com filtro por tipo, comparação de duas versões do roteiro e a restauração de uma versão antiga (que cria uma versão nova e avisa quando termina). Abaixo, **Versões do editor** lista as versões da timeline que o editor congelou sozinho (a cada 10 edições ou depois de uma pausa de 30 s na edição), com a data e a marca **Atual**. Em cada versão antiga há o botão **Restaurar**: depois de confirmar, o sistema cria uma versão nova com o conteúdo da escolhida (nada é apagado) e avisa. Se alguém editou a timeline nesse meio-tempo, a restauração é recusada com um aviso; tente de novo.

## O que pode dar errado

- **"Ainda não há roteiro."** O roteiro está sendo gerado. Espere a Esteira mostrar "Roteiro em revisão".
- **"Corrija os itens de bloqueio antes de aprovar."** Abra a verificação do roteiro e corrija as cenas indicadas.
- **Produção parou.** O cabeçalho mostra **Tentar de novo**. A mensagem de falha está na Esteira, no cartão.
