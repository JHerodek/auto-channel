# Instalação do desktop (Windows)

> Guia técnico de build e release do instalador (F2-T09). Para o usuário final, veja o capítulo de instalação do manual (`docs/manual/`, F2-T18).

## Requisitos para gerar o instalador

- Windows 10 ou 11 (x64).
- Python 3.12 com `uv`, Node 22 com `pnpm`, e PowerShell.
- Acesso à internet na primeira vez: o FFmpeg fixado em `ffmpeg.lock` é baixado e conferido pelo SHA-256 (ADR-015).

## Gerar o instalador localmente

Na raiz do repositório:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-all.ps1
```

O script faz, nesta ordem:

1. baixa o FFmpeg fixado para `desktop/resources/ffmpeg` (`scripts/fetch-ffmpeg`);
2. copia LICENSE, NOTICE e THIRD_PARTY_NOTICES para `desktop/resources/legal` e a licença para `desktop/build/license.txt`;
3. gera o frontend (`frontend/dist`);
4. gera o backend empacotado com PyInstaller (`backend/dist/autochannel-server`);
5. gera o instalador NSIS (`pnpm dist`, sem publicar).

O resultado fica em `desktop/release/Auto-Channel-Setup-<versão>.exe`. O tamanho esperado é de algumas centenas de MB; confira o valor que o script imprime.

Para testar só a pasta do app, sem instalador:

```powershell
cd desktop
pnpm exec electron-builder --dir
```

Isso gera `desktop/release/win-unpacked/Auto-Channel.exe`, que roda sem nada instalado no sistema.

## Instalação do usuário

- O instalador **não pede administrador**. Ele instala por usuário, em `%LOCALAPPDATA%\Programs\Auto-Channel`.
- A tela de instalação mostra a licença (Apache 2.0) e permite escolher a pasta.
- Os dados ficam em `%APPDATA%\Auto-Channel` e não são apagados na desinstalação.

## Parâmetros do instalador

Para quem instala pela linha de comando ou faz a manutenção sem a janela:

| Comando | Efeito |
|---|---|
| `Setup.exe` | Abre o assistente. Se já há instalação, mostra a página de manutenção (Atualizar, Reparar, Desinstalar). |
| `Setup.exe /S` | Instala ou atualiza em silêncio. **Mantém** os dados. |
| `Setup.exe /S /repair` | Reinstala os arquivos e roda o reparo em silêncio. |
| `Setup.exe /S /uninstall /keepdata` | Desinstala mantendo os dados (`/keepdata` é o padrão). |
| `Setup.exe /S /uninstall` | Desinstala mantendo os dados. Remover tudo só existe pela janela, com backup. |

Regra: **o modo silencioso nunca remove dados**. `--delete-app-data` é recusado pelo instalador e pelo desinstalador.

O botão **Modificar** (Aplicativos instalados) abre a página de manutenção com a cópia do instalador guardada em `setup-cache` dentro da pasta do programa (cerca de 400 MB).

## Release (CI)

O workflow `.github/workflows/release.yml` roda quando uma tag `v*` é enviada. Ele gera o instalador no Windows e publica o *release* no GitHub.

- O *release* nasce como **rascunho** (`releaseType: draft` em `desktop/electron-builder.yml`). Publicar é uma ação manual.
- O token vem do `GITHUB_TOKEN` do próprio workflow. Nenhum segredo fica no repositório.
- Assinatura de código ainda não existe: o SmartScreen pode avisar sobre o instalador. A assinatura entra na F2-T16 (Etapa final).

Para publicar uma versão, depois que o workflow terminar:

```powershell
git tag v0.1.0
git push origin v0.1.0
```

Confira o rascunho no GitHub antes de publicar.

## Atualização automática

O app verifica atualizações 30 s após iniciar e depois a cada 6 horas. Só atualiza a versão empacotada, e nunca instala sem confirmação do usuário. Antes de reiniciar para atualizar, o backend é parado.
