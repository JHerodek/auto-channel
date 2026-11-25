---
id: receita
title: Receita
route: /p/:slug/revenue
order: 34
---

# Receita

O **painel de Receita** (`/p/<canal>/revenue`) reúne o que o canal ganhou e quanto custou produzi-lo. A receita vem de três fontes, e o app mostra cada uma com seu nome.

Por padrão, os valores aparecem em **dólares americanos (US$)**, a moeda de referência do painel. O app guarda tudo em US$ e, se você quiser, mostra o painel em **reais (R$)**.

### Ver o painel em reais

Nas **Configurações** do canal, no grupo `revenue`, há dois campos:

- **`display_currency`:** `USD` (padrão) ou `BRL`.
- **`default_fx_rate`:** a taxa padrão, ou seja, quantos reais valem US$ 1 (por exemplo, 5,2).

Com `BRL` e a taxa preenchida, os cartões, os gráficos, a tabela por vídeo e as tabelas para leitor de tela passam a mostrar reais, e o painel informa a taxa usada: "Valores convertidos a R$ 5,2000 por US$ 1". A conversão serve só para **exibição**: os valores guardados continuam em US$.

**A taxa é informada por você.** O app não consulta câmbio, então o painel usa sempre a mesma taxa para todo o período, não a de cada dia. Se escolher `BRL` e deixar a taxa em branco, o painel continua em US$ e mostra um aviso para você informá-la.

## As três fontes

- **YouTube API (estimado):** o app consulta o YouTube todo dia. Esse valor é uma **estimativa**. O YouTube pode revisar a receita por alguns dias.
- **CSV do Studio:** o arquivo exportado do YouTube Studio. É a fonte oficial do YouTube.
- **Lançamento manual:** o que você registra à mão, como afiliados, patrocínios, produtos digitais e associações.

Quando as fontes do YouTube disputam o mesmo dia, o painel usa o **CSV do Studio** no lugar da API, porque o Studio é a fonte oficial. Os lançamentos manuais valem por fluxo: um lançamento de patrocínio não apaga o que o YouTube informou para anúncios.

## Por que os valores do YouTube são estimativas

O YouTube recalcula a receita de cada dia por alguns dias depois de publicá-la. Por isso o app regrava os **últimos 3 dias** a cada coleta. Um número que você viu ontem pode mudar hoje. O painel escreve **"parte estimada pelo YouTube"** nos cartões que têm essa parte.

## Como exportar e importar o CSV do Studio

**No YouTube Studio:**

1. Abra o **YouTube Studio** do canal e vá em **Analytics**, na seção de **Receita**.
2. Escolha o período e use a opção de exportar em **CSV**. Os nomes exatos dos botões podem mudar no Studio.
3. Guarde o arquivo. Ele tem uma linha por dia, e opcionalmente uma linha por vídeo.

**Requisitos do arquivo:**

- Formato **.csv**, com até **5 MB**.
- Colunas de **data** e de **receita estimada (USD)**. Colunas de receita de anúncios, CPM, ID do vídeo e título são opcionais.
- Separador de colunas `,` ou `;` (com `;`, o decimal é `,`).
- Uma linha por data. Se a mesma data aparecer duas vezes, a importação para com erro e indica a linha.
- Linhas de **total** são ignoradas.

**Como importar:** no painel de Receita, clique em **Importar CSV** (também aparece no aviso de canal não monetizado), escolha o arquivo e confira a prévia: linhas lidas, novas, atualizadas, sem mudança, colunas ignoradas e avisos. Só **Confirmar importação** grava.

**Prévia e dedupe:** a importação calcula o que seria gravado antes de confirmar. Reimportar o mesmo arquivo não duplica nada: as linhas iguais voltam como "sem mudança". Um vídeo que não existe no canal gera um aviso e fica de fora.

## Lançamentos manuais

Clique em **Novo lançamento** para registrar um afiliado, patrocínio, produto digital ou associação.

1. Escolha o **fluxo**: **Afiliado**, **Patrocínio**, **Produto digital** ou **Associação**.
2. Informe a **data** e o **valor**.
3. Escolha a **moeda**: **BRL**, **USD** ou **EUR**. O padrão é BRL.
4. Se a moeda não for USD, informe a **taxa**: quantas unidades da moeda valem US$ 1 no dia do lançamento. Exemplo: se US$ 1 vale 5,00 reais, a taxa é 5,00. Se você configurou a taxa padrão (veja **Ver o painel em reais**) e a moeda do lançamento é a moeda de exibição, o campo já vem preenchido; você pode trocar o valor.
5. Opcionalmente, vincule um **vídeo** e, para afiliados, um **link de afiliado** (cadastrado em Estratégia › Monetização). O campo **Tipo de receita** também aceita "Outros". Valores como `1.234` são lidos como 1.234,00 (a tela mostra como o valor foi entendido), e a data não pode ser futura.
6. Clique em **Salvar lançamento**. A tela mostra o equivalente em dólar antes de salvar.

**Regras:**

- Só **um lançamento por fluxo e por dia**. Se você já lançou um patrocínio no dia 10, não dá para lançar outro patrocínio no mesmo dia. O app recusa o segundo com erro.
- O fluxo **Outros** não é aceito à mão. Ele é calculado pelo YouTube.
- **A taxa é sua.** O app não consulta câmbio. Use a taxa do dia do lançamento.

**Lançamento sem taxa:** se a moeda não é USD e a taxa não foi informada, o lançamento não entra nos totais. O painel avisa: "Há lançamentos sem valor em USD (falta a taxa de câmbio)."

**Editar ou apagar um lançamento:** logo abaixo dos gráficos, a lista **Lançamentos manuais** mostra o valor na moeda original, a data, o tipo e, quando houver, o link e o vídeo. Clique em **Editar** para abrir o mesmo formulário já preenchido, mude o que precisar e clique em **Salvar lançamento**. Clique em **Excluir** e confirme para apagar o lançamento; essa ação não pode ser desfeita. O painel e a Visão Geral se atualizam em seguida. A lista traz só os lançamentos manuais: a receita que veio do YouTube (API ou CSV do Studio) não se edita nem se apaga aqui, e o app recusa a tentativa.

## Como ler o painel

Escolha o período: **Este mês**, **90 dias** ou **12 meses**.

- **Receita:** total do período. A tela mostra a parte estimada pelo YouTube.
- **RPM:** receita por mil visualizações dos vídeos do período. É uma **aproximação**: a receita do período dividida pelas visualizações dos vídeos publicados nele.
- **CPM:** receita de anúncios por mil impressões de anúncio. Hoje aparece **"sem dados"** para todos os canais, porque o app ainda não coleta as impressões de anúncio (veja **Limitações**).
- **Receita por vídeo:** a receita do período dividida pelo número de vídeos publicados no período. Também é uma aproximação.
- **Custos:** o gasto com IA e APIs do projeto no período, vindo do registro de uso.
- **Margem:** receita menos custos. Pode ser negativa (prejuízo).

Abaixo dos cartões ficam o gráfico **Receita por dia, por fonte**, o gráfico **Receita × custo por mês** e a tabela **Receita por vídeo**.

## Canal não monetizado

Se o YouTube recusa a coleta porque o canal está fora do YPP, o painel mostra: "Canal ainda não monetizado: os anúncios não aparecem aqui." Os cartões de RPM e CPM somem. Afiliados, patrocínios e produtos continuam funcionando. Lance-os normalmente.

Para entender o estágio do canal no YPP, veja **Estratégia › Monetização**.

## O que pode dar errado

- **"Sem dados de receita ainda":** a coleta diária ainda não rodou para o projeto. Espere a primeira coleta ou faça um lançamento manual.
- **"Não foi possível carregar a receita":** tente de novo. Se continuar, confira se o canal do YouTube está conectado.
- **Erro ao salvar um lançamento:** a regra de um lançamento por fluxo e dia pode ter sido violada. Veja a seção **Regras** acima.
- **Totais diferentes do Studio:** o painel pode estar com a estimativa da API, ou o CSV não foi importado. Compare as datas.

## Limitações atuais

- **Moeda e taxa de exibição sem tela própria:** o grupo `revenue` das Configurações ainda não tem uma página dedicada na interface; hoje os dois campos são definidos pelas configurações do app, não por um formulário de Receita.
- **CPM sem dados:** o app não coleta impressões de anúncio, então o CPM mostra "sem dados".
- **Sem link na barra lateral:** o painel não aparece no menu. Chegue a ele pela **Visão Geral**, no cartão do canal (**ver painel de receita**), ou pelo endereço `/p/<canal>/revenue`.
