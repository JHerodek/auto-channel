---
id: solucao-de-problemas
title: Solução de problemas
route: /help/solucao-de-problemas
order: 45
---

# Solução de problemas

Cada problema abaixo tem o sintoma, o que ele significa e a ação que resolve.

## A narração não é gerada

**Sintoma:** a produção para e a mensagem diz "escolha um perfil de voz padrão".
**O que significa:** o projeto não tem uma voz padrão.
**O que fazer:** em **Configurações › Vozes**, crie um perfil e marque-o como padrão. Depois use **Tentar de novo** no Estúdio.

## O render falhou

**Sintoma:** a produção para em "Produzindo", com falha no render.
**O que significa:** um trecho do vídeo não pôde ser montado. Pode ser falta de espaço, um arquivo de mídia danificado ou uma duração que não bateu entre vídeo e áudio.
**O que fazer:** confira o espaço em **Configurações › Armazenamento**. Depois use **Tentar de novo**. Se a falha continuar, gere a narração de novo com **Regenerar narração**.

## O áudio e o vídeo ficaram com duração diferente

**Sintoma:** o render falha com um aviso de duração.
**O que significa:** o app recusou o vídeo para não publicar um arquivo com som e imagem dessincronizados.
**O que fazer:** use **Tentar de novo**. A produção é refeita sem entregar o arquivo com defeito.

## O disco está cheio

**Sintoma:** novas gerações de mídia ficam esperando, e a tela de armazenamento mostra "Cheio".
**O que fazer:** em **Configurações › Armazenamento**, use **Limpar cache de mídia**. O app mostra antes quanto espaço vai liberar e pede confirmação. O cache é recriado quando precisar; roteiros, narrações e metadados não são apagados.

## A conta do YouTube foi desconectada

**Sintoma:** a publicação para em "Tentar de novo" com aviso de token revogado.
**O que significa:** o Google revogou o acesso, geralmente porque você removeu a permissão na sua conta.
**O que fazer:** reconecte a conta do canal e tente a publicação de novo. O mesmo vale se você mesmo desconectou a conta pelo Estúdio: a publicação falha com "a conta do YouTube foi desconectada" até a reconexão.

## A cota do YouTube acabou

**Sintoma:** a publicação mostra "cota diária esgotada; reagendado para …".
**O que fazer:** nada. O app envia no horário indicado. Se preferir, exporte o vídeo para publicar à mão.

## A conformidade bloqueia a publicação

**Sintoma:** os botões de agendar e exportar ficam desabilitados.
**O que fazer:** abra a aba **Conformidade**, responda às perguntas e confira os itens marcados como bloqueio.

## O roteiro está fora das regras

**Sintoma:** o roteiro não é aceito, com um aviso sobre duração ou tamanho das narrações.
**O que fazer:** use **Regenerar roteiro**, ou ajuste as cenas indicadas e salve uma nova versão.

## A página não carrega ou mostra erro de conexão

**Sintoma:** a tela mostra "Não foi possível carregar".
**O que fazer:** confira se o app continua aberto e tente de novo. Se o problema continuar, feche e abra o app. O login exige a senha quando estiver ligado.

## A prévia do editor ainda não aparece

Os proxies (cópias leves) e as miniaturas são gerados em segundo plano, com prioridade baixa. Enquanto a mensagem "Gerando a prévia" aparecer, você pode editar normalmente. Se ela não sumir por muito tempo, veja a Fila: se o trabalho de prévia falhou, ele pode ser tentado de novo.

## A edição foi recusada

A tela mostra o motivo. Os casos mais comuns são: dividir na borda de um clipe (é preciso 1 quadro de cada lado), aparar além do que o clipe tem, ou um volume fora de 0 a 2. Se a timeline mudou em outra aba, recarregue a página e refaça a alteração.

## O trecho não termina

Um trecho enfileirado aparece como "Renderizando o trecho…" até o render terminar. Se ficar parado, veja a Fila. Se aparecer "O render do trecho falhou", tente de novo; o trecho é um render de prévia e não afeta o vídeo final.
## A publicação ficou privada

No TikTok, enquanto o app não tiver a auditoria do TikTok, todo post sai como privado (só você vê). **Ação:** o aviso aparece na conta e na tela Publicações. Quando a auditoria for aprovada, os posts seguintes saem públicos.

## Cota esgotada

A conta atingiu o limite de publicações do período. **Ação:** nada a fazer. A publicação fica reagendada para o primeiro horário liberado, com o aviso na linha. Para ver quando a cota reinicia, olhe a barra de cota na tela Publicações.

## A conta aparece como revogada

A rede recusou o acesso (o token expirou ou você removeu o app da conta). **Ação:** na tela de Configurações do Projeto › Contas conectadas, conecte o canal de novo (**Conectar o YouTube**). Depois, use **Tentar de novo** nas publicações que falharam. Para as outras redes, a reconexão aparece quando elas estiverem disponíveis.

## O Instagram recusou o vídeo

O Instagram não aceitou o arquivo. Os motivos mais comuns são proporção que não é 9:16, duração fora da faixa aceita e legenda acima de 2200 caracteres. **Ação:** a tela mostra o motivo. Ajuste o vídeo ou a legenda e tente de novo. Se a mensagem falar em permissão, o app precisa de revisão da Meta.
