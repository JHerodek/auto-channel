---
id: estrategia
title: Estratégia
route: /p/:slug/strategy
order: 33
---

# Estratégia

A **Estratégia** reúne as ferramentas que ajudam a escolher **o que** publicar, **quando** e **como** monetizar. Ela tem quatro abas, com links no topo da página: **Palavras-chave** (`/p/<canal>/strategy`), **Horários** (`/p/<canal>/strategy/posting-times`), **Ganchos e CTAs** (`/p/<canal>/strategy/hooks`) e **Monetização** (`/p/<canal>/strategy/monetization`).

Os **melhores horários** existem como cálculo, mas a tela própria não está ligada (veja **Melhores horários** abaixo).

## Palavras-chave

1. Digite o **tema** no campo (de 2 a 120 caracteres, como "sono profundo").
2. Clique em **Pesquisar**. O app lista os termos ranqueados.
3. Leia as colunas: **Pontuação**, **Popularidade** e **Fontes**. Um termo marcado como **Já existe em um título** aparece no título de algum vídeo encontrado na pesquisa. A **Popularidade** pode aparecer como "—" quando a fonte não a informa.
4. Para transformar um termo em ideia, clique em **Criar ideia**. A ideia aparece em **Ideias**.

Quando ainda não há pesquisa, a tela mostra **Nenhuma pesquisa ainda** com o botão **Buscar palavras-chave**. Ele faz a mesma busca do botão **Pesquisar**, usando o tema digitado; se o campo estiver vazio ou inválido, a tela avisa e leva o cursor até ele.

Os termos vêm de duas fontes:

- **IA:** sugere termos a partir do tema. Não tem custo de cota.
- **YouTube:** usa a busca do YouTube e custa **100 unidades da cota diária** por pesquisa. A cota zera à meia-noite do fuso do Pacífico. Se a cota acabar, a pesquisa sai só com a IA.

A tela informa se a fonte do YouTube está ligada. O canal que não tem conta do YouTube conectada pula essa fonte, e a tela avisa.

## Melhores horários

O cálculo mede, para cada dia da semana e hora local do canal, a **média de visualizações em D+7** dos vídeos publicados ali. Cada célula precisa de pelo menos **2 vídeos** para ter cor. Célula sem vídeo mostra "sem dados", nunca zero.

Enquanto o canal não tem dados próprios, o app usa o **padrão do nicho**: horários de início entre 12h e 15h e entre 18h e 21h, em dias úteis. O canal passa a usar os próprios dados quando tem **8 vídeos** e **28 dias** de histórico.

As sugestões aparecem na etapa de **aprovação final** da produção, no Estúdio, junto com a data de agendamento. O texto indica se a sugestão vem dos seus dados ou do padrão do nicho.

**Limitação:** a tela de Melhores horários com o heatmap não tem rota nesta versão. Para ver o mapa de horários, você precisa do cálculo, que hoje só aparece como sugestão no Estúdio.

## Ganchos e CTAs

O **gancho** é a cena de abertura do roteiro. O **CTA** é a cena de chamada para ação. O app classifica cada gancho em um dos quatro tipos:

- **Pergunta**
- **Estatística**
- **História**
- **Afirmação** (o que não se encaixa nos outros três)

A tabela mostra, para cada tipo, quantos vídeos usaram ele, a **visualização média** e a **retenção aos 15 segundos**. Um tipo só mostra média com pelo menos **3 vídeos**. Abaixo disso, aparece "Poucos dados (2 de 3)", e o número de vídeos.

Para usar um tipo como orientação, clique em **Usar como diretriz**. O próximo roteiro longo passa a preferir ganchos desse tipo. A tela confirma com a mensagem "Diretriz aplicada".

A seção **Melhores exemplos** lista os vídeos com a maior visualização média.

## Monetização (YPP)

O YouTube Partner Program (YPP) libera os anúncios e a receita do canal quando o canal atinge os limites. A tela mostra em que estágio o canal está.

**Os limites padrão** são:

- **1.000 inscritos**;
- **4.000 horas** de exibição pública nos últimos 12 meses; **ou**
- **10 milhões** de visualizações de Shorts nos últimos 90 dias.

Esses limites ficam na configuração `strategy` (campos `ypp_*`). Nesta versão, não há tela para editá-los.

Cada limite aparece como barra de progresso, com o rótulo em texto (por exemplo, "42% (420 de 1.000)"). A previsão usa o ritmo dos últimos 28 dias. Se o ritmo não for positivo, a tela diz que não há previsão.

**Aviso importante:** o número de inscritos e de horas vem da API do YouTube e é **estimativa**. O YouTube conta só a exibição pública. Para decidir, use o **YouTube Studio**, que é a fonte oficial.

Quando os critérios de vídeo longo são atingidos, a tela mostra "prepare a solicitação no Studio". A solicitação é feita pelo próprio Studio, não pelo app.

Clique em **Coletar agora** para buscar os dados do canal. A coleta entra na fila. Atualize a página depois de alguns minutos.

### Links de afiliado

Na mesma tela, em **Links de afiliado**, você cadastra links com:

- **Nome** e **URL** (precisa começar com `https://` e não pode ter usuário ou senha na URL);
- **Rede** (opcional) e **Tags**, separadas por vírgula (opcional);
- **Aviso de divulgação** (obrigatório).

O aviso é obrigatório. Sem ele, o link não é aceito. Os links ativos entram na descrição do vídeo, junto com o aviso, quando a descrição é gerada no SEO. Um link sem URL válida ou sem aviso fica de fora.

Cada linha da lista tem os botões **Editar**, **Desativar** (ou **Ativar**) e **Excluir**. **Editar** abre o mesmo formulário com os dados do link (nome, URL, rede, tags e aviso de divulgação); clique em **Salvar alterações** ou em **Cancelar**. A URL editada também precisa começar com `https://`, e uma URL `http://` mostra um erro sem enviar nada. Links novos ficam ativos por padrão. A coluna **Ativo** mostra Sim ou Não.

## O que pode dar errado

- **"Nenhuma conta do YouTube conectada"** (em Palavras-chave): conecte a conta do YouTube na seção **Contas** das configurações do projeto. Sem isso, a fonte do YouTube é pulada.
- **Palavras-chave sem resultado:** o tema pode ser muito específico. Tente um tema mais amplo.
- **"Poucos dados"** em Ganchos: o tipo ainda tem menos de 3 vídeos. Espere mais publicações.
- **"Ainda não há dados do canal"** em Monetização: clique em **Coletar agora** e espere a fila.
- **Limite de link inválido:** confira se a URL começa com `https://` (sem usuário nem senha) e se o aviso de divulgação está preenchido.

## Limitações atuais

- **Sem links entre as telas:** Palavras-chave, Ganchos e Monetização não aparecem no menu nem se ligam entre si. Use o endereço de cada uma.
- **Heatmap de horários sem tela:** os horários aparecem só como sugestão no Estúdio.
- **Fonte do YouTube em palavras-chave:** a busca do YouTube devolve títulos de vídeos relevantes, não sugestões de busca. Os termos são tirados desses títulos.
- **Chave de configuração:** a fonte do YouTube em palavras-chave é ligada e desligada pela configuração `strategy.youtube_suggest`. Não há campo para isso na interface.
- **Conferência do YPP pendente:** os limites padrão ainda **não foram conferidos** na página oficial do YPP (a tela mostra "pendente"). Confirme antes de planejar com base neles. Quando o canal esconde a contagem de inscritos, a tela avisa e o progresso e a previsão usam só as horas de exibição.
- **Insights vazios (em Analytics):** a tela mostra "Ainda não há insights de retenção" e explica que eles aparecem depois que o vídeo completa 7 dias (D+7) e a curva de retenção é coletada. Não há botão: não há nada a fazer além de esperar.
