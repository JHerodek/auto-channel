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
5. Clique em **Gerar com IA**. Uma janela mostra o **custo estimado** deste clipe. Confirme para gerar. Sem confirmação, nada é enfileirado.
6. Acompanhe o progresso na **Fila**. Quando terminar, o clipe entra na cena e aparece com o selo **Conteúdo sintético (IA)**.

## Custo e teto mensal

- O custo estimado usa o preço por segundo e a duração do clipe configurados. O Veo cobra só o trecho que vai ser usado.
- Há um **teto mensal**. Quando ele é atingido, o sistema não gera mais clipes pagos nesse mês e a cena volta para o banco de imagens.
- O consumo aparece na tela de uso.

## Conteúdo sintético

Vídeo gerado por IA precisa ser declarado como sintético antes da publicação. O sistema marca essas cenas automaticamente. A conferência de conteúdo sintético aparece na aba **Conformidade**.

## O que pode dar errado

- **Conteúdo bloqueado pelo provedor**: o filtro de segurança recusou o prompt. Reescreva a descrição, sem termos sensíveis, ou use o banco de imagens.
- **Tempo esgotado**: a geração demorou mais que o limite configurado. A geração é cancelada e pode ser tentada de novo.
- **Orçamento estourado**: o teto mensal foi atingido. A cena volta para o banco de imagens. Aumente o teto se quiser.
- **ComfyUI não encontrado**: abra o ComfyUI e confira o endereço no teste de conexão.
