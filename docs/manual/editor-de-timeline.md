---
id: editor-de-timeline
title: Editor de timeline
route: /p/:slug/productions/:id
order: 30
---

# Editor de timeline

![Aba Editor com dois clipes na timeline, tema claro](img/editor-timeline-claro.png)
![Aba Editor com dois clipes na timeline, tema escuro](img/editor-timeline-escuro.png)
O **Editor** (aba do Estúdio) deixa você ajustar o vídeo depois da primeira renderização: aparar e dividir clipes, mover, excluir, adicionar textos, escolher transições e ajustar o volume. O que você vê na prévia é o que será renderizado.

## O que é

- **Régua** com o tempo (M:SS). Clique na régua para levar o cursor até ali. O cursor "gruda" nas bordas dos clipes quando chega perto.
- **Trilhas**: vídeo (os clipes), texto e narração e música (a forma de onda).
- **Inspetor**: mostra o clipe selecionado, com volume (0 a 2) e a transição para o próximo clipe.

Cada ação é salva na hora. O indicador mostra **Salvo · versão N**. Se duas pessoas (ou duas abas) mexerem ao mesmo tempo, a alteração mais antiga é recusada e a tela mostra o motivo: recarregue e refaça.

## Passo a passo

1. Clique em um clipe para selecioná-lo.
2. Para **dividir**, leve o cursor para dentro do clipe e clique em **Dividir no cursor** (ou tecle **S**). A divisão precisa de pelo menos 1 quadro de cada lado.
3. Para **aparar**, arraste a borda do clipe. Solte, e a mudança é enviada uma vez só.
4. Para **mover**, arraste o clipe para outra posição na trilha.
5. Para **excluir**, selecione o clipe e tecle **Delete**. A timeline fecha o buraco automaticamente.
6. Para **adicionar texto**, digite o texto, escolha o estilo (Título, Legenda inferior ou Topo) e clique em **Adicionar texto no cursor**. O texto dura 2 segundos.
7. Para **transição**, selecione um clipe, escolha o tipo e a duração em quadros e clique em **Aplicar transição**.
8. Para **volume**, digite um valor entre 0 e 2 no campo e saia do campo (ou tecle Enter).
9. Para **desfazer** ou **refazer**, use os botões ou **Ctrl+Z** e **Ctrl+Shift+Z**.
10. Para **áudio**, use o painel **Áudio do vídeo**: o volume da trilha, o ducking (o quanto a trilha abaixa quando a narração fala) e os fades de entrada e saída, em segundos. O **Padrão** volta o ducking aos valores iniciais. Na prévia o ducking é aproximado; o resultado fiel aparece no render.
11. Ao **aparar, excluir, mover ou dividir**, a narração acompanha o clipe: o áudio do vídeo é refeito em segundo plano, com a voz e as legendas no lugar certo. O que passar do fim da fala de uma cena fica em silêncio.
12. Para gerar o vídeo final com as edições, use **Renderizar versão editada**. Enquanto houver edição sem render, **Agendar** e **Exportar** ficam recusados, para nunca publicar o vídeo sem as suas mudanças.
13. Para **conferir um trecho** em qualidade final, clique em **Renderizar 5 s a partir do cursor**. O vídeo do trecho aparece quando o render terminar.

## Atalhos

| Tecla | O que faz |
|---|---|
| Espaço | Tocar ou pausar a prévia |
| S | Dividir o clipe no cursor |
| Delete | Excluir o clipe (fecha o buraco) |
| Ctrl+Z | Desfazer |
| Ctrl+Shift+Z | Refazer |
| + / − | Aproximar ou afastar a timeline |
| ← / → | Voltar ou avançar um quadro |
| Alt+← / Alt+→ | Mover o clipe para a esquerda ou para a direita |
| [ / ] | Aparar o início ou o fim em 1 quadro |
| Shift+[ / Shift+] | Aparar o início ou o fim em 1 segundo |

Os atalhos ficam desligados enquanto você digita em um campo de texto.

## O que pode dar errado

- **"Gerando a prévia"**: os proxies 360p e as miniaturas ainda estão sendo feitos em segundo plano. A prévia aparece quando ficarem prontos. Você pode editar mesmo assim.
- **"Ainda não há timeline"**: renderize a produção antes de abrir o editor.
- **"Essa alteração não é possível agora"**: a operação iria contra as regras da timeline (por exemplo, dividir na borda ou aparar mais do que o clipe tem).
- **"A versão editada ainda não foi renderizada"** ao agendar ou exportar: use **Renderizar versão editada** e espere o vídeo ficar pronto.
- **"O áudio mestre não acompanha esta edição"**: o clipe ficou fora da fala da cena dele (por exemplo, depois de uma narração refeita). Recarregue o editor para reaplicar as edições.
- **A prévia não corresponde ao vídeo final**: a prévia usa cópias leves de 360p. Para conferir um trecho com a qualidade final, use **Renderizar 5 s a partir do cursor**.
