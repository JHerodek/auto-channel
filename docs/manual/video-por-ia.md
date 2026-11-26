---
id: video-por-ia
title: Vídeo por IA
route: /p/:slug/productions/:id
order: 31
---

# Vídeo por IA

![Aba Cenas com a origem Vídeo por IA, tema claro](img/cenas-ia-claro.png)
![Aba Cenas com a origem Vídeo por IA, tema escuro](img/cenas-ia-escuro.png)
O **vídeo por IA** gera um clipe novo para uma cena, em vez de buscar um no banco de imagens. Ele fica **desligado por padrão**. Para ligar, vá em *Configurações › Vídeo por IA*.

## O que é

Há dois provedores:

- **ComfyUI (local):** roda na sua máquina, com a sua placa de vídeo. Não cobra por clipe. Precisa de uma GPU com memória de vídeo suficiente (recomendado 8 GB ou mais).
- **Veo (pago):** roda no Google, cobrado por segundo de vídeo gerado. Só é usado se você ligar e informar o modelo.

A ordem de preferência é **ComfyUI → Veo → stock**: se nenhum provedor estiver disponível, a cena usa o banco de imagens.

## Passo a passo

1. Em *Configurações › Vídeo por IA*, digite o endereço do ComfyUI e clique em **Testar conexão**. A tela mostra a GPU, a memória livre e avisos.
2. Se aparecer **VRAM abaixo de 8 GB**, o vídeo pode falhar ou demorar. Você ainda pode salvar.
3. Na aba **Cenas**, escolha **Vídeo por IA** em **Origem do visual**.
4. Escreva a descrição do vídeo no campo **Descrição do vídeo para a IA**.
5. Clique em **Gerar com IA**. O sistema calcula o custo no servidor e uma janela mostra o **custo estimado** deste clipe, o provedor e quanto você já gastou no mês em relação ao teto. Se o clipe passar do teto, a janela avisa e o servidor recusa a geração. Confirme para gerar: o valor confirmado vai junto com o pedido e, se o preço mudar nesse meio tempo, o servidor pede para confirmar de novo. Sem confirmação, nada é enfileirado.
6. Acompanhe o progresso na **Fila**. Quando terminar, o clipe entra na cena e aparece com o selo **Conteúdo sintético (IA)**.

## Custo e teto mensal

- O custo estimado é calculado pelo servidor com o preço por segundo do Veo e a duração do clipe. O Veo cobra só o trecho que vai ser usado. O ComfyUI aparece com custo zero.
- Há um **teto mensal**. Quando ele é atingido, o sistema não gera mais clipes pagos nesse mês e a cena volta para o banco de imagens.
- O consumo aparece na tela de uso.

## Regra automática

Em *Configurações › Vídeo por IA*, a seção **Regra automática de vídeo por IA** escolhe quais partes do vídeo (gancho, resumo, chamada final) podem virar vídeo por IA sozinhas. O interruptor **Permitir Veo automático (gasta dinheiro)** vem desligado: sem ele, o Veo só entra quando você manda, cena a cena. Ao ligar, uma janela explica o risco e mostra o teto mensal, e você precisa confirmar. Clique em **Salvar regra** para valer.

## Conteúdo sintético

Vídeo gerado por IA precisa ser declarado como sintético antes da publicação. O sistema marca essas cenas automaticamente. A conferência de conteúdo sintético aparece na aba **Conformidade**.

## O que pode dar errado

- **Conteúdo bloqueado pelo provedor**: o filtro de segurança recusou o prompt. Reescreva a descrição, sem termos sensíveis, ou use o banco de imagens.
- **Tempo esgotado**: a geração demorou mais que o limite configurado. A geração é cancelada e pode ser tentada de novo.
- **Orçamento estourado**: o teto mensal foi atingido. A cena volta para o banco de imagens. Aumente o teto se quiser.
- **ComfyUI não encontrado**: abra o ComfyUI e confira o endereço no teste de conexão.
