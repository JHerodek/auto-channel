# Instalação do desktop (guia de desenvolvimento)

Este guia cobre como gerar e checar as peças do app desktop. A instalação para usuários finais (instalador, reparo e desinstalação) chega nas fases F2-T09 a F2-T17.

## Gerar o backend empacotado

O backend vira um executável com PyInstaller (modo `onedir`). Na raiz do repositório:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-backend.ps1
```

O script sincroniza as dependências, roda o PyInstaller e o teste de fumaça (`backend/packaging/smoke.py`). O resultado fica em `backend/dist/autochannel-server/autochannel-server.exe`.

O executável aceita:

- `serve --port <porta>`: sobe a API local em `127.0.0.1`.
- `--repair`: confirma o reparo. Por enquanto não faz nada além disso; o reparo completo chega na F2-T11.

A pasta de dados vem da variável `AUTOCHANNEL_DATA_DIR`. Sem ela, o banco fica em `./data/autochannel.db`.

O token da instância vem de `AUTOCHANNEL_INSTANCE_TOKEN`. Fora do perfil `dev`, precisa ter ao menos 32 caracteres.

A pasta do build do frontend vem de `AUTOCHANNEL_STATIC_DIR`. Quando definida, o backend serve a SPA na mesma origem da API (sem CORS): `/assets` e um *fallback* que devolve o `index.html` para qualquer caminho que não seja `/api/` nem `/healthz`. As respostas da SPA levam a própria CSP (`default-src 'self'` e `frame-ancestors 'none'`); a API mantém a CSP restrita. Host, Origin e token valem para a SPA como para o resto.

## O que o Electron faz ao abrir (F2-T04)

1. Escolhe uma porta livre em `127.0.0.1` e gera o token da instância (32 bytes, novo a cada início).
2. Inicia o backend com um ambiente montado do zero (só `PATH`, `SystemRoot` e `TEMP` do usuário, mais as variáveis do Auto-Channel), com a pasta de dados como pasta de trabalho. Nenhuma chave de API do usuário chega ao filho, e com `DEPLOY_PROFILE=desktop` no ambiente o backend **não lê nenhum `.env`** (um arquivo plantado na pasta atual não afrouxa Host/Origin nem troca o banco).
3. Espera o `GET /healthz?challenge=<nonce>` (até 30 s). O backend responde com `proof`, o HMAC-SHA256 do desafio com o token. O Electron só entrega o token (cookie `ac_token`, `HttpOnly`, `SameSite=Strict`, de sessão) e só carrega a página se a prova bater. Assim, um programa que ocupou a porta no lugar do backend não recebe o token nem o cookie (`backend_untrusted_responder`).
4. Se o backend cair, reinicia com espera crescente (1 s, 2 s, 4 s... até 30 s), na **mesma porta e com o mesmo token**. Depois de 5 quedas em 2 minutos, mostra a tela de erro com **Ver log** e **Tentar de novo**.
5. Ao sair, pede o desligamento pelo endpoint autenticado e, passados 15 s, encerra à força (`taskkill /T /F` no Windows).

Cada início (inclusive "Tentar de novo") gera **porta e token novos**. Em reinícios automáticos, o token e a porta se mantêm, e a prova do `/healthz` é conferida de novo.

**Cofre de credenciais:** enquanto o F2-T05 não existe, o Electron não entrega `APP_MASTER_KEY`, e o backend avisa que o cofre não está pronto (não é possível salvar chaves de API). A KEK passa a vir do `safeStorage` no F2-T05.

## Layout que o instalador deve respeitar (F2-T09)

```text
resources/
  backend/autochannel-server.exe   ← o backend (PyInstaller, onedir)
  ffmpeg/bin/ffmpeg.exe, ffprobe.exe
  legal/                           ← LICENSE, NOTICE, THIRD_PARTY_NOTICES.md
  web/                             ← build do frontend (index.html, assets/)
```

O backend procura o FFmpeg em `resources/ffmpeg/bin` (ao lado da pasta `backend/`), e o Electron também define `FFMPEG_PATH`/`FFPROBE_PATH`.

## Logs

Em `%APPDATA%\Auto-Channel\logs`: `app.log` (processo principal) e `backend.log` (saída do backend). Cada um gira ao passar de 5 MB (`.1` a `.5`, o mais antigo é apagado). O token da instância, `Bearer …` e o valor do cookie `ac_token` são trocados por `***` antes de gravar.

## Rodar o app em desenvolvimento

Em `desktop/`, com o backend empacotado em `backend/dist/` e o frontend compilado em `frontend/dist/`:

```bash
pnpm dev
```

Para apontar a janela para um backend que **já está rodando** (sem iniciar o filho), use `AUTOCHANNEL_DEV_BACKEND`. Só é aceito `http://127.0.0.1:<porta>` ou `http://localhost:<porta>`, sem credenciais na URL, e só fora do app instalado. Se o backend exige o token, passe-o em `AUTOCHANNEL_DEV_TOKEN` (vira o cookie da janela).

```bash
AUTOCHANNEL_DEV_BACKEND=http://127.0.0.1:8000 AUTOCHANNEL_DEV_TOKEN=<token do log do backend> pnpm dev
```

## Limitações conhecidas (endurecimento para depois)

- **Segredos nos processos netos:** o token e a chave mestra ficam no ambiente do backend e são herdados pelo FFmpeg e pelo Piper. No Windows, outro processo do mesmo usuário consegue ler o ambiente de um processo. A correção é o backend ler essas variáveis e apagá-las de `os.environ` ao iniciar (ou receber o token pela entrada padrão). Fica para uma tarefa própria.
- **Cookie sem porta:** pelo RFC 6265 o cookie vale para qualquer porta de `127.0.0.1`. O vazamento é contido pela CSP `'self'` e pelo bloqueio de navegação da janela, e isso precisa continuar assim.
- **Janela de corrida da porta:** a porta é liberada antes de o backend fazer o *bind*. A prova do `/healthz` impede que um impostor receba o token, mas ele ainda pode atrapalhar a inicialização (o app mostra a tela de erro).
