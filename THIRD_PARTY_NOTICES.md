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

## edge-tts (LGPL-3.0)

- **Componente:** biblioteca `edge-tts` (Python), usada para a narração com vozes do Edge (`providers/tts/edge.py`, F1-T08).
- **Licença:** GNU Lesser General Public License v3 (LGPLv3), segundo os metadados do pacote (versão `7.3.1`). O texto está em <https://www.gnu.org/licenses/lgpl-3.0.html>.
- **Uso:** o Auto-Channel importa a biblioteca sem modificá-la. A LGPL permite o uso em software sob outra licença, mas exige que o usuário possa **substituir a biblioteca por uma versão modificada** e receba o texto da licença junto com o aplicativo.
- **No pacote do desktop (PyInstaller):** o backend é empacotado em modo `onedir` (F2-T02), com as dependências em arquivos dentro da pasta do backend, o que mantém a biblioteca separável. Falta confirmar na prática, no instalador final (F2-T09 e F2-T17), que ela pode ser trocada e que o texto da LGPL acompanha o pacote.
- **Atenção:** este ponto foi levantado por análise técnica, não por parecer jurídico. **Validar com quem entende de licenças antes da primeira distribuição.**

## No aplicativo instalado

No aplicativo instalado, os avisos ficam em dois lugares:

- **Na pasta do aplicativo:** `resources/legal/` (`LICENSE`, `NOTICE` e este arquivo) e `resources/ffmpeg/LICENSE.txt` (a GPL do FFmpeg). Essas pastas são geradas por `scripts/build-desktop-resources.sh` (F2-T03).
- **Na tela:** Configurações › Sobre mostrará os avisos e o pedido do código-fonte (F2-T12, ainda não implementada).

O FFmpeg do pacote é o mesmo de `ffmpeg.lock`, em `resources/ffmpeg/bin`. O backend o encontra ao lado de sua pasta, e a variável `FFMPEG_PATH` tem prioridade.

## Componentes Python do backend distribuídos

Dependências diretas de execução de `backend/pyproject.toml`, com a licença declarada nos metadados de cada pacote instalado (conferidos em 19/11/2026). A licença de cada uma deve acompanhar a distribuição quando exigido.

| Componente | Versão | Licença declarada |
|---|---|---|
| aiosqlite | 0.22.1 | MIT |
| alembic | 1.20.1 | MIT |
| apscheduler | 3.11.3 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| edge-tts | 7.3.1 | LGPL-3.0 (ver seção acima) |
| fastapi | 0.163.1 | MIT |
| faster-whisper | 1.2.1 | MIT |
| google-genai | 3.5.0 | Apache-2.0 |
| jinja2 | 3.1.6 | BSD |
| pillow | 13.0.0 | MIT-CMU |
| pydantic-settings | 2.16.3 | MIT |
| sqlalchemy | 2.1.9 | MIT |
| structlog | 26.1.0 | MIT OR Apache-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| uvicorn | 0.54.0 | BSD-3-Clause |

As dependências **indiretas** (de cada uma dessas) não estão listadas aqui. A lista completa por pacote, com as licenças, deve ser gerada no build do instalador (F2-T09).

## Componentes do desktop (Electron e Node)

O aplicativo desktop usa o **Electron** (`desktop/package.json`). O Electron e o Chromium que ele embute têm licenças próprias, e os arquivos de licença do Electron (inclusive os avisos do Chromium) devem acompanhar o pacote. **Confirmar no empacotamento (F2-T09)** que o electron-builder os inclui. As demais dependências do `desktop/` e do `frontend/` são de desenvolvimento e de compilação; o que entra no pacote do frontend é o resultado compilado, e as licenças das bibliotecas incluídas nele devem ser reproduzidas quando exigido.
