---
id: editor-de-timeline
title: Editor de timeline
route: /p/:slug/productions/:id
order: 30
---

# Editor de timeline

![Aba Editor com dois clipes na timeline, tema claro](img/editor-timeline-claro.png)
![Aba Editor com dois clipes na timeline, tema escuro](img/editor-timeline-escuro.png)
O **Editor** (aba do Estúdio) deixa você ajustar o vídeo depois da primeira renderização: aparar e dividir clipes, mover, excluir, adicionar e editar textos, escolher transições e ajustar o volume. A prévia do editor é uma **aproximação** feita com cópias leves; para ver o resultado fiel de um trecho, use **Renderizar trecho…**.

## O que é

- **Régua** com o tempo (M:SS). Clique na régua para levar o cursor até ali.
- **Cursor**: uma linha única que cruza a régua e todas as trilhas. Arraste a alça dele na régua, ou foque a alça (Tab) e use as setas.
- **Marcadores de cena**: um botão por cena, logo abaixo da régua ("Cena 1", "Cena 2"…). Clique para levar o cursor ao início da cena.
- **Trilhas**: vídeo (os clipes, com miniaturas quando a prévia está pronta), texto e narração e música (a forma de onda).
- **Junções**: entre dois clipes vizinhos aparece um botão **＋** (sem transição) ou um losango **◆** (com transição). É por ele que você escolhe a transição.
- **Inspetor**: mostra o clipe selecionado, com a duração e o volume (0 a 2).
- **Versões**: ao lado de "Salvo · versão N", o detalhe **Versões** lista as versões salvas do rascunho, com a data e a marca "atual". O editor congela uma versão sozinho a cada 10 edições ou quando você para de editar por 30 s (autosave), e o indicador mostra quando foi a última. Se uma ação for recusada, o motivo aparece em vermelho, num aviso separado.
- **Faixa de conflitos**: depois de um novo render, edições que não couberam aparecem numa faixa com texto e ações. Uma cena travada na aba Cenas nunca é trocada por uma versão reescrita: se ela voltou diferente, as edições dela aparecem na faixa em vez de irem para outra cena. Ao **Descartar avisos**, o foco volta para a timeline.

Cada ação é salva na hora. Se você fizer várias ações em sequência, elas entram numa fila e são enviadas uma a uma, sem perder nenhuma. Se outra aba mexer na timeline ao mesmo tempo, a tela avisa ("A timeline mudou em outro lugar"), recarrega a versão mais recente e você refaz a alteração.

## Passo a passo

1. Clique em um clipe para selecioná-lo.
2. Para **dividir**, leve o cursor para dentro do clipe e clique em **Dividir no cursor** (ou tecle **S**). A divisão precisa de pelo menos 1 quadro de cada lado.
3. Para **aparar**, arraste a borda do clipe. Perto de uma borda de outro clipe ou de um texto, a borda "gruda" e aparece uma linha tracejada. Solte, e a mudança é enviada uma vez só. Com o clipe selecionado, **[** e **]** aparam o início e o fim. Se o corte for impossível (o clipe ficaria com menos de 1 quadro ou passaria do começo ou do fim do vídeo de origem), a tela mostra o motivo e nada é enviado.
4. Para **mover**, arraste o clipe para outra posição na trilha. Uma linha mostra onde ele será inserido. Pelo teclado: com o clipe em foco, tecle **M** para pegá-lo, use as setas para escolher a posição, **Espaço** ou **Enter** para soltar e **Esc** para cancelar. Um leitor de tela anuncia a posição. **Alt+←** e **Alt+→** movem o clipe selecionado uma posição de cada vez.
5. Para **excluir**, selecione o clipe e tecle **Delete** (ou use **Excluir clipe**). A timeline fecha o buraco automaticamente. Se o clipe tem transição ligada ou textos sobre o trecho, a tela pede confirmação antes. Dá para desfazer com **Ctrl+Z**.
6. Para **adicionar texto**, digite o texto (até 80 caracteres), escolha o estilo pela miniatura (Título, Legenda inferior ou Topo) e clique em **Adicionar texto no cursor**. O texto dura 2 segundos e começa no cursor. As cores vêm do kit de marca do projeto; não há seletor de cor. No vídeo, a **Legenda inferior** sai sobre uma faixa escura semitransparente, e o texto aparece e some suavemente só no começo e no fim, mesmo quando atravessa vários clipes. O texto sai exatamente como digitado: chaves e barras invertidas aparecem no vídeo, sem virar formatação.
7. Para **editar um texto**, clique nele na trilha de texto. No painel **Texto selecionado**, troque o texto ou o estilo e clique em **Aplicar alterações**. A edição é uma operação só: o texto muda no mesmo lugar e com a mesma duração, e **Ctrl+Z** desfaz. Para mudar a duração, arraste as bordas do texto. Para mover, arraste o bloco (ele também gruda nas bordas), ou use **←/→** (1 quadro) e **Shift+←/→** (1 segundo) com o texto em foco. **Delete** exclui o texto em foco.
8. Para **transição**, clique no **＋** ou no **◆** da junção. Escolha o tipo e a duração em quadros (15 por padrão, meio segundo) e clique em **Aplicar transição**. A duração máxima é a metade do menor dos dois clipes; acima disso o botão fica desabilitado e a tela diz o limite. A transição consome quadros do fim do clipe da esquerda e do início do da direita, e a tela avisa quantos. Na trilha, ela aparece como um bloco hachurado com o rótulo ("Esmaecer 0,5 s"). A narração acompanha: no mesmo trecho, a voz do clipe da esquerda se mistura suavemente com a do clipe da direita, sem salto, e a duração do vídeo não muda. Para remover, escolha **Sem transição**.
9. Para **volume**, digite um valor entre 0 e 2 no campo do clipe e saia do campo (ou tecle Enter). Na prévia, o navegador não passa de 100%.
10. Para **desfazer** ou **refazer**, use os botões ou **Ctrl+Z** e **Ctrl+Shift+Z**.
11. Para **áudio**, use o painel **Áudio do vídeo**: o volume da trilha, o ducking (o quanto a trilha abaixa quando a narração fala) e os fades de entrada e saída, em segundos. Os controles mostram o valor em texto enquanto você mexe, e a alteração só é enviada quando você solta o controle (ou sai do campo). O **Padrão** volta o ducking aos valores iniciais. Na prévia o ducking é aproximado; o resultado fiel aparece no render.
12. Para **tocar a prévia**, use **Tocar** ou a tecla **Espaço**. O áudio da narração marca o tempo, e o cursor acompanha. Textos aparecem sobre o vídeo com a nota "prévia aproximada".
13. Ao **aparar, excluir, mover ou dividir**, a narração acompanha o clipe: o áudio do vídeo é refeito em segundo plano, com a voz e as legendas no lugar certo. O que passar do fim da fala de uma cena fica em silêncio.
14. Para gerar o vídeo final com as edições, use **Renderizar versão editada**. Enquanto houver edição sem render, **Agendar** e **Exportar** ficam recusados, para nunca publicar o vídeo sem as suas mudanças.
15. Para **conferir um trecho** em qualidade final, **arraste na régua** para marcar o trecho (até 10 s; ele fica destacado) e clique em **Renderizar trecho…**. No diálogo, ajuste **Início** e **Fim** em segundos se precisar (também é o jeito de escolher o trecho pelo teclado); sem seleção, o padrão é 5 s a partir do cursor. Lembre que é uma **prévia fiel**: usa o mesmo compilador do render final. O diálogo mostra o progresso e, quando o render terminar, o vídeo do trecho.

## Atalhos

| Tecla | O que faz |
|---|---|
| Espaço | Tocar ou pausar a prévia (com um botão em foco, Espaço ativa o botão) |
| L | Tocar |
| K | Pausar |
| J | Voltar 1 segundo |
| S | Dividir o clipe no cursor |
| Delete | Excluir o clipe ou o texto selecionado |
| Ctrl+Z | Desfazer |
| Ctrl+Shift+Z | Refazer |
| + / − | Aproximar ou afastar a timeline |
| Ctrl + roda do mouse | Aproximar ou afastar a timeline |
| ← / → | Voltar ou avançar um quadro |
| Shift+← / Shift+→ | Voltar ou avançar 1 segundo |
| Alt+← / Alt+→ | Mover o clipe para a esquerda ou para a direita |
| [ / ] | Aparar o início ou o fim do clipe em 1 quadro |
| Shift+[ / Shift+] | Aparar o início ou o fim do clipe em 1 segundo |
| M (no clipe em foco) | Pegar o clipe para mover pelo teclado |
| ← / → / Home / End (na alça do cursor) | Mover o cursor 1 quadro, ou ir ao início ou ao fim |

Os atalhos ficam desligados enquanto você digita em um campo de texto e enquanto um diálogo está aberto. Segurar a tecla não repete a ação.

## O que pode dar errado

- **"Gerando a prévia"**: os proxies 360p e as miniaturas ainda estão sendo feitos em segundo plano; uma barra mostra o andamento. A prévia aparece quando ficarem prontos. Você pode editar mesmo assim.
- **"Ainda não há timeline"**: renderize a produção antes de abrir o editor. Se o problema foi de conexão, use **Tentar de novo**.
- **"A timeline mudou em outro lugar"**: outra aba ou pessoa salvou antes. A tela já recarregou a versão mais recente; refaça a alteração.
- **"Essa alteração não é possível agora"** ou uma mensagem de limite (por exemplo, dividir na borda, aparar mais do que o clipe tem): a operação iria contra as regras da timeline.
- **Texto fora do lugar depois de excluir um clipe**: os textos têm posição própria e não acompanham o fechamento do buraco. Arraste o texto de volta.
- **A prévia não corresponde ao vídeo final**: a prévia usa cópias leves de 360p e uma aproximação dos textos e do áudio. Para conferir um trecho com a qualidade final, use **Renderizar trecho…**.
- **"A versão editada ainda não foi renderizada"** ao agendar ou exportar: use **Renderizar versão editada** e espere o vídeo ficar pronto.
- **"O áudio mestre não acompanha esta edição"**: o clipe ficou fora da fala da cena dele (por exemplo, depois de uma narração refeita). Recarregue o editor para reaplicar as edições.
