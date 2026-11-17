---
id: fila
title: Fila de jobs
route: /queue
order: 40
---

# Fila de jobs

A **Fila** mostra o trabalho em andamento e o que está esperando. Cada linha é um job, com o tipo, o status, a capacidade exigida, o backend que está executando e o progresso.

## Filtros

Use os filtros de **Status**, **Capacidade** e **Backend**. Os filtros ficam na própria URL, então você pode salvar ou compartilhar a tela filtrada.

## Atualização em tempo real

A tela se atualiza sozinha quando um job muda de estado. Você não precisa recarregar a página.

## Limites de taxa

O painel **Limites de taxa** mostra, para cada provedor, os tokens disponíveis e o uso do dia. Quando um limite está esgotado, os jobs daquele provedor esperam em vez de falhar.

## Gerar jobs de teste

O botão **Gerar jobs de teste** cria jobs de demonstração (só no perfil de desenvolvimento). Com dois por minuto de limite, o terceiro job espera e aparece com o progresso parado até o limite liberar.
