---
id: cenas
title: Cenas e origem do visual
route: /p/:slug/productions/:id
order: 29
---

# Cenas e origem do visual

A aba **Cenas** do Estúdio mostra cada cena do roteiro: a narração, o termo usado para buscar o visual e a origem do vídeo. Você pode trocar o termo, escolher outro resultado, subir um clipe seu e travar a cena para que ela não mude sozinha.

## O que é

Cada cena tem uma **origem do visual**:

- **Banco de imagens e vídeos (stock):** o padrão. O sistema busca clipes com o termo da cena.
- **Imagem por IA:** gera uma imagem a partir de uma descrição.
- **Vídeo por IA:** gera um clipe novo. Fica **desligado por padrão** (veja o capítulo *Vídeo por IA*).

Cenas com vídeo ou imagem por IA aparecem com o selo **Conteúdo sintético (IA)**. Esse selo é usado na declaração de conteúdo sintético antes da publicação.

## Passo a passo

1. Abra a produção e escolha a aba **Cenas**.
2. Para trocar o termo, edite o campo **Termo de busca (inglês)** e clique em **Salvar**. A cena só muda quando você salva, e um aviso confirma o salvamento. Se você trocar o clipe e o termo ou a legenda mudarem, os campos mostram os novos valores.
3. Para ver outros resultados, clique em **Buscar de novo** e escolha um clipe na lista.
4. Para usar um clipe seu, clique em **Enviar clipe próprio** e escolha o arquivo.
5. Para proteger uma cena, clique em **Livre**: ela passa a mostrar **Travada**. Cenas travadas não são trocadas quando você regenera o roteiro ou a narração. Travar ou destravar não conta como cena alterada no re-render.
6. Para mudar a origem, escolha outra opção em **Origem do visual**.

Depois de mudar uma cena, só ela é renderizada de novo (a barra do fim da tela conta as cenas alteradas e os segmentos a refazer). As outras continuam no cache.

## O que pode dar errado

- **"Não foi possível salvar"**: confira a conexão e tente de novo. Nada muda quando o salvamento falha.
- **Cena sem clipe**: o banco de imagens não achou resultado para o termo. Troque o termo ou envie um clipe seu.
- **Origem por IA não gera**: a geração de vídeo precisa estar ligada e confirmada em *Configurações › Vídeo por IA*.
