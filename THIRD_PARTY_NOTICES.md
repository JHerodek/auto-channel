# Avisos de terceiros

Este arquivo lista componentes de terceiros distribuídos com ou usados pelo Auto-Channel, junto com suas licenças e as ofertas exigidas por elas. O código do próprio Auto-Channel é licenciado sob a Apache License 2.0 (ver `LICENSE`).

## FFmpeg (GPL-3.0)

- **Componente:** FFmpeg `8.1.3`, build `gpl` (com `--enable-gpl`), versão fixada em [`ffmpeg.lock`](ffmpeg.lock) (ADR-015).
- **Uso:** o Auto-Channel executa `ffmpeg` e `ffprobe` como **processos separados** (subprocess). Não há ligação estática nem dinâmica com as bibliotecas do FFmpeg no código do Auto-Channel.
- **Origem do binário:** build de [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds), release [`autobuild-2026-11-14-12-37`](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-11-14-12-37). Os SHA-256 de cada arquivo estão em `ffmpeg.lock`.
- **Licença:** GNU General Public License versão 3. O texto completo acompanha o pacote oficial como `LICENSE.txt`, e está em <https://www.gnu.org/licenses/gpl-3.0.html>.

### Oferta de código-fonte

Conforme a GPL, o código-fonte correspondente ao binário do FFmpeg está disponível sem custo:

- **Código-fonte exato usado (commit `f1acb0a2666c78d92688f4c3d2803a132f5590f6`):**
  - Repositório: <https://github.com/FFmpeg/FFmpeg/tree/f1acb0a2666c78d92688f4c3d2803a132f5590f6>
  - Arquivo: <https://github.com/FFmpeg/FFmpeg/archive/f1acb0a2666c78d92688f4c3d2803a132f5590f6.tar.gz>
- **Scripts de build usados pelo BtbN:** <https://github.com/BtbN/FFmpeg-Builds>
- **Mudanças no Auto-Channel em relação ao FFmpeg:** nenhuma feita pelo Auto-Channel. O binário é o build do BtbN a partir do código acima.

Para receber o código-fonte por outro meio, envie um pedido para o autor do projeto (ver `NOTICE`). Esse pedido deve ser atendido em até três anos a partir da última distribuição do binário.

### Substituição do FFmpeg

O usuário pode substituir o FFmpeg instalado por outra versão compatível. Para isso, o binário fica em uma pasta separada do código do Auto-Channel (`tools/ffmpeg/bin` em desenvolvimento e o diretório `resources` do app instalado).

## Inter (SIL Open Font License 1.1)

- **Componente:** fonte Inter, peso Bold (`backend/src/autochannel/render/fonts/Inter-Bold.ttf`), usada nas miniaturas (F1-T20).
- **Origem:** release `v4.0` de <https://github.com/rsms/inter> (arquivo `extras/ttf/Inter-Bold.ttf`), sem modificação.
- **Licença:** SIL Open Font License, Version 1.1. O texto completo está em `backend/src/autochannel/render/fonts/OFL.txt`, que acompanha o binário.
- **Copyright:** © 2016 The Inter Project Authors (<https://github.com/rsms/inter>).

## faster-whisper e modelo Whisper (MIT)

- **Componente:** biblioteca `faster-whisper` (Python), usada para alinhar a narração com o roteiro (`providers/align/whisper.py`, F1-T09, ADR-016).
- **Licença da biblioteca:** MIT, <https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE>.
- **Modelo:** Whisper `small`, baixado sob demanda para `data/tools/whisper` na primeira vez (não vem no instalador). Os pesos originais do Whisper são da OpenAI sob licença MIT (<https://github.com/openai/whisper/blob/main/LICENSE>); a conversão para CTranslate2 usada pelo faster-whisper também é MIT. Confirme a licença da variante exata no repositório do modelo antes de empacotá-la (F2-T15).

## Dependências de software

As dependências de Python, Node e Electron são listadas em `backend/pyproject.toml`, `frontend/package.json` e `desktop/package.json` (a serem criados nas tarefas F0-T03, F0-T04 e F2-T01). Cada uma mantém a própria licença, que deve ser reproduzida na distribuição quando exigido. Este arquivo será atualizado com a lista completa quando o empacotamento do desktop estiver pronto (F2-T03).
