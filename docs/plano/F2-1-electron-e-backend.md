# F2, App desktop (parte 1): Electron, backend empacotado, supervisor, KEK, bandeja, benchmark, backup e builder

> Leia primeiro [README.md](README.md) e o aviso de nomes de [F1-1](F1-1-ia-e-roteiro.md). Tarefas: F2-T01 a F2-T09. Pressupõe a **F1 concluída** (F1-T29: E2E verde).
> Continua na [parte 2](F2-2-instalador-e-reparo.md) (instalador, reparo, desinstalação, VM).
>
> **Aviso de nomes.** Escrito antes do código da F0/F1 existir. Confira com `grep`: `autochannel.cli.main` (subcomandos `serve --port`, `reset-login`), `server.serve`, `build_security_settings`, `AUTOCHANNEL_EXTRA_HOSTS`, `AUTOCHANNEL_DEV_ORIGINS`, `AUTOCHANNEL_IN_CONTAINER`, `APP_MASTER_KEY`, `EnvKekProvider`, `FFMPEG_PATH`/`FFPROBE_PATH`, `STORAGE_ROOT`, `DATABASE_URL`, cookie `ac_token`, `GET /healthz`, `POST /api/v1/system/shutdown`, `POST /api/v1/session/bootstrap`, `window.autochannel?.quit` (F0-T26). Se divergirem, **use o código real** e anote em "Divergências".
>
> **Decisões de desenho desta fase (já tomadas, não rediscutir):**
> - **Pasta de dados fixa:** `%APPDATA%\Auto-Channel` (`app.getPath("userData")`). Banco, storage, logs, backups e configuração do desktop vivem em subpastas (`data/`, `logs/`, `backups/`). O instalador **nunca** grava nada ali (só o app e o `--repair`).
> - **O backend serve a SPA** (arquivos estáticos do build do frontend). A janela do Electron abre `http://127.0.0.1:<porta>/`, então `Origin`, cookie e CSP funcionam como no ADR-012. Nada de `file://`.
> - **O Electron gera o token da instância** e o entrega ao backend por variável de ambiente `AUTOCHANNEL_INSTANCE_TOKEN` (o backend passa a aceitá-la em vez de gerar um; sem a variável, gera como hoje). O token **nunca** é logado no perfil `desktop`.
> - **Electron seguro (ADR-012):** `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, preload com API mínima tipada, sem `remote`, navegação externa bloqueada, `setWindowOpenHandler` negando tudo (links externos abrem no navegador do sistema com `shell.openExternal` **só** para `https:`).
> - **`safeStorage` assíncrono:** a API síncrona (`encryptString`/`decryptString`) foi removida no Electron 46. Use `isAsyncEncryptionAvailable`, `encryptStringAsync`, `decryptStringAsync` (confira no Context7 a versão instalada).
> - **Peça revisão ao `security-auditor`** no fim de T01, T04, T05, T06 e T08 (IPC, cookie, KEK, processo filho, caminhos).

---

### F2-T01 · Projeto Electron + TypeScript em `desktop/`
**Branch:** `feat/f2-t01-desktop-skeleton` · **Tempo:** ~5 h (6 passos) · **Depende de:** F1-T29
**Leia antes:** `.claude/rules/code-style.md` (seção TypeScript/Electron), `docs/ARQUITETURA.md` §8.1, ADR-011 e ADR-012. Context7: `/electron/electron` (BrowserWindow, `webPreferences`, `setWindowOpenHandler`).
**Resultado observável:** `pnpm dev` abre uma janela do Electron com uma página de teste; `pnpm lint && pnpm typecheck && pnpm test` verdes; o job `desktop` roda no CI.

> Se `desktop/package.json` já existir (outro worktree), **pare e pergunte**.

**Passo 1 — Projeto TypeScript (arquivos: `desktop/package.json`, `desktop/tsconfig.json`; ~35 min)**
```bash
rm desktop/.gitkeep
cd desktop
pnpm init
pnpm add -D electron typescript @types/node
```
`package.json`: `"name": "auto-channel-desktop"`, `"main": "dist/main/index.js"`, `"packageManager": "pnpm@<versão>"` (igual ao do frontend), `"license": "Apache-2.0"`, scripts `"build": "tsc -p tsconfig.json"`, `"dev": "pnpm build && electron ."`, `"typecheck": "tsc -p tsconfig.json --noEmit"`. `tsconfig.json`: `"strict": true`, `"noUncheckedIndexedAccess": true`, `"target": "ES2022"`, `"module": "CommonJS"`, `"outDir": "dist"`, `"rootDir": "src"`, `"include": ["src"]`.
**Verifique:** `pnpm typecheck` → sem saída e código 0 (com um `src/main/index.ts` vazio de uma linha `export {};`).

**Passo 2 — Processo principal mínimo e seguro (arquivos: `desktop/src/main/index.ts`, `desktop/src/main/window.ts`; ~60 min)**
```ts
// window.ts
import { BrowserWindow, shell } from "electron";
import path from "node:path";

export function createMainWindow(url: string): BrowserWindow {
  const win = new BrowserWindow({
    width: 1280, height: 800, show: false, backgroundColor: "#181a1e",
    webPreferences: {
      contextIsolation: true, nodeIntegration: false, sandbox: true,
      preload: path.join(__dirname, "..", "preload", "index.js"),
    },
  });
  win.once("ready-to-show", () => win.show());
  win.webContents.setWindowOpenHandler(({ url: target }) => {
    if (target.startsWith("https://")) void shell.openExternal(target);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, target) => {
    if (new URL(target).origin !== new URL(url).origin) event.preventDefault();
  });
  void win.loadURL(url);
  return win;
}
```
`index.ts`: `app.whenReady()` → cria a janela com `data:text/html,<h1>Auto-Channel</h1>` (URL de teste; a real vem no T04); `app.requestSingleInstanceLock()` (segunda instância só foca a primeira); `app.setName("Auto-Channel")` e `app.setPath("userData", path.join(app.getPath("appData"), "Auto-Channel"))` **antes** de `whenReady`.
**Verifique:** `pnpm dev` → abre a janela com o texto "Auto-Channel"; abrir uma segunda instância não cria segunda janela.
Se falhar: erro `Cannot find module dist/main/index.js` → rode `pnpm build` antes de `electron .`.

**Passo 3 — Preload mínimo e tipado (arquivos: `desktop/src/preload/index.ts`, `desktop/src/shared/ipc.ts`; ~45 min)**
```ts
// shared/ipc.ts
export const IPC = { quit: "app:quit", version: "app:version" } as const;
export interface AutochannelApi {
  quit(): Promise<void>;
  version(): Promise<string>;
}
// preload/index.ts
import { contextBridge, ipcRenderer } from "electron";
import { IPC, type AutochannelApi } from "../shared/ipc";

const api: AutochannelApi = {
  quit: () => ipcRenderer.invoke(IPC.quit),
  version: () => ipcRenderer.invoke(IPC.version),
};
contextBridge.exposeInMainWorld("autochannel", api);
```
Regra: **nenhum** canal IPC novo sem entrar em `IPC` e na interface tipada; o preload nunca expõe `ipcRenderer` inteiro. No main: `ipcMain.handle(IPC.version, () => app.getVersion())`; `IPC.quit` ainda só chama `app.quit()` (a versão completa é o T06). Confira os remetentes: `event.senderFrame.url` deve começar com a origem da janela (função `assertTrustedSender`, teste no passo 5).
**Verifique:** no DevTools da janela, `await window.autochannel.version()` → `"0.1.0"`; `typeof require` → `"undefined"`.

**Passo 4 — ESLint + Prettier (arquivos: `desktop/eslint.config.js`, `desktop/.prettierrc`; ~35 min)**
Mesmas regras do frontend (`docs/plano/F0-1-base.md`, T04 passo 5): `typescript-eslint`, `eslint-config-prettier`, `.prettierrc` com `printWidth: 100`. Scripts `"lint": "eslint . && prettier --check ."`. Regra extra: `no-restricted-imports` bloqueando `child_process` fora de `src/main/sidecar/` (todo processo filho passa por um lugar só).
**Verifique:** `pnpm lint` → código 0.

**Passo 5 — Vitest com cobertura (arquivos: `desktop/vitest.config.ts`, `desktop/src/main/security.test.ts`; ~50 min)**
```bash
pnpm add -D vitest @vitest/coverage-v8
```
Teste de `assertTrustedSender`: origem igual passa; `https://evil.example` e `file://` lançam erro. Config: `coverage.thresholds` 80%, `include: ["src/**/*.ts"]`, `exclude` do `index.ts`, do `preload` e de `*.test.ts`. Script `"test": "vitest run --coverage"`. Mocke `electron` com `vi.mock("electron", …)` (nenhum teste abre janela real).
**Verifique:** `pnpm test` → verde; cobertura de `security.ts` ≥ 80%.

**Passo 6 — Job `desktop` no CI (arquivo: `.github/workflows/ci.yml`; ~30 min)**
```yaml
  desktop:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: desktop } }
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
      - uses: actions/setup-node@v4
        with: { node-version: 22, cache: pnpm, cache-dependency-path: desktop/pnpm-lock.yaml }
      - run: pnpm install --frozen-lockfile
      - run: pnpm lint
      - run: pnpm typecheck
      - run: pnpm test
```
**Fechamento:** gate do desktop (`pnpm lint && pnpm typecheck && pnpm test`) · atualizar a seção Comandos do `CLAUDE.md` só se algo divergir · marcar `- [x] **F2-T01**` · commit: `feat(desktop): projeto Electron com janela segura, preload tipado, lint e testes`. Peça revisão ao `security-auditor`.

---

### F2-T02 · Empacotar o backend (PyInstaller) com `serve` e `--repair`
**Branch:** `feat/f2-t02-backend-packaging` · **Tempo:** ~6 h (6 passos) · **Depende de:** F2-T01
**Leia antes:** `docs/ARQUITETURA.md` §8.1 (topologia desktop), ADR-011, `backend/pyproject.toml`. Documentação do PyInstaller (modo `onedir`, `--collect-submodules`, `datas`).
**Resultado observável:** `backend/dist/autochannel-server/autochannel-server.exe serve --port 8765` sobe a API; `... --repair` roda e sai com código 0.

**Passo 1 — Pasta de dados configurável (arquivo: `autochannel/config.py`; ~40 min)**
Acrescente `AUTOCHANNEL_DATA_DIR` (padrão `./data`). Quando definida, derive (se não vierem explícitas): `DATABASE_URL = sqlite+aiosqlite:///<dir>/autochannel.db`, `STORAGE_ROOT = <dir>/storage`, logs em `<dir>/../logs`. Função `data_paths(settings) -> DataPaths(db, storage, logs, backups, exports, cache)` e `ensure_dirs()`.
Teste: com `AUTOCHANNEL_DATA_DIR=<tmp>`, `data_paths(...).db == <tmp>/autochannel.db`; `ensure_dirs()` cria `storage`, `backups`, `exports`, `cache`.
**Verifique:** `uv run pytest tests/unit/test_config.py -q` → verde.

**Passo 2 — Entrypoint e migrações no `serve` (arquivos: `backend/packaging/entry.py`, `autochannel/cli.py`; ~70 min)**
`entry.py`: `from autochannel.cli import main; raise SystemExit(main())`. Em `cli.py`: `serve` passa a (1) criar as pastas, (2) **rodar `alembic upgrade head` programaticamente** antes de abrir a porta (`alembic.command.upgrade(cfg, "head")` com `script_location` resolvido por `resource_path("migrations")`, que usa `sys._MEIPASS` quando `getattr(sys, "frozen", False)`), (3) chamar `server.serve`. Acrescente o subcomando `repair` e o alias `--repair` (flag no parser raiz, equivalente a `repair`); por ora `repair` imprime "reparo: nada a fazer (T11)" e devolve 0.
Teste: `main(["repair"]) == 0`; `main(["--repair"]) == 0`; `serve` com um banco vazio em `tmp_path` cria as tabelas (use `--no-listen` apenas em teste para só preparar o ambiente).
**Verifique:** `uv run autochannel --repair` → imprime a mensagem e código 0.

**Passo 3 — Arquivo `.spec` do PyInstaller (arquivo: `backend/packaging/autochannel.spec`; ~80 min)**
```bash
cd backend && uv add --dev pyinstaller
```
```python
# autochannel.spec  (esboço; confirme as opções atuais na documentação do PyInstaller)
a = Analysis(
    ["packaging/entry.py"], pathex=["src"],
    datas=[("migrations", "migrations"), ("alembic.ini", "."),
           ("src/autochannel/render/fonts", "autochannel/render/fonts"),
           ("src/autochannel/providers/llm/prompts/seeds", "autochannel/providers/llm/prompts/seeds")],
    hiddenimports=collect_submodules("autochannel") + ["aiosqlite", "uvicorn.logging",
        "uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on"],
)
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="autochannel-server", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="autochannel-server")
```
`console=True` (o Electron lê a saída do processo; a janela de console é escondida pelo `windowsHide`, T04). **Modo `onedir`**, não `onefile` (abre muito mais rápido e antivírus reclama menos). Pacotes com dados/binários (`faster_whisper`, `ctranslate2`, `tokenizers`) entram com `collect_all` **só se** o import falhar na execução; comece sem.
**Verifique:** `cd backend && uv run pyinstaller packaging/autochannel.spec --noconfirm` → termina com `completed successfully` e cria `backend/dist/autochannel-server/`.
Se falhar: `ModuleNotFoundError` em tempo de execução → acrescente o módulo em `hiddenimports`; arquivo de dados ausente → acrescente em `datas`.

**Passo 4 — Teste de fumaça do executável (arquivo: `backend/packaging/smoke.py`; ~50 min)**
Script que: cria uma pasta temporária; roda `autochannel-server.exe serve --port <livre>` com `AUTOCHANNEL_DATA_DIR`, `AUTOCHANNEL_INSTANCE_TOKEN=smoke` e `APP_MASTER_KEY=<32 bytes base64 de teste>`; espera `GET /healthz` 200 (até 30 s); confere que o banco foi criado; envia `POST /api/v1/system/shutdown` com `Authorization: Bearer smoke` e confere que o processo sai em ≤ 15 s; imprime `SMOKE OK`.
**Verifique:** `uv run python packaging/smoke.py` → `SMOKE OK`.
Se falhar: tempo de espera esgotado → rode o `.exe` à mão e leia a saída (módulo faltando é o motivo comum).

**Passo 5 — Aceitar o token por variável (arquivo: `autochannel/api/security.py`; ~35 min)**
`build_security_settings` usa `AUTOCHANNEL_INSTANCE_TOKEN` se existir (mínimo 32 caracteres fora do perfil `dev`; menos que isso → `SystemExit` com mensagem), senão gera como hoje. O token **não** é impresso quando `deploy_profile == "desktop"`. Teste: com a variável de 40 caracteres, o `token` das configurações de segurança é igual a ela; curta no perfil `desktop` → erro.
**Verifique:** `uv run pytest tests/unit/api/test_security_settings.py -q` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do backend · adicionar `backend/dist/` e `backend/build/` ao `.gitignore` · script `scripts/build-backend.ps1`/`.sh` com os 2 comandos (sync + pyinstaller) · documentar em `docs/guias/instalacao-desktop.md` (seção "Gerar o backend empacotado") · marcar `- [x] **F2-T02**` · commit: `feat(packaging): backend empacotado com PyInstaller (serve e --repair) e pasta de dados configurável`.

---

### F2-T03 · Embutir o FFmpeg do `ffmpeg.lock` + avisos + detecção de encoders
**Branch:** `feat/f2-t03-bundle-ffmpeg` · **Tempo:** ~4 h (5 passos) · **Depende de:** F2-T02, F0-T02
**Leia antes:** ADR-015, `THIRD_PARTY_NOTICES.md`, `scripts/fetch-ffmpeg` (cabeçalho), `render/ffmpeg/binaries.py` (F1-T12).
**Resultado observável:** o pacote do desktop carrega o mesmo FFmpeg do `ffmpeg.lock`, com a licença e a oferta de fonte, e a API informa quais encoders de hardware existem.

**Passo 1 — Baixar para `desktop/resources` (arquivos: `scripts/build-desktop-resources.sh`, `.gitignore`; ~35 min)**
```bash
python scripts/fetch-ffmpeg --dest desktop/resources/ffmpeg
```
Confira onde ficam `ffmpeg.exe` e `ffprobe.exe` na saída do script. `desktop/resources/ffmpeg/` entra no `.gitignore` (binário **não** vai para o git). O script também copia `THIRD_PARTY_NOTICES.md`, `LICENSE` e `NOTICE` para `desktop/resources/legal/` (esses **são** versionados na origem; a cópia é ignorada).
**Verifique:** `desktop/resources/ffmpeg/**/ffmpeg.exe -version` → primeira linha com `8.1.3`.

**Passo 2 — Backend descobre o FFmpeg empacotado (arquivo: `render/ffmpeg/binaries.py`; ~30 min)**
Ordem de busca: `FFMPEG_PATH` → pasta `resources/ffmpeg` ao lado do executável congelado (`Path(sys.executable).parent.parent / "ffmpeg"`, conforme o layout do T09) → `tools/ffmpeg` do repositório. O Electron define `FFMPEG_PATH`/`FFPROBE_PATH` ao iniciar o backend (T04), então o 1º caminho é o usado no app. Teste: `FFMPEG_PATH` válido vence os outros.
**Verifique:** `uv run pytest tests/unit/render -q -k binaries` → verde.

**Passo 3 — Detecção de encoders de hardware (arquivos: `render/ffmpeg/encoders.py`, `api/v1/system.py`; ~70 min)**
Extraia (ou crie) `list_h264_encoders(ffmpeg) -> set[str]` que roda `ffmpeg -hide_banner -encoders` e procura `h264_nvenc`, `h264_qsv`, `h264_amf` (linha com flag `V`). **Presente na lista não significa utilizável** (sem a GPU, o encoder falha ao abrir): `probe_encoder(name)` roda um encode de 0,1 s de `testsrc2` com ele e devolve `True/False`. Endpoint `GET /api/v1/system/hardware` → `{"encoders": {"libx264": true, "h264_nvenc": false, ...}}` (executa os testes em job `system.hardware` e guarda o último resultado; a 1ª chamada devolve 202).
Teste com saída falsa de `-encoders` (texto fixo): `h264_nvenc` detectado; `probe_encoder` com executável falso que sai com 1 → `False`.
**Verifique:** `uv run pytest tests/unit/render/test_encoders.py -q` → verde.

**Passo 4 — Avisos de licença no pacote (arquivo: `THIRD_PARTY_NOTICES.md`; ~30 min)**
Confira que o arquivo cita: FFmpeg `8.1.3` build GPL, **link do código-fonte** (o `commit` do `ffmpeg.lock`) e da oferta escrita; que o FFmpeg roda como **executável separado**. Acrescente a seção "No aplicativo instalado" (onde o usuário encontra os avisos: Configurações › Sobre, T12) e a lista dos componentes Python/Node distribuídos. **Peça ao usuário** validar o texto jurídico se houver dúvida (risco registrado no plano).
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 5 — Fechamento (~15 min)**
Gate do backend e do desktop · marcar `- [x] **F2-T03**` · commit: `feat(desktop): FFmpeg fixado embutido, avisos de licença e detecção de encoders`.

---

### F2-T04 · Supervisor do backend: porta aleatória, token, cookie, saúde, reinício, logs
**Branch:** `feat/f2-t04-supervisor` · **Tempo:** ~8 h (7 passos) · **Depende de:** F2-T02, F0-T09
**Leia antes:** `docs/ARQUITETURA.md` §6 ("Proteção da API local"), ADR-012, F0-T09 ([F0-1](F0-1-base.md)). Context7: `/electron/electron` (`session.cookies.set`), Node `child_process.spawn`.
**Resultado observável:** abrir o app inicia o backend em porta livre, define o cookie, carrega a SPA; matar o processo do backend faz o supervisor reiniciá-lo.

**Passo 1 — Backend serve a SPA (arquivos: `autochannel/api/static.py`, `api/main.py`; ~70 min)**
Variável `AUTOCHANNEL_STATIC_DIR` (pasta do build do frontend). Quando definida: `app.mount("/assets", StaticFiles(...))` e uma rota *catch-all* `GET /{path:path}` que devolve `index.html` para qualquer caminho **que não comece** por `/api/` ou `/healthz` (fallback da SPA). Cabeçalhos: nas respostas da SPA, `Content-Security-Policy: default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'` (a CSP `default-src 'none'` da API continua nas rotas `/api/`).
Teste: com uma pasta falsa contendo `index.html`, `GET /projects` → 200 `text/html`; `GET /api/v1/inexistente` → **404 JSON** (problem+json), não o `index.html`.
**Verifique:** `uv run pytest tests/integration/api/test_static.py -q` → verde.

**Passo 2 — Porta livre e ambiente do filho (arquivo: `desktop/src/main/sidecar/env.ts`; ~45 min)**
```ts
export async function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address() as net.AddressInfo;
      srv.close(() => resolve(port));
    });
    srv.on("error", reject);
  });
}

export function buildEnv(p: { port: number; token: string; dataDir: string; kekB64: string;
  resourcesDir: string; staticDir: string }): NodeJS.ProcessEnv {
  return {
    PATH: process.env.PATH, SystemRoot: process.env.SystemRoot, TEMP: process.env.TEMP,
    DEPLOY_PROFILE: "desktop",
    AUTOCHANNEL_DATA_DIR: p.dataDir, AUTOCHANNEL_INSTANCE_TOKEN: p.token,
    AUTOCHANNEL_STATIC_DIR: p.staticDir, APP_MASTER_KEY: p.kekB64,
    FFMPEG_PATH: path.join(p.resourcesDir, "ffmpeg", "ffmpeg.exe"),
    FFPROBE_PATH: path.join(p.resourcesDir, "ffmpeg", "ffprobe.exe"),
  };
}
```
O ambiente do filho é **montado do zero** (lista de permissão), não herda `process.env` inteiro (evita vazar variáveis do usuário). Token: `crypto.randomBytes(32).toString("base64url")`.
Teste: `buildEnv` não contém variáveis fora da lista; `findFreePort()` devolve um número entre 1024 e 65535.
**Verifique:** `pnpm test -- env` → verde.

**Passo 3 — Iniciar e vigiar o processo (arquivo: `desktop/src/main/sidecar/supervisor.ts`; ~120 min)**
```ts
export class Supervisor extends EventEmitter {
  async start(): Promise<{ port: number; token: string }> { /* spawn + esperar /healthz */ }
  async stop(graceMs = 15000): Promise<void> { /* POST shutdown; depois kill */ }
  restartCount = 0;
}
```
`spawn(exe, ["serve", "--port", String(port)], { env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] })`. Espera `GET http://127.0.0.1:<port>/healthz` (cada 300 ms, até 30 s; senão erro `backend_start_timeout`). Saída (stdout/stderr) vai para o arquivo de log (passo 5). **Reinício:** se o processo sair sem `stop()`, reinicia com *backoff* (1 s, 2 s, 4 s … máx. 30 s) até **5 tentativas em 2 min**; depois emite `failed` (a janela mostra a tela de erro com **Ver log** e **Tentar de novo**). Mesma porta e mesmo token em reinícios (a janela continua válida).
`stop()`: `POST /api/v1/system/shutdown` com `Authorization: Bearer <token>`; espera até `graceMs`; senão `taskkill /PID <pid> /T /F` (no Windows, `child.kill()` não derruba filhos; use `taskkill`).
Teste com um filho falso (`node -e "http.createServer(...)"` que responde `/healthz`): inicia, `stop()` encerra; filho que sai com código 1 → reinicia; 5 falhas em sequência → `failed`.
**Verifique:** `pnpm test -- supervisor` → verde.

**Passo 4 — Cookie do token na sessão da janela (arquivo: `desktop/src/main/sidecar/cookie.ts`; ~40 min)**
```ts
await session.defaultSession.cookies.set({
  url: `http://127.0.0.1:${port}`, name: "ac_token", value: token,
  path: "/", httpOnly: true, sameSite: "strict",
});
```
Chamado **antes** de `loadURL`. O cookie é de sessão (sem `expirationDate`). Teste (mock de `session`): `cookies.set` recebe os atributos acima. Nunca grave o token em disco nem em log.
**Verifique:** `pnpm test -- cookie` → verde; no app, `document.cookie` **não** mostra `ac_token` (HttpOnly).

**Passo 5 — Logs com rotação (arquivo: `desktop/src/main/logging.ts`; ~45 min)**
Gravação em `%APPDATA%\Auto-Channel\logs\app.log` (processo principal) e `backend.log` (saída do filho). Rotação própria simples: ao passar de **5 MB**, renomeia para `.1` (até `.5`, apagando o mais antigo). Função `redact(line)` troca o valor do token por `***` e `Bearer …` por `Bearer ***` antes de gravar. Teste: escrever 6 MB em linhas → existe `app.log` e `app.log.1`; a linha com o token sai redigida.
**Verifique:** `pnpm test -- logging` → verde.

**Passo 6 — Ligar tudo em `index.ts` (arquivos: `desktop/src/main/index.ts`, `desktop/src/main/paths.ts`; ~60 min)**
Fluxo: `app.whenReady` → `paths.ts` resolve `dataDir`, `resourcesDir` (`process.resourcesPath` empacotado; `desktop/resources` em dev) e `staticDir` → `Supervisor.start()` → `cookies.set` → `createMainWindow("http://127.0.0.1:<porta>/")`. Tela de carregamento enquanto sobe e tela de erro se falhar (HTML estático em `desktop/src/main/screens/`). `before-quit`: `supervisor.stop()`. Em dev (`!app.isPackaged`) aceite `AUTOCHANNEL_DEV_BACKEND=<url>` para apontar a um backend já rodando (sem iniciar o filho).
**Verifique:** `pnpm build && pnpm dev` com o backend empacotado em `backend/dist/` → abre a SPA do Auto-Channel (onboarding); `Get-Process autochannel-server` mostra 1 processo; fechar o app o encerra.

**Passo 7 — Fechamento (~25 min)**
Gates do desktop e do backend · segurança: `grep -rn "0.0.0.0" desktop/src` → nada; revisão do `security-auditor` (cookie, ambiente do filho, `taskkill`, arquivos de log) · marcar `- [x] **F2-T04**` · commit: `feat(desktop): supervisor do backend com porta aleatória, token por instância e cookie`.

---

### F2-T05 · KEK no `safeStorage` (DPAPI do usuário)
**Branch:** `feat/f2-t05-kek-safestorage` · **Tempo:** ~4 h (5 passos) · **Depende de:** F2-T04, F0-T11
**Leia antes:** `docs/ARQUITETURA.md` §6 (Credenciais), F0-T11 ([F0-1](F0-1-base.md)). Context7: `/electron/electron` (`safeStorage`, métodos assíncronos).
**Resultado observável:** na 1ª execução o app gera a KEK, guarda-a cifrada com a DPAPI do usuário e a entrega ao backend; nas seguintes, reaproveita; credenciais continuam legíveis após reiniciar.

**Passo 1 — Abstração testável (arquivo: `desktop/src/main/secrets.ts`; ~60 min)**
```ts
export interface SecretVault {
  isAvailable(): Promise<boolean>;
  encrypt(plain: string): Promise<Buffer>;
  decrypt(blob: Buffer): Promise<string>;
}
export class SafeStorageVault implements SecretVault {
  async isAvailable() { return safeStorage.isAsyncEncryptionAvailable(); }
  async encrypt(p: string) { return safeStorage.encryptStringAsync(p); }
  async decrypt(b: Buffer) { return (await safeStorage.decryptStringAsync(b)).result; }
}
```
Ajuste à versão do Electron instalada: se `shouldReEncrypt` vier `true`, rechame `decryptStringAsync` e **regrave** o blob. Testes usam um `FakeVault` (cifra trivial) — **nunca** o `safeStorage` real.
**Verifique:** `pnpm typecheck` → verde.

**Passo 2 — Carregar ou criar a KEK (arquivo: `desktop/src/main/secrets.ts`; ~70 min)**
```ts
export async function loadOrCreateKek(vault: SecretVault, file: string): Promise<string> {
  if (!(await vault.isAvailable())) throw new KekUnavailableError();
  if (existsSync(file)) return vault.decrypt(await readFile(file));   // string base64 de 32 bytes
  const kekB64 = randomBytes(32).toString("base64");
  await writeFile(file + ".tmp", await vault.encrypt(kekB64));
  await rename(file + ".tmp", file);                                  // escrita atômica
  return kekB64;
}
```
Arquivo: `%APPDATA%\Auto-Channel\kek.bin`. Se `decrypt` falhar (arquivo de outro usuário/máquina), lança `KekUndecryptableError` (tratado no T14). **Nunca** sobrescreve um `kek.bin` existente (perderia todas as credenciais).
Testes (FakeVault): 1ª chamada cria o arquivo e devolve 44 caracteres base64; 2ª devolve a **mesma**; arquivo corrompido → `KekUndecryptableError` e o arquivo **continua igual**; `isAvailable` falso → `KekUnavailableError`.
**Verifique:** `pnpm test -- secrets` → verde.

**Passo 3 — Entregar ao backend (arquivo: `desktop/src/main/index.ts`; ~35 min)**
Antes do `Supervisor.start()`, `kekB64 = await loadOrCreateKek(...)` → `buildEnv({ kekB64, ... })` (T04). Se `KekUnavailableError`: mostre a tela "O Windows não liberou o armazenamento seguro" com a ação **Sair** e **não** inicie o backend.
**Verifique:** no app, salvar a chave do Gemini no onboarding, fechar, abrir → a credencial aparece com `••••last4`.

**Passo 4 — Prova de que a KEK não vaza (arquivo: `desktop/src/main/secrets.test.ts`; ~40 min)**
Teste: a saída do `buildEnv` contém `APP_MASTER_KEY`, mas o **log redigido** (T04) não a contém; `grep -rn "APP_MASTER_KEY" desktop/src` → só em `env.ts` e testes. Teste de integração manual documentado: o conteúdo de `kek.bin` não contém o texto base64 da KEK (`Select-String` no arquivo → nada).
**Verifique:** testes passam.

**Passo 5 — Fechamento (~15 min)**
Gate do desktop · registrar em `docs/seguranca/segredos.md` (crie curto se não existir) o modelo: KEK por usuário do Windows, onde fica, o que acontece ao copiar a pasta de dados para outro PC (credenciais precisam ser digitadas de novo) · marcar `- [x] **F2-T05**` · commit: `feat(desktop): KEK protegida pelo safeStorage entregue ao backend`. Peça revisão ao `security-auditor`.

---

### F2-T06 · Bandeja, auto-início, notificações e "Sair do Auto-Channel"
**Branch:** `feat/f2-t06-tray-quit` · **Tempo:** ~6 h (6 passos) · **Depende de:** F2-T04
**Leia antes:** `docs/ARQUITETURA.md` §6 (botão Sair), F0-T26 ([F0-3](F0-3-login-manual-externa.md)). Context7: `/electron/electron` (`Tray`, `Notification`, `app.setLoginItemSettings`).
**Resultado observável:** o ícone na bandeja abre/oculta a janela e tem "Sair"; fechar no `X` só minimiza (configurável); "Sair do Auto-Channel" pergunta antes se há render ou upload em andamento.

**Passo 1 — Configuração do desktop (arquivo: `desktop/src/main/desktop-config.ts`; ~45 min)**
Arquivo `%APPDATA%\Auto-Channel\desktop-config.json` (validado com `zod`; `pnpm add zod`): `{ "closeToTray": true, "autoStart": false, "notifications": true }`. `load()` devolve padrões se ausente/corrompido (**nunca** lança); `save()` é atômico. Teste: arquivo inválido → padrões; salvar e reler.
**Verifique:** `pnpm test -- desktop-config` → verde.

**Passo 2 — Bandeja (arquivos: `desktop/src/main/tray.ts`, `desktop/resources/icons/tray.png`; ~60 min)**
> **Etapa final (verificação manual e ícone).** O menu e a regra de fechar no `X` estão testados. Fechar no `X` e clicar no ícone exigem a sua máquina, e o ícone definitivo é seu. O ícone atual é provisório. Para o pacote, `desktop/resources/icons` precisa entrar no `extraResources` do electron-builder (F2-T09).
`new Tray(icon)`; menu: **Abrir Auto-Channel**, **Fila** (abre `/queue`), separador, **Sair do Auto-Channel**. Clique simples alterna mostrar/ocultar. Ícone 16×16 e 32×32 (peça ao usuário o ícone definitivo; use um quadrado com a cor `--accent` provisório). Evento da janela `close`: se `closeToTray` e **não** está saindo, `event.preventDefault(); win.hide()`.
**Verifique:** com o app aberto, fechar no `X` esconde a janela e o ícone continua; clicar no ícone mostra.

**Passo 3 — Sair com confirmação (arquivo: `desktop/src/main/quit.ts`; ~90 min)**
> **Etapa final (verificação manual).** A lógica (com e sem trabalho, cancelar, segundo plano, falha de rede) está testada. Gerar jobs de teste na Fila e pedir Sair é uma checagem manual na sua máquina.
`requestQuit()`: (1) consulta `GET /api/v1/jobs?status=leased&limit=1` e `GET /api/v1/jobs?type=publish.upload&status=queued&limit=1` com `Authorization: Bearer <token>` (o token vive só no main); (2) se há trabalho, `dialog.showMessageBox` ("Há um render ou envio em andamento. Sair agora vai interrompê-lo; ele será retomado na próxima abertura." botões **Continuar em segundo plano** / **Sair mesmo assim** / **Cancelar**); (3) em "Sair": `isQuitting = true`, `supervisor.stop()` (graceful, T04), destrói a `Tray`, `app.quit()`. Ligue ao IPC `IPC.quit` (T01) — é o que a SPA chama via `window.autochannel.quit()` (F0-T26). Estado de erro de rede na consulta → **trata como "há trabalho"** (pergunta).
Testes com `fetch` falso: sem trabalho → sai direto; com trabalho → mostra o diálogo; "Cancelar" → não sai; falha de rede → pergunta.
**Verifique:** `pnpm test -- quit` → verde; manual: gere jobs de teste (tela da Fila), peça Sair → o diálogo aparece.

**Passo 4 — Auto-início (arquivo: `desktop/src/main/autostart.ts`; ~35 min)**
`app.setLoginItemSettings({ openAtLogin: cfg.autoStart, args: ["--hidden"] })`; com `--hidden`, a janela **não** abre (só a bandeja). Só ativa em app empacotado (`app.isPackaged`). IPC novo `IPC.setAutoStart` tipado. Teste: `autostart(true)` chama a API com `openAtLogin: true` (mock).
**Verifique:** `pnpm test -- autostart` → verde.

**Passo 5 — Notificações nativas (arquivo: `desktop/src/main/notifications.ts`; ~60 min)**
O main assina o SSE do backend (`/api/v1/events`, com o cookie/token) e mostra `new Notification({ title, body })` para: produção em `REVIEW` ("Vídeo pronto para aprovar"), falha (`FAILED`), publicação concluída, `quota.exhausted`, `storage.alert`. Clique abre a rota certa. Respeita `notifications: false`. Reconexão automática do SSE com *backoff*. Teste: evento `production.updated` com estado `REVIEW` → 1 notificação; com `notifications:false` → nenhuma.
**Verifique:** `pnpm test -- notifications` → verde.

**Passo 6 — Fechamento (~25 min)**
Gate do desktop · `grep -rn "ipcRenderer" desktop/src/main` → nada (o main usa `ipcMain`) · revisão do `security-auditor` (IPC novo, token no main) e do `ui-reviewer` (textos pt-BR dos diálogos) · marcar `- [x] **F2-T06**` · commit: `feat(desktop): bandeja, auto-início, notificações e saída segura`.

---

### F2-T07 · Primeira execução: benchmark, perfil de render e GPU/VRAM
**Branch:** `feat/f2-t07-first-run-benchmark` · **Tempo:** ~6 h (6 passos) · **Depende de:** F2-T03, F2-T04
**Leia antes:** `docs/ARQUITETURA.md` §2 e §4.4, `render/profile.py` (F1-T12), onboarding (F0-T17b, [F0-2](F0-2-fila-e-ui.md)).
**Resultado observável:** no onboarding aparece o passo "Seu computador": mede o encode, mostra GPU/VRAM e sugere o perfil (720p/`veryfast`/1 slot ou melhor).

**Passo 1 — Benchmark de encode, função pura de decisão (arquivo: `autochannel/system/benchmark.py`; ~60 min)**
```python
@dataclass(frozen=True)
class BenchResult:
    realtime_factor: float      # segundos de vídeo codificados por segundo de relógio
    cpu_count: int
    ram_gb: float

def recommend_profile(b: BenchResult, hw_encoders: set[str]) -> dict[str, Any]: ...
```
Regras (tabela): `realtime_factor < 0.8` → `{"resolution": "720p", "preset": "ultrafast", "slots": 1, "encoder": "libx264"}`; `0.8 ≤ x < 2.0` → `720p`, `veryfast`, 1 slot; `x ≥ 2.0` e `ram_gb ≥ 12` e `cpu_count ≥ 8` → `1080p`, `veryfast`, 2 slots; se `h264_nvenc` (ou `qsv`/`amf`) **testado e utilizável** (T03) e `x < 2.0` → mantém 720p mas `encoder` = o de hardware. Nunca recomenda mais que 2 slots.
Testes em tabela com os 4 casos acima (valores concretos: `0.5`, `1.2`, `3.0` com 16 GB/12 CPUs, `1.2` com `h264_nvenc`).
**Verifique:** `uv run pytest tests/unit/system/test_benchmark.py -q` → verde.

**Passo 2 — Medir de verdade (arquivo: `autochannel/system/benchmark.py`; ~70 min)**
`async def run_encode_benchmark()`: gera 5 s de `testsrc2` 1280×720 a 30 fps e codifica com o perfil padrão (`libx264 veryfast crf 23`), medindo o tempo de relógio (`time.perf_counter`); `realtime_factor = 5 / elapsed`. RAM com `psutil` (`uv add psutil`), `os.cpu_count()`. Roda em **job** `system.benchmark` (`required_capability="ffmpeg"`), nunca no processo da API.
Teste de integração com FFmpeg real curto (1 s): devolve `realtime_factor > 0`.
**Verifique:** `uv run pytest tests/integration/system/test_benchmark_job.py -q` → verde.

**Passo 3 — Endpoints e aplicação do perfil (arquivo: `api/v1/system.py`; ~45 min)**
`POST /api/v1/system/benchmark` → 202 `{job_id}`; `GET /api/v1/system/benchmark` → último resultado + recomendação; `POST /api/v1/system/benchmark/actions/apply` grava a recomendação nos namespaces `render` e `video` (F0-T12) com auditoria.
**Verifique:** teste de API: aplicar atualiza `render.preset` e `video.resolution`.

**Passo 4 — GPU/VRAM no processo principal (arquivos: `desktop/src/main/gpu.ts`, `desktop/src/shared/ipc.ts`; ~60 min)**
```ts
// executa SEM shell, com timeout de 5 s
execFile("nvidia-smi", ["--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], { timeout: 5000, windowsHide: true })
```
Parseia `"NVIDIA GeForce RTX 3060, 12288"` → `{ vendor: "nvidia", name, vramMb: 12288 }`; ausência do `nvidia-smi` → `{ vendor: "unknown" }` (nunca erro). IPC tipado `IPC.gpuInfo`. (Só NVIDIA por ora: o ComfyUI da F3 exige.) Teste do *parser* com 3 saídas (RTX, duas GPUs → usa a primeira, vazio). `child_process` só em `src/main/sidecar/` (regra do T01): crie `src/main/sidecar/exec.ts` com `runTool()` e importe-o aqui.
**Verifique:** `pnpm test -- gpu` → verde.

**Passo 5 — Tela "Seu computador" (arquivos: `frontend/src/features/onboarding/StepComputer.tsx`, teste; ~90 min)**
Novo passo opcional do assistente (entre "Voz" e "Primeiro projeto"): botão **Medir meu computador** (job com `JobProgress`), resultado em linguagem simples ("Seu PC codifica ~1,2× mais rápido que o tempo real: usaremos 720p"), GPU/VRAM (via `window.autochannel?.gpuInfo()`, ausente no navegador → omite), botões **Usar esta configuração** e **Ajustar depois**. Pulável; sem o passo, o padrão do plano (720p, `veryfast`, 1 slot) permanece. Textos em `pt-BR.json`; `jest-axe`.
**Verifique:** `pnpm lint && pnpm typecheck && pnpm test` (frontend) → verde.

**Passo 6 — Fechamento (~20 min)**
Gates do backend, do frontend e do desktop · `# TODO(F2-T18)` manual (Configurações › Render) · revisão do `ui-reviewer` · marcar `- [x] **F2-T07**` · commit: `feat(system): benchmark de encode, recomendação de perfil e detecção de GPU`.

---

### F2-T08 · Backup e restauração (SQLite + storage + configurações em `.zip`)
**Branch:** `feat/f2-t08-backup-restore` · **Tempo:** ~8 h (7 passos; passos 5 e 7 na Etapa final) · **Depende de:** F2-T04
**Leia antes:** `docs/ARQUITETURA.md` §4.7 e §8.1, `docs/MODELO-DADOS.md` (retenção de assets). Documentação do SQLite: *Online Backup API* (`sqlite3.Connection.backup`). Peça revisão ao `security-auditor` (zip e caminhos).
**Resultado observável:** gerar um backup `.zip` com a API (banco consistente com o app rodando) e restaurá-lo em uma pasta limpa; o app abre com os mesmos projetos.

> **Aviso de credenciais:** o backup contém as credenciais **cifradas**, mas **não** a KEK (ela fica no `safeStorage` do Windows, F2-T05). Restaurar no **mesmo** usuário do Windows funciona; em outro PC/usuário as credenciais ficam inválidas e precisam ser digitadas de novo (T14 trata a mensagem). O usuário deve ser avisado na tela (T08 passo 6).

**Passo 1 — Cópia consistente do banco (arquivo: `autochannel/backup/sqlite_copy.py`; ~50 min)**
```python
def backup_sqlite(src: Path, dst: Path) -> None:
    with closing(sqlite3.connect(src)) as s, closing(sqlite3.connect(dst)) as d:
        s.backup(d)          # API de backup online: seguro com o app rodando (WAL)
        d.execute("PRAGMA integrity_check")
```
Roda em `asyncio.to_thread`. Teste: criar um banco com 1000 linhas, abrir outra conexão escrevendo durante o backup, e conferir que o `dst` passa em `PRAGMA integrity_check == "ok"` e tem as linhas anteriores ao início.
**Verifique:** `uv run pytest tests/integration/backup/test_sqlite_copy.py -q` → verde.

**Passo 2 — Manifesto e escolha do que entra (arquivo: `autochannel/backup/manifest.py`; ~60 min)**
`manifest.json` dentro do zip: `{"format": 1, "app_version": "0.1.0", "created_at": "…Z", "scope": "data|full", "db_sha256": "…", "files": [{"path": "storage/…", "sha256": "…", "size": 123}], "kek_included": false}`. `scope="data"` (padrão): banco + assets `permanent` e `until_published` do tipo `render`/`thumbnail`/`audio`/`logo`/`music`/`font` (o que **não** se regenera de graça), sem segmentos nem pôsteres. `scope="full"`: todo o storage. Função pura `select_files(assets, scope)` com testes (asset `segment` fora no `data`; `thumbnail` dentro).
**Verifique:** `uv run pytest tests/unit/backup -q` → verde.

**Passo 3 — Criar o `.zip` (arquivo: `autochannel/backup/create.py`; ~80 min)**
`create_backup(scope) -> Path` grava em `<dados>/backups/autochannel-AAAAMMDD-HHMMSS.zip` (**só** nessa pasta; o caminho de destino **nunca** vem do cliente), usando `zipfile.ZipFile(..., ZIP_DEFLATED)`, em fluxo (sem carregar arquivos grandes em memória). Calcula SHA-256 de cada arquivo para o manifesto. Retenção: mantém os últimos **5** backups automáticos. Endpoint `POST /api/v1/system/backup` (`{"scope": "data"}`) → 202 `{job_id}` (job `backup.create`, `ffmpeg` não necessário → `io`); `GET /api/v1/system/backups` lista (nome, tamanho, data).
Teste: backup do projeto de teste contém `manifest.json`, `autochannel.db` e os arquivos selecionados; os SHA-256 do manifesto batem.
**Verifique:** `uv run pytest tests/integration/backup/test_create.py -q` → verde.

**Passo 4 — Restaurar com segurança (arquivo: `autochannel/backup/restore.py`; ~100 min)**
`restore_backup(zip_path, data_dir)` — **só com o backend parado** (comando offline): (1) abre o zip e valida o manifesto (`format == 1`, `app_version` ≤ versão atual; versão maior → erro "backup de versão mais nova"); (2) **proteção contra *zip slip***: rejeita entrada com caminho absoluto, `..` ou que resolva fora de `data_dir`; (3) confere cada SHA-256; (4) confere o tamanho de cada entrada com o manifesto e se cabe em disco (contra *zip bomb*), recusa nomes que colidem no NTFS e extrai para `<dados>.restore-tmp-<id>/`; (5) `PRAGMA integrity_check` no banco extraído e recusa de revisão do Alembic desconhecida (backup de versão mais nova); jobs `queued`/`leased` do snapshot viram `cancelled` (não rodam de novo); recusa também se o banco atual está em uso por outro escritor; (6) só então **troca**: renomeia a pasta atual para `<dados>.antes-da-restauracao-AAAAMMDD-HHMMSS/` (mantida; **não apaga**) e move a nova para o lugar. Qualquer falha antes do passo 6 deixa os dados atuais **intactos**. Depois da troca, rode as migrações (`serve` faz). CLI: `autochannel restore <arquivo.zip> [--data-dir <pasta>]`.
Testes: restauração feliz; zip com entrada `../evil.txt` → rejeitado e nada extraído; SHA-256 adulterado → rejeitado; banco corrompido no zip → rejeitado; versão futura → erro; dados atuais intactos em todos os casos de falha.
**Verifique:** `uv run pytest tests/integration/backup/test_restore.py -q` → todos passam.

**Passo 5 — Fluxo no desktop (Etapa final) (arquivo: `desktop/src/main/backup.ts`; ~90 min)**
> **Etapa final.** Depende de `runTool()` em `desktop/src/main/sidecar/exec.ts`, que a F2-T07 (passo 4) cria e ainda não existe. Não implemente este passo antes dela. O restante da tarefa (backend, API e tela) já está pronto e testado.
Exportar: a SPA chama IPC `IPC.backupCreate` → o main chama `POST /api/v1/system/backup`, espera o job e abre `dialog.showSaveDialog` (padrão `Documentos\Auto-Channel\`) e **copia** o zip gerado para o destino escolhido (o backend nunca escreve fora de `backups/`). Restaurar: `dialog.showOpenDialog` (filtro `.zip`) → `ConfirmDialog` da SPA já confirmou → main: `supervisor.stop()` → executa `autochannel-server.exe restore <zip> --data-dir <dados>` (via `runTool`, T07) → mostra o resultado → `supervisor.start()` e recarrega a janela. Se a restauração falhar, a pasta antiga continua intacta e o app reinicia com ela.
Teste com `runTool` falso: falha na restauração → o supervisor é reiniciado com os dados antigos; sucesso → reinicia.
**Verifique:** `pnpm test -- backup` → verde.

**Passo 6 — Tela Configurações › Backup (arquivos: `frontend/src/features/settings/backup/BackupPage.tsx`, teste; ~80 min)**
Rota `/settings/backup`: lista de backups, **Criar backup agora** (escolha "Essencial" = `data` ou "Completo" = `full`, com o tamanho estimado), **Restaurar de um arquivo…** (diálogo de confirmação em duas etapas, com o aviso das credenciais e "uma cópia dos dados atuais será mantida"), pasta dos backups. Sem `window.autochannel` (navegador): mostra só a lista e a criação em `backups/`.
**Verifique:** `pnpm lint && pnpm typecheck && pnpm test` (frontend) → verde.

**Passo 7 — Fechamento (Etapa final) (~25 min)**
> **Etapa final.** Fica junto com o passo 5: gates do desktop, revisão do `security-auditor` (zip slip, destino do arquivo, IPC) e `TODO(F2-T18)`. Os gates do backend e do frontend já passaram nos passos 1 a 4 e 6.
Gates do backend, do frontend e do desktop · revisão do `security-auditor` (zip slip, destino do arquivo, IPC) · `# TODO(F2-T18)` manual (Backup) · marcar `- [x] **F2-T08**` · commit: `feat(backup): backup online do SQLite com manifesto, restauração segura e telas`.

---

### F2-T09 · electron-builder (NSIS por usuário) + electron-updater via GitHub Releases
**Branch:** `feat/f2-t09-builder-updater` · **Tempo:** ~7 h (6 passos) · **Depende de:** F2-T04
**Leia antes:** ADR-011 (instalação por usuário), `docs/ARQUITETURA.md` §8.1. Context7: `/electron-userland/electron-builder` (NSIS, `extraResources`, `publish`), `electron-updater` (`autoUpdater`, eventos, `quitAndInstall`).
**Resultado observável:** `pnpm dist` gera `release/Auto-Channel-Setup-<versão>.exe` que instala **sem admin**, em português, com licença e escolha de pasta; o app verifica atualizações no GitHub.

> **Ação do usuário (Etapa final, passo 6):** criar o *release* no GitHub (tag) e fornecer o `GH_TOKEN` ao CI (secret do repositório). Nesta tarefa o `release.yml` só é escrito e validado como YAML; `pnpm dist` roda **local**, sem `--publish`. O executor **não** faz push, não cria tag e não publica.

**Passo 1 — Dependências e `electron-builder.yml` (arquivo: `desktop/electron-builder.yml`; ~70 min)**
```bash
cd desktop && pnpm add -D electron-builder && pnpm add electron-updater electron-log
```
```yaml
appId: com.jherodek.autochannel
productName: Auto-Channel
copyright: Copyright © jherodek — Apache-2.0
directories: { output: release, buildResources: build }
files: ["dist/**", "package.json"]
extraResources:
  - { from: "../backend/dist/autochannel-server", to: "backend" }
  - { from: "resources/ffmpeg", to: "ffmpeg" }
  - { from: "resources/legal", to: "legal" }
  - { from: "../frontend/dist", to: "web" }
win:
  target: [{ target: nsis, arch: [x64] }]
  requestedExecutionLevel: asInvoker      # SEM admin
  icon: build/icon.ico
nsis:
  oneClick: false
  perMachine: false                       # instalação por usuário (ADR-011)
  allowToChangeInstallationDirectory: true
  license: build/license.txt
  language: "1046"                        # pt-BR
  installerLanguages: [pt_BR]
  deleteAppDataOnUninstall: false
  include: build/installer.nsh            # entra no T10a
publish: { provider: github, owner: JHerodek, repo: auto-channel }
```
`build/license.txt` = cópia do texto da Apache 2.0 (script `scripts/build-desktop-resources` a regenera a partir do `LICENSE`); `build/icon.ico` provisório (peça o definitivo ao usuário). Confirme as chaves atuais (`installerLanguages`, `language`) na documentação do electron-builder: se divergirem, vale a documentação.
**Verifique:** `pnpm exec electron-builder --dir` → gera `release/win-unpacked/Auto-Channel.exe` com `resources/backend/autochannel-server.exe`, `resources/ffmpeg/ffmpeg.exe` e `resources/web/index.html`.

**Passo 2 — Caminhos empacotados (arquivo: `desktop/src/main/paths.ts`; ~35 min)**
`resourcesDir = app.isPackaged ? process.resourcesPath : path.join(__dirname, "../../resources")`; `backendExe = path.join(resourcesDir, "backend", "autochannel-server.exe")`; `staticDir = path.join(resourcesDir, "web")`. Teste (mock de `app`): empacotado usa `process.resourcesPath`.
**Verifique:** `pnpm test -- paths` → verde; abrir `release/win-unpacked/Auto-Channel.exe` → o app funciona **sem** nada instalado (Python/Node ausentes do PATH).

**Passo 3 — Gerar o instalador (arquivos: `desktop/package.json`, `scripts/build-all.ps1`; ~45 min)**
Script na raiz que encadeia: `scripts/fetch-ffmpeg --dest desktop/resources/ffmpeg` → `pnpm build` (frontend) → `scripts/build-backend` (T02) → `pnpm build` e `pnpm dist` (desktop). Script `"dist": "pnpm build && electron-builder --win nsis --publish never"`.
**Verifique:** `pwsh scripts/build-all.ps1` → `desktop/release/Auto-Channel-Setup-0.1.0.exe` existe (≈ 350–450 MB; confira o tamanho e anote).
Se falhar: arquivo `extraResources` inexistente → rode antes os passos de build que o geram.

**Passo 4 — Atualização automática (arquivo: `desktop/src/main/updater.ts`; ~90 min)**
```ts
import { autoUpdater } from "electron-updater";
autoUpdater.autoDownload = false;
autoUpdater.logger = log;                       // electron-log
autoUpdater.crossOriginHeaders = () => [];      // nada de cabeçalhos para outra origem
```
Fluxo: ao iniciar (após 30 s) e a cada 6 h → `checkForUpdates()`; `update-available` → notificação com **Baixar**; `update-downloaded` → **Reiniciar para atualizar**: antes de `quitAndInstall`, chame `supervisor.stop()` (T04) e verifique jobs em andamento (T06 `requestQuit`). A assinatura de `quitAndInstall` depende da versão instalada (a v27 usa objeto `{ isSilent, isForceRunAfter }`; confira). **Só atualiza em app empacotado** e nunca instala sozinho sem o usuário. Toda a configuração do repositório é explícita (`owner`/`repo` no `electron-builder.yml`).
Teste com `autoUpdater` simulado (EventEmitter): evento `update-available` → notificação; `update-downloaded` → chama `supervisor.stop()` **antes** de `quitAndInstall`.
**Verifique:** `pnpm test -- updater` → verde.

**Passo 5 — Instalar e abrir (Etapa final) (manual; ~40 min)**
> **Etapa final.** Exige rodar o instalador na sua máquina, então fica para o fim, junto com a trilha externa. O código deste passo (`electron-builder --dir` e `pnpm dist`) já foi verificado.
Rode `Auto-Channel-Setup-0.1.0.exe` **na sua máquina**: o instalador **não** pede administrador (sem o escudo do UAC), mostra a licença e a pasta, instala em `%LOCALAPPDATA%\Programs\Auto-Channel`, cria atalhos, e o app abre e passa pelo onboarding. Confirme em **Configurações › Aplicativos** a entrada "Auto-Channel". (A fumaça completa em VM limpa é o T17.)
**Verifique:** `Get-ChildItem "$env:LOCALAPPDATA\Programs\Auto-Channel\resources"` → lista `backend`, `ffmpeg`, `legal`, `web`.

**Passo 6 — Fluxo de release no CI (arquivo: `.github/workflows/release.yml`; ~60 min)**
> O workflow foi escrito e validado como YAML. A tag e a publicação são da Etapa final.
```yaml
name: Release
on:
  push: { tags: ["v*"] }
permissions: { contents: write }
jobs:
  windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - uses: pnpm/action-setup@v4
      - uses: actions/setup-node@v4
        with: { node-version: 22 }
      - run: pwsh scripts/build-all.ps1
      - run: pnpm exec electron-builder --win nsis --publish always
        working-directory: desktop
        env: { GH_TOKEN: "${{ secrets.GITHUB_TOKEN }}" }
```
**Ação do usuário (Etapa final):** criar a tag (`git tag v0.1.0` e `git push origin v0.1.0`) quando quiser publicar, e conferir se o *release* nasce como **rascunho** (a configuração `releaseType: draft` do `publish` evita publicar sem querer; confirme na documentação).
**Verifique:** `python -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml'))"` → sem erro.
**Fechamento:** gate do desktop · `desktop/release/` no `.gitignore` · documentar em `docs/guias/instalacao-desktop.md` o comando de build e o fluxo de release · marcar `- [x] **F2-T09**` · commit: `build(desktop): instalador NSIS por usuário e atualização via GitHub Releases`.
