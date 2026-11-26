---
id: esteira
title: Esteira
route: /p/:slug/pipeline
order: 25
---

# Esteira

![Esteira com as colunas do canal, tema claro](img/esteira-claro.png)

![Esteira com as colunas do canal, tema escuro](img/esteira-escuro.png)

A **Esteira** mostra, em colunas, em que ponto cada produção do canal está. Cada cartão é uma produção, e a coluna indica a etapa atual.

## As colunas

- **Ideias.** Pautas ainda não aprovadas, ou aprovadas e à espera de roteiro.
- **Roteiro.** Roteiro sendo gerado ou em revisão.
- **Produção.** Narração, mídia e render em andamento.
- **Revisão.** Vídeo pronto para você conferir no Estúdio.
- **Agendado** e **Publicado.** Produções com data de publicação ou já enviadas ao YouTube.
- **Atenção.** Produções que pararam e precisam de uma decisão sua.

O texto do cartão diz a situação em palavras (por exemplo, "Roteiro em revisão"), além da coluna.

## Ações rápidas

No cartão você encontra as ações que fazem sentido para aquela etapa: **Aprovar pauta**, **Abrir Estúdio**, **Tentar de novo** (quando a produção parou) e **Arquivar**. Só aparecem as ações permitidas no estado atual.

## Atualização automática

A Esteira se atualiza sozinha quando uma produção muda de etapa. Você não precisa recarregar a página.

## Atalhos de teclado

- **A:** aprova a pauta do cartão em foco (só cartões de ideia).
- **N:** abre a tela de ideias.
- **G e depois P:** abre a Esteira do projeto atual, de qualquer tela dele. Os dois toques devem vir em até 1 segundo.

Os atalhos não funcionam enquanto você digita em um campo de texto, nem com Ctrl, Alt ou Meta, nem dentro de um diálogo aberto.

**Mover um cartão só com o teclado:** foque o cartão, pressione Espaço para pegá-lo, use as setas para escolher a coluna e Espaço para soltar. Esc cancela. Se a coluna não for permitida, a Esteira explica o motivo.

**Sem arrastar:** use o alternador **Kanban | Lista** no topo da Esteira. A Lista tem as mesmas ações, com seleção por caixa de marcação.

## O que pode dar errado

- **Cartão em "Atenção".** Abra o Estúdio para ver o motivo. A mensagem de falha aparece no cartão como "Parou em" seguido da etapa.
- **Coluna vazia.** Não há produções nessa etapa; gere ideias para começar.
