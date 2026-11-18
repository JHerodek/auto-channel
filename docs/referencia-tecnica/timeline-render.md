# Timeline JSON (render, versão 1)

A timeline é o documento que o render consome (ARQUITETURA §4.4, ADR-004). O job `timeline.build` a monta
a partir dos tempos **medidos** do áudio mestre, nunca dos tempos previstos no roteiro. Depois de gravada
em `renders.timeline`, ela é congelada: o render usa esta cópia, não o rascunho.

## Formato

```json
{
  "version": 1,
  "variant": "long_16x9",
  "profile": {"width": 1280, "height": 720, "fps": 30},
  "audio": {"asset_id": "…", "duration_s": 10.0},
  "scenes": [
    {
      "scene_id": "…",
      "index": 0,
      "start_frame": 0,
      "frame_count": 102,
      "clip": {"asset_id": "…", "in_s": 0.0, "motion": "fit"},
      "captions": [{"start_s": 0.0, "end_s": 1.4, "text": "Olá, tudo bem?"}],
      "transition_in": null,
      "transition_out": null
    }
  ],
  "total_frames": 300
}
```

| Campo | Regra |
|---|---|
| `version` | Sempre `1` nesta versão. |
| `variant` | `long_16x9` no MVP. `short_9x16` entra na F3. |
| `profile` | Resolução e fps do perfil de render (F1-T12). |
| `audio.duration_s` | Duração medida do áudio mestre (F1-T16). |
| `scenes[].index` | Consecutivo, começando em 0. |
| `scenes[].start_frame` | Igual ao fim (`start_frame + frame_count`) da cena anterior; a primeira começa em 0. |
| `scenes[].frame_count` | Quadros da cena, pela grade abaixo. Sempre ≥ 1. |
| `clip.motion` | `fit` para vídeo (encaixa na tela). `ken_burns` para imagem (zoom lento com parâmetros fixos: início 1.0, fim 1.12; a imagem é cortada na proporção do vídeo antes do zoom, sem achatar). |
| `captions[]` | Tempos **locais à cena**, em segundos. |
| `transition_in/out` | `null` ou `{"kind": "cut" | "fade", "duration_s": …}`. |
| `total_frames` | Tem que ser igual à soma dos `frame_count`. |

Qualquer desvio desses invariantes é erro de validação: a timeline não é gravada.

## Grade de quadros (ADR-004)

O início de cada cena é `frame_i = round_half_up(t_i × fps)`, em que `t_i` é a fronteira da cena em
segundos. A cena *i* ocupa `frame_{i+1} − frame_i` quadros. Assim a soma das cenas é sempre
`round(total × fps)`, sem desvio acumulado.

O arredondamento é "meio para cima" (`floor(x + 0.5)`), não o `round` do Python, que arredonda meio para o par.

Exemplo a 30 fps, com fronteiras `[0, 3.4, 7.1, 10.0]`: quadros acumulados `[0, 102, 213, 300]`, cenas
`(0, 102)`, `(102, 111)`, `(213, 87)`, total 300.

## O que entra no hash

- `timeline_hash` é o SHA-256 do JSON canônico: chaves ordenadas, sem espaços, UTF-8.
- O hash da timeline identifica a versão congelada em `renders.timeline_hash`.
- O hash de **cada segmento** (`segment_hash`, F1-T17a) usa os insumos da cena (clipe, legendas locais,
  `frame_count`, transições e perfil), **sem** `start_frame`, para que mover ou inserir cenas não invalide o cache.
  Imagens com Ken Burns também levam a versão da receita do zoom (`KEN_BURNS_RECIPE_VERSION`) e cenas com
  legenda levam a versão do estilo (`CAPTION_STYLE_VERSION`, hoje 2) **e o estilo efetivo** da legenda.

### Estilo da legenda e brand kit

- O job `render.segment` lê o `brand_kits` do projeto e monta o estilo com `caption_style_from_brand`:
  cor do texto = `colors.text` (`#RRGGBB`, convertida para `&H00BBGGRR` do ASS) e fonte = `fonts.caption`.
  Valor ausente ou inválido cai no estilo padrão (`CAPTION_STYLE`: Inter, branco), campo a campo.
- O nome da fonte só passa se for bem formado (letras, dígitos, espaço, `-`, `_`, `.`; até 64 caracteres):
  vírgula, chave ou quebra de linha poderiam injetar campos na linha `Style:` do ASS. Uma fonte bem formada
  que não está instalada não quebra o FFmpeg: o libass troca por uma fonte padrão do sistema (que pode não
  ser a Inter). A fonte Inter vem em `render/fonts/` e é passada em `fontsdir`.
- O estilo efetivo (`asdict(CaptionStyle)`) entra no `segment_hash` das cenas com legenda. Mudou a cor ou a
  fonte da marca, o hash muda e o segmento é refeito; cenas sem legenda não são afetadas. A versão 2 invalidou
  uma vez os segmentos com legenda que estavam em cache.

### Encoder do perfil

- `build_profile(render, video)` (`render/profile.py`) é o único caminho do pipeline para o perfil: detecta os
  encoders do FFmpeg uma vez por processo (`ffmpeg -encoders`, cache por binário) e usa `render.encoder` se
  disponível; senão, `libx264` com aviso `render.encoder_fallback`. Se a consulta falhar, usa `libx264` sem
  guardar o resultado.
- Timeline, áudio mestre, assets, troca de cena e segmentos usam essa função, então `RenderProfile.hash()` é o
  mesmo em todos na mesma máquina. 
- O FFmpeg lista encoders de hardware compilados mesmo sem GPU. Por isso, cada `h264_nvenc`, `h264_qsv` e
  `h264_amf` listado passa por um encode de teste de 1 quadro (fonte `lavfi` `color` de 0,1 s, saída `null`,
  timeout de 10 s, via `run_checked`, sem shell). Só entram em `available` os que encodam; os demais geram o aviso
  estruturado `render.hardware_encoder_unusable` e o render cai em `libx264` (`render.encoder_fallback`). O
  resultado fica em cache por binário. Não há aviso na tela de Configurações: o campo `render.encoder` só mostra
  o valor pedido, e o motivo do fallback está no log.
