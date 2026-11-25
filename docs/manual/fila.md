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

## Agentes de render

Quando o Auto-Channel roda no perfil **híbrido**, a Fila tem a aba **Agentes**. Ela lista os computadores que renderizam segmentos de vídeo para você, com a situação de cada um: **Online**, **Offline** ou **Revogado**.

Para cadastrar um agente, clique em **Novo agente** e dê um nome ao computador (letras minúsculas, números e hífen). Depois da criação, a tela mostra o **token** e a **chave de assinatura** do agente. Esses dados aparecem **uma única vez**: copie-os para o computador do agente antes de marcar "Já guardei estes dados" e fechar. Depois de fechar, não é possível vê-los de novo; se precisar, revogue o agente e crie outro.

Para tirar um agente de uso, clique em **Revogar** e confirme. O agente deixa de receber trabalho e o token para de funcionar. Essa ação não pode ser desfeita.

A lista atualiza sozinha a cada 15 segundos.

## Gerar jobs de teste

O botão **Gerar jobs de teste** cria jobs de demonstração (só no perfil de desenvolvimento). Com dois por minuto de limite, o terceiro job espera e aparece com o progresso parado até o limite liberar.
