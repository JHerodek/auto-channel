# Configuração de deploy local

> Os caminhos e comandos abaixo são o alvo definido no plano (F0-T05 e F2). Ajuste este arquivo quando forem implementados.

## Ambiente de desenvolvimento

| Item | Valor |
|---|---|
| Compose | `docker-compose.yml` na raiz; subir com `docker compose --profile local up -d` |
| Serviços | `app` (processo único: API + worker + agendador + render, FFmpeg do `ffmpeg.lock`) e `frontend` (Vite) |
| URL | http://127.0.0.1:8080 (API em `/api/v1`, saúde em `/healthz` e `/readyz`). O token por instância aparece no log do `app` |
| Variáveis obrigatórias | `APP_MASTER_KEY`, `DATABASE_URL=sqlite+aiosqlite:///data/autochannel.db`, `STORAGE_BACKEND=local`, `DEPLOY_PROFILE=dev`, `RENDER_BACKENDS=inline` |
| Dados | `./data/` (banco SQLite WAL + storage) |
| OAuth Google | redirect `http://127.0.0.1:8080/api/v1/oauth/google/callback` (porta publicada) |

## Instalador desktop

| Passo | Comando | Saída |
|---|---|---|
| 1. Frontend | `pnpm --dir frontend build` | `frontend/dist/` |
| 2. Sidecar backend | `uv run --directory backend python packaging/build_sidecar.py` | `desktop/resources/backend/` |
| 3. FFmpeg | `./scripts/fetch-ffmpeg --target desktop` (versão e checksum do `ffmpeg.lock`) | `desktop/resources/ffmpeg/` + avisos em `THIRD_PARTY_NOTICES.md` |
| 4. Instalador | `pnpm --dir desktop dist` | `desktop/release/Auto-Channel-Setup-X.Y.Z.exe` (NSIS, por usuário) |

### Checklist de fumaça (VM Windows limpa; tarefa F2-T17)
- [ ] O instalador roda **sem privilégio de administrador** e instala no perfil do usuário.
- [ ] A primeira execução cria o banco SQLite e aplica as migrações; a KEK fica no `safeStorage`.
- [ ] O benchmark escolhe o perfil de render e um render de teste de 10 s conclui (duração de áudio = vídeo).
- [ ] A API só responde em `127.0.0.1` e recusa requisição sem token, de outro Host ou de outra Origin.
- [ ] Bandeja, auto-início (ligado no app) e fechar/reabrir preservam os dados.
- [ ] O auto-update detecta uma versão mais nova (canal de teste).
- [ ] **Reparar** após apagar um arquivo do app → arquivo restaurado; projetos e credenciais intactos; log em `logs/repair-*.log`.
- [ ] **Reparar** com banco travado (lock ou WAL pendente) → `integrity_check` ok e o app sobe.
- [ ] "Modificar" em Aplicativos instalados abre a manutenção (Reparar / Desinstalar).
- [ ] **Desinstalar mantendo dados** → reinstalar reconecta sem onboarding (F2-T14).
- [ ] **Desinstalar removendo tudo** → backup `.zip` criado antes; nada sobra em `%APPDATA%`, registro ou atalhos.
- [ ] Modo silencioso: `/S`, `/repair`, `/uninstall /keepdata`.
- [ ] O pacote inclui `THIRD_PARTY_NOTICES.md` com a licença do FFmpeg e a oferta de fonte.

### Release (somente com pedido explícito)
- Versão semântica em `desktop/package.json`; tag `vX.Y.Z`; workflow `release.yml` publica no GitHub Releases com o SHA-256 de cada instalador.
- Repositório: [PREENCHER] (owner/nome no GitHub).
