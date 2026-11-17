---
name: render-debug
description: Use quando um job de render (render.segment, render.assemble, thumbnail, legendas) falhar, travar, ficar lento ou gerar vídeo com defeito (dessincronia de áudio/legenda, tela preta, corte errado, OOM).
---

# Diagnóstico de render

1. **Localize o job:** na tabela `jobs` (ou na tela Fila) pegue `type`, `payload`, `error`, `attempts` e os `job_events` (stderr do FFmpeg é salvo truncado).
2. **Reproduza fora da fila:** obtenha a `renders.timeline` e rode o compilador isolado:
   `uv run python -m autochannel.render.cli compile --render-id <id> --scene <n> --dry-run` (imprime o comando FFmpeg).
   Rode o comando com `-loglevel verbose` num diretório temporário.
3. **Checklist por sintoma:**
   - *Erro de filtro / "Invalid argument":* filter graph mal formado. Compare com os golden tests de `render/ffmpeg/`.
   - *Áudio/legenda dessincronizados:* compare `audio_masters.scene_boundaries` com os `frame_count` dos `render_segments` (a soma deve dar a duração do áudio ±1 quadro); confira os `word_timings` (nativos ou faster-whisper). Glitches nas emendas indicam normalização divergente entre segmentos: compare com `ffprobe -show_streams` (codec, perfil, fps, `time_base`, resolução, `pix_fmt`) e confirme que todos usam o mesmo perfil e o FFmpeg do `ffmpeg.lock`.
   - *Tela preta / frame congelado:* asset com duração menor que a cena (falta `loop`/`tpad`), `in` além do fim ou codec incompatível.
   - *OOM / muito lento:* perfil de render (resolução, preset, slots), uso de MoviePy no lugar do FFmpeg, imagens enormes sem `scale` prévio. Num PC limitado: 720p, `veryfast`, 1 slot, encoder de hardware.
   - *Encoder de hardware falha:* detecção (`ffmpeg -encoders`), driver; voltar para `libx264`.
   - *Cache não reaproveita:* confira se `segment_hash` inclui só os campos que afetam o render.
4. **Corrija na origem** (compilador, timeline, perfil), não no comando gerado. Adicione um golden test ou um fixture curto reproduzindo o caso.
5. Para análise mais profunda de FFmpeg ou desempenho, delegue ao agente `media-pipeline-expert`.
