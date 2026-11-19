import { app, BrowserWindow, dialog, ipcMain, IpcMainInvokeEvent, session, shell } from "electron";
import log from "electron-log/main";
import { autoUpdater } from "electron-updater";
import fs from "node:fs";
import path from "node:path";
import { createMainWindow } from "./window";
import { assertTrustedSender } from "./security";
import { IPC } from "../shared/ipc";
import { Logs } from "./logging";
import { resolvePaths } from "./paths";
import { errorScreenUrl, loadingScreenUrl } from "./screens";
import { buildEnv, generateToken } from "./sidecar/env";
import { setTokenCookie } from "./sidecar/cookie";
import { parseDevBackend } from "./sidecar/devBackend";
import { Supervisor } from "./sidecar/supervisor";
import { loadOrCreateKek } from "./secrets";
import { SafeStorageVault } from "./vault";
import { UpdateController } from "./updater";

// Antes de whenReady: a pasta de dados fica sempre em %APPDATA%\Auto-Channel.
app.setName("Auto-Channel");
app.setPath("userData", path.join(app.getPath("appData"), "Auto-Channel"));

// O que a janela mostra agora: tela de carregamento, de erro ou o app. O IPC só é aceito de lá.
let currentUrl = loadingScreenUrl();
let mainWindow: BrowserWindow | undefined;
let supervisor: Supervisor | undefined;
let logs: Logs | undefined;
let quitting = false;
// KEK do cofre do sistema (F2-T05), entregue ao backend como APP_MASTER_KEY a cada início.
let kekB64 = "";
// Atualização automática (F2-T09): só existe no app empacotado.
let updates: UpdateController | undefined;

function trusted(event: IpcMainInvokeEvent): void {
  assertTrustedSender(event.senderFrame?.url ?? "", currentUrl);
}

function show(url: string): void {
  currentUrl = url;
  void mainWindow?.loadURL(url);
}

function showError(message: string): void {
  logs?.error(message);
  show(errorScreenUrl(message));
}

/** Em desenvolvimento, aponta a janela para um backend já rodando (sem iniciar o filho). */
async function useDevBackend(raw: string): Promise<void> {
  const dev = parseDevBackend(raw);
  if (!dev) {
    showError("AUTOCHANNEL_DEV_BACKEND precisa ser http://127.0.0.1:<porta> (ou localhost).");
    return;
  }
  const token = process.env.AUTOCHANNEL_DEV_TOKEN;
  if (token) {
    logs?.addSecret(token);
    await setTokenCookie(session.defaultSession, dev.port, token);
  }
  logs?.info(`backend de desenvolvimento em ${dev.url}`);
  show(dev.url);
}

/** Lê (ou cria, na 1ª vez) a KEK e a registra como segredo do log antes de qualquer uso. */
async function loadKek(): Promise<string> {
  const key = await loadOrCreateKek(
    new SafeStorageVault(),
    path.join(app.getPath("userData"), "kek.bin"),
  );
  logs?.addSecret(key);
  return key;
}

async function startBackend(): Promise<void> {
  show(loadingScreenUrl());
  try {
    const devBackend = app.isPackaged ? undefined : process.env.AUTOCHANNEL_DEV_BACKEND;
    if (devBackend) {
      await useDevBackend(devBackend);
      return;
    }
    if (!supervisor) {
      throw new Error("Supervisor não inicializado.");
    }
    // Sem KEK o backend não sobe: a mensagem do erro vai para a tela de erro.
    kekB64 = await loadKek();
    const { port, token } = await supervisor.start();
    // Antes de carregar a página: o cookie precisa existir na primeira requisição.
    await setTokenCookie(session.defaultSession, port, token);
    logs?.info(`backend pronto na porta ${String(port)}`);
    show(`http://127.0.0.1:${String(port)}/`);
  } catch (error) {
    showError(error instanceof Error ? error.message : "Falha desconhecida ao iniciar o backend.");
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  ipcMain.handle(IPC.version, (event) => {
    trusted(event);
    return app.getVersion();
  });
  ipcMain.handle(IPC.quit, (event) => {
    trusted(event);
    app.quit();
  });
  ipcMain.handle(IPC.retryBackend, async (event) => {
    trusted(event);
    await startBackend();
  });
  ipcMain.handle(IPC.openLogs, async (event) => {
    trusted(event);
    await shell.openPath(resolvePaths(pathsInput()).logsDir);
  });

  // Encerra o backend antes de sair: o `before-quit` espera o `stop()` e só então sai de fato.
  app.on("before-quit", (event) => {
    if (quitting || !supervisor) {
      return;
    }
    event.preventDefault();
    quitting = true;
    void supervisor.stop().finally(() => {
      app.quit();
    });
  });

  void app.whenReady().then(() => {
    // Nenhuma permissão (câmera, microfone, notificações, geolocalização...) é concedida
    // por padrão. Liberar caso a caso, se algum recurso precisar.
    const ses = session.defaultSession;
    ses.setPermissionRequestHandler((_webContents, _permission, callback) => {
      callback(false);
    });
    ses.setPermissionCheckHandler(() => false);

    const paths = resolvePaths(pathsInput());
    logs = new Logs(paths.logsDir);
    logs.info(`Auto-Channel ${app.getVersion()} iniciando`);
    // O filho roda dentro da pasta de dados (e não na pasta atual do Electron).
    fs.mkdirSync(paths.dataDir, { recursive: true });

    supervisor = new Supervisor({
      exe: paths.backendExe,
      cwd: paths.dataDir,
      // Token novo a cada início (inclusive em "Tentar de novo"), registrado como segredo do
      // log antes de o backend subir: nada com o token chega ao arquivo.
      makeToken: () => {
        const instanceToken = generateToken();
        logs?.addSecret(instanceToken);
        return instanceToken;
      },
      makeEnv: ({ token: instanceToken }) =>
        buildEnv({
          token: instanceToken,
          dataDir: paths.dataDir,
          kekB64,
          resourcesDir: paths.resourcesDir,
          staticDir: paths.staticDir,
        }),
      onLog: (stream, line) => {
        logs?.backend(stream, line);
      },
    });
    supervisor.on("restarting", (info: { attempt: number; delayMs: number }) => {
      logs?.error(`backend caiu; reinício ${String(info.attempt)} em ${String(info.delayMs)} ms`);
    });
    supervisor.on("failed", (info: { reason: string }) => {
      showError(`${info.reason} Veja o log para o motivo.`);
    });

    if (app.isPackaged) {
      autoUpdater.logger = log;
      updates = new UpdateController(autoUpdater, {
        confirmDownload: async (version) => {
          const { response } = await dialog.showMessageBox({
            type: "info",
            title: "Auto-Channel",
            message: `Versão ${version} disponível`,
            detail: "A atualização é baixada em segundo plano. Você escolhe quando reiniciar.",
            buttons: ["Baixar", "Agora não"],
            defaultId: 0,
            cancelId: 1,
          });
          return response === 0;
        },
        confirmRestart: async (version) => {
          const { response } = await dialog.showMessageBox({
            type: "info",
            title: "Auto-Channel",
            message: `Versão ${version} pronta para instalar`,
            detail: "Reiniciar agora fecha o app e instala a atualização.",
            buttons: ["Reiniciar para atualizar", "Depois"],
            defaultId: 0,
            cancelId: 1,
          });
          return response === 0;
        },
        stopBackend: async () => {
          // `quitting` faz o before-quit deixar o app sair; o backend já é parado aqui.
          quitting = true;
          await supervisor?.stop();
        },
        logError: (message) => {
          logs?.error(message);
        },
      });
      updates.start();
    }
    mainWindow = createMainWindow(currentUrl, () => currentUrl);
    void startBackend();
  });
}

function pathsInput(): Parameters<typeof resolvePaths>[0] {
  return {
    isPackaged: app.isPackaged,
    platform: process.platform,
    appData: app.getPath("appData"),
    resourcesPath: process.resourcesPath,
    appPath: app.getAppPath(),
  };
}
