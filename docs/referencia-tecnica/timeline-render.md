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
  legenda levam a versão do estilo (`CAPTION_STYLE_VERSION`).
