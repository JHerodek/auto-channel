# ADR-019: O editor remonta o áudio mestre a partir dos clipes

- **Status:** Aceito
- **Data:** 24/11/2026
- **Relacionados:** ADR-004 (render), F3-T11a a F3-T21 (editor de timeline)

## Contexto

O render segue o ADR-004: áudio mestre primeiro, grade de quadros medida nele e vídeo com
exatamente os quadros do áudio (±1 quadro). O editor de timeline (F3) muda duração e ordem dos
clipes (aparar, excluir, mover, dividir), mas o áudio mestre continuava sendo a narração inteira,
na ordem do roteiro. Resultado:

- aparar ou excluir mudava o total de quadros e o render falhava com `render.av_drift` (ou o
  trecho com `timeline.audio_mismatch`);
- mover deixava a duração igual, mas a voz e as legendas ficavam fora do lugar;
- o render final nem lia o rascunho: só o "renderizar trecho" passava `draft_id`, então cortes,
  textos, transições e ordem não chegavam ao MP4 que é aprovado e publicado.

Havia duas saídas: bloquear as operações que mudam duração ou ordem, ou fazer o áudio seguir os
clipes. **Decisão do usuário: o áudio segue os clipes; nenhuma dessas operações é bloqueada.**

## Decisão

1. **Cada clipe vira uma peça do mestre.** A peça é o trecho `[scene_offset, scene_offset +
   frame_count)` da narração da cena do clipe, em quadros. `scene_offset` é a posição do clipe
   dentro da cena: aparar o início soma o delta; a 2ª metade de uma divisão começa onde a 1ª
   termina. O que passa do fim da narração vira silêncio. O tamanho de cada peça segue a grade
   cumulativa (`round(quadro x 48000 / fps)`), então o mestre tem **exatamente** os quadros da
   timeline e o invariante vídeo = áudio do ADR-004 vale por construção. As fronteiras são medidas
   de novo nas peças (amostras), não calculadas.
2. **O corte é por amostra**, no WAV normalizado de cada cena (sem reencode); a mixagem
   (`sidechaincompress`, fades, `loudnorm`) é a mesma de antes, sobre as peças.
3. **O job lê o rascunho atual quando roda.** O `audio.master` não recebe a mixagem no payload:
   um pedido antigo na fila nunca grava um estado já desfeito. `audio_masters.mix_params` guarda
   `base_scenes` (cenas e quadros da narração atual), `narration_key` e `edit` (o resumo do que o
   documento pede: ajustes, volumes e peças; `pieces = null` quando o documento não mudou duração
   nem ordem, e aí o mestre é a narração base).
4. **Quem dispara.** Toda mudança do documento (operação, desfazer, refazer, restaurar, aplicar
   conflito, *rebase*) compara a mixagem derivada com `mix_params["edit"]` e enfileira o
   `audio.master` só se mudou. A chave de idempotência inclui o carimbo do mestre atual
   (`updated_at`), então voltar a uma mixagem já feita (A→B→A) gera job novo. Edição que o mestre
   não consegue seguir é recusada já no `POST /ops` (422 `timeline.audio_unplannable`).
5. **Render final pela versão editada.** O `timeline.build` sem `draft_id` usa o rascunho atual
   da variante. Se o mestre ainda não segue o documento, o job pede o `audio.master` e monta quando
   ele terminar; o trecho espera (adiado) enquanto a remontagem está na fila. O render grava
   `timeline_draft_id`. Ação nova: `POST …/timeline/actions/render` ("Renderizar versão editada").
   Renders feitos do próprio rascunho não contam como base nova do *rebase*.
6. **Rascunho velho.** O documento guarda as `base_scenes` do render de onde nasceu. Se a narração
   mudou depois (outras cenas ou durações), o rascunho não manda no mestre nem no final: o final
   sai do roteiro e o editor mostra o *rebase* ao abrir e o grava na primeira escrita (F3-T20; ver a atualização sobre o `GET` abaixo). Clipe trocado na cena depois da
   edição entra no lugar do antigo, mantendo cortes e posições.
7. **Publicação.** Agendar e exportar recusam (409 `timeline.edited_render_pending`) enquanto há
   edição que ainda não virou render, para nunca publicar o vídeo sem as edições.

## Consequências

- Aparar, excluir, mover e dividir funcionam no render final, com voz e legendas no lugar.
- Cada operação que muda duração ou ordem refaz só o áudio (segundos de FFmpeg); o vídeo continua
  com o cache por segmento (hash independente de posição). O render final é pedido pelo usuário.
- Transições fazem *crossfade* de áudio com a duração da transição (ver a atualização abaixo); corte sem transição continua seco.
- Os mestres antigos (sem `base_scenes`) continuam válidos; o primeiro `audio.master` depois da
  mudança refaz a mixagem uma vez, porque o `content_hash` passou a cobrir os campos novos.

## Atualização (25/11/2026): crossfade de áudio nas transições

A primeira versão cortava a narração seco na fronteira das peças mesmo com transição de vídeo, e a
voz saltava sob o *xfade*. Agora cada transição do documento (`set_transition`, `d` quadros, par)
vira *crossfade* de áudio da mesma duração, alinhado com o segmento de junção do vídeo
(`render/junctions.py`):

- a janela é `[F - d/2, F + d/2)` na grade cumulativa de amostras, com `F` o quadro da fronteira;
  a peça de saída é cortada com `S(F + d/2) - S(F)` amostras a mais (a narração da cena continua,
  ou silêncio) e a de entrada com `S(F) - S(F - d/2)` a menos no início (idem);
- a mixagem junta as duas com `acrossfade=ns=<sobreposição>:c1=tri:c2=tri` (ganho linear); a
  sobreposição é a soma das duas sobras, então o mestre continua com exatamente os quadros da
  timeline (vídeo = áudio, ADR-004). As fronteiras são medidas nos arquivos das peças, descontadas
  as sobras;
- `edit.crossfades` (quadros por junção) entra no resumo do documento só quando há transição, e
  com transição o mestre é sempre por peças. `mix_params.crossfade` guarda a receita (curva e
  alinhamento) e entra no `content_hash`. Mudar, criar ou remover uma transição muda a mixagem
  derivada e pede o `audio.master`; documento sem transição tem o mesmo resumo de antes e não é
  remixado.

## Atualização (25/11/2026): o `GET` da timeline não grava

O `GET …/timeline` criava o rascunho na primeira abertura e gravava o *rebase* (versão nova) como
efeito colateral. Um `GET` que escreve muda a versão por baixo do editor e contradiz a convenção
da API (`GET` lê). Agora:

- o `GET` só calcula. Sem rascunho, devolve o documento do render com `version = 1`. Com render
  novo do roteiro, devolve o *rebase* calculado em memória, com a versão que ele vai ter
  (`versão atual + 1`, pilhas de desfazer vazias, conflitos no documento). Nada é gravado e
  nenhum `audio.master` é pedido;
- a primeira escrita (`POST` de operação, desfazer, refazer, restaurar, descartar ou aplicar
  conflito, renderizar) aceita essa `base_version`, grava o rascunho ou o *rebase* (e pede a
  remontagem do mestre, se a mixagem mudou) e só então aplica a ação. O cálculo é determinístico:
  o documento gravado é o que o editor mostrou;
- o contrato do cliente não muda: ele manda a `version` que recebeu. Um editor que ainda mostra
  a versão de antes do render novo recebe 409 `timeline.stale` (o documento mudou de fato: ids e
  durações dos clipes podem ser outros) e recarrega;
- consequência: só abrir o editor depois de regenerar não adota mais o *rebase* no render final
  nem libera a publicação; isso acontece na primeira ação do editor (inclusive **Renderizar
  versão editada**), que é o que a publicação já pede (`timeline.edited_render_pending`).
