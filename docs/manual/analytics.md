---
id: analytics
title: Analytics
route: /p/:slug/analytics
order: 32
---

# Analytics

A tela **Analytics** mostra como os vídeos do canal estão indo no YouTube: visualizações, tempo de exibição, retenção e inscritos ganhos. Abra-a pela barra de endereço, em `/p/<canal>/analytics`. Os números são **estimativas do YouTube**, e a tela diz isso em cada cartão.

## Por que os dados chegam depois

O YouTube consolida as métricas com atraso. A própria tela avisa: **"Os dados chegam 2 dias após a publicação."** Um vídeo publicado hoje quase nunca aparece com números hoje.

O app não busca os dados logo após a publicação. Ele mede cada vídeo em três momentos, contados a partir do dia da publicação:

- **D+1:** o primeiro dia inteiro depois da publicação.
- **D+7:** a primeira semana. É a medida usada para os ganhos, os horários e os ganchos.
- **D+28:** o primeiro mês.

Cada medida é gravada uma vez, na janela certa. Por isso um número de D+28 pode demorar mais de um mês para existir. Se o YouTube ainda não consolidou uma janela, ela aparece vazia ou com valores que mudam nos dias seguintes.

## Passo a passo

1. Escolha o **período** no topo: **7 dias**, **28 dias** (padrão) ou **90 dias**. O período vale para a data de publicação dos vídeos.
2. Leia os **quatro cartões**: Visualizações, Tempo de exibição (min), Retenção média e Inscritos ganhos. Cada um mostra a variação em relação ao período anterior.
3. Veja o gráfico **Visualizações por dia de publicação**. Ele mostra em que dias os vídeos do período foram publicados e quanto cada dia rendeu.
4. Leia a seção **Retenção do vídeo mais visto**. Ela mostra a curva de retenção do vídeo com mais visualizações do período e marca as cenas da produção. Abaixo do gráfico, a tabela **Retenção por cena** mostra a retenção no início e no fim de cada cena. A linha com a maior queda é a que merece atenção.
5. Confira a seção **Insights da IA** (veja a próxima seção).
6. Na tabela **Vídeos no período**, clique no cabeçalho **Visualizações**, **Retenção média** ou **CTR** para ordenar.

### Como ler a curva de retenção

A curva mostra, para cada momento do vídeo, a parcela da audiência que ainda está assistindo. Uma queda forte em um ponto indica que o público saiu ali. Use as cenas marcadas para descobrir **o que** estava sendo mostrado nesse momento, e não só **quando** a queda aconteceu.

## Insights da IA e como aplicá-los ao prompt

Os insights são observações que a IA faz a partir da curva de retenção de 7 dias e do áudio do vídeo. Cada insight traz:

- **Evidência:** o dado que sustenta a observação (por exemplo, a cena e a queda).
- **Recomendação:** o que mudar no próximo roteiro.

O app só aceita um insight se ele citar apenas números que estão nos dados. Se a IA inventar um percentual, o insight é descartado.

Para usar um insight:

1. Clique em **Aplicar ao prompt**.
2. Leia a confirmação. O texto entra nas **diretrizes aprendidas** do roteiro longo.
3. Confirme em **Aplicar**. O app cria uma **nova versão** do prompt do roteiro. A versão anterior não muda.
4. O insight passa a mostrar **Aplicado**. Para desfazer, clique em **Desfazer**: a versão anterior volta a ser a ativa.

Os roteiros já gerados não mudam. A diretriz vale para os próximos roteiros longos.

## O que pode dar errado

- **"Ainda não há dados neste período."** Os vídeos são recentes, ou o período não tem publicações. Espere os dados chegarem ou escolha **90 dias**.
- **"Ainda não há insights de retenção."** Os insights precisam da curva de 7 dias e do áudio mestre da produção. Sem eles, a seção fica vazia.
- **Números diferentes do YouTube Studio.** O Studio é a fonte oficial. A tela mostra uma estimativa, que pode defasar por alguns dias.
- **"Não foi possível alterar o prompt."** Tente de novo. A versão anterior do prompt não muda quando a alteração falha.

## Limitações atuais

- **Shorts:** as visualizações de Shorts não são coletadas nesta versão. A tela de Analytics não separa Shorts de vídeos longos.
- **Janelas na tela:** os totais e as comparações do período usam a janela D+7 de cada vídeo (quando ela ainda não existe, o valor mais recente, e a tela diz quantos vídeos usaram esse recurso). A coleta espera 2 dias depois do fechamento da janela, porque o YouTube atrasa os dados. Os dias seguem o fuso do projeto.
- **Retenção de um só vídeo:** a curva é só a do vídeo mais visto do período. Não há comparação entre vídeos na mesma tela.
- **Sem link na barra lateral:** a tela Analytics não aparece no menu. Abra-a pelo endereço `/p/<canal>/analytics`.
