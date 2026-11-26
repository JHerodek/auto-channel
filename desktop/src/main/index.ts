import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  IpcMainInvokeEvent,
  Notification,
  session,
  shell,
  Tray,
} from "electron";
import log from "electron-log/main";
import { autoUpdater } from "electron-updater";
import fs from "node:fs";
import path from "node:path";
import { createMainWindow } from "./window";
import { defaultConfig, loadConfig, saveConfig, type DesktopConfig } from "./desktop-config";
import { createTray, setTrayAgentLabel } from "./tray";
import { shouldHideOnClose } from "./tray-menu";
import { hasActiveWork, requestQuit, type QuitChoice } from "./quit";
import { applyAutoStart, startsHidden } from "./autostart";
import { type AppNotification, handleSseEvent, subscribeEvents } from "./notifications";
import { assertTrustedSender } from "./security";
import { type AgentStatus, IPC } from "../shared/ipc";
import { Logs } from "./logging";
import { resolvePaths } from "./paths";
import { errorScreenUrl, loadingScreenUrl } from "./screens";
import { buildEnv, generateToken } from "./sidecar/env";
import { setTokenCookie } from "./sidecar/cookie";
import { parseDevBackend } from "./sidecar/devBackend";
import { Supervisor } from "./sidecar/supervisor";
import { detectGpu } from "./gpu";
import { LEGAL_NAMES } from "../shared/ipc";
import { repairInstallation } from "./repair";
import { componentsState, createDesktopShortcut } from "./system-components";
import { runToolWithCode } from "./sidecar/exec";
import { loadOrCreateKek, loadSecret, saveSecret } from "./secrets";
import { AgentProcess, type AgentState } from "./agent";
import {
  AgentConfigureSchema,
  normalizePanelUrl,
  validateSigningKey,
  validateToken,
} from "./agent-settings";
import { agentTrayLabel } from "./tray-menu";
import { canStartBackend, singleFlight } from "./startGuard";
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
// Preferências do desktop (F2-T06) e bandeja. A porta do backend serve para abrir a fila.
let desktopConfig: DesktopConfig = defaultConfig();
let tray: Tray | undefined;
let backendPort: number | undefined;
let backendToken: string | undefined;
// Atualização automática (F2-T09): só existe no app empacotado.
let updates: UpdateController | undefined;
// Modo agente (F6-T05): um processo `autochannel agent run` por vez, iniciado pela preferência.
let agent: AgentProcess | undefined;
let agentDetail = "";

/** Pastas do modo agente, dentro de `%APPDATA%\Auto-Channel`. Os segredos ficam cifrados aqui. */
function agentPaths(): { tokenFile: string; keyFile: string; runDir: string; workDir: string } {
  const base = app.getPath("userData");
  return {
    tokenFile: path.join(base, "agent-token.bin"),
    keyFile: path.join(base, "agent-key.bin"),
    runDir: path.join(base, "agent-run"),
    workDir: path.join(base, "agent-work"),
  };
}

function agentProcess(): AgentProcess {
  agent ??= new AgentProcess({
    exe: resolvePaths(pathsInput()).backendExe,
    secretsDir: agentPaths().runDir,
    workDir: agentPaths().workDir,
    onState: (_state: AgentState, detail: string) => {
      agentDetail = detail;
      refreshAgentTray();
    },
  });
  return agent;
}

/** Lê token e chave do cofre e sobe o agente. Sem URL ou segredos, só informa o que falta. */
async function startAgent(): Promise<void> {
  const paths = agentPaths();
  const vault = new SafeStorageVault();
  const token = await loadSecret(vault, paths.tokenFile);
  const signingKey = await loadSecret(vault, paths.keyFile);
  const url = desktopConfig.agentUrl;
  if (!url || token === null || signingKey === null) {
    agentDetail = "Informe a URL, o token e a chave do agente.";
    return;
  }
  try {
    await agentProcess().start(url, { token, signingKey });
  } catch {
    agentDetail = "Não foi possível iniciar o agente.";
  }
}

/** Ações do menu da bandeja (as mesmas de sempre). */
function trayHandlers(): {
  open: () => void;
  queue: () => void;
  quit: () => void;
  toggleWindow: () => void;
} {
  return { open: showWindow, queue: openQueue, quit: requestQuitApp, toggleWindow };
}

/** Atualiza o texto do estado do agente no menu da bandeja (quando a bandeja já existe). */
function refreshAgentTray(): void {
  if (!tray) return;
  const view = agentStatusView();
  setTrayAgentLabel(tray, trayHandlers(), agentTrayLabel(view));
}

function agentStatusView(): AgentStatus {
  const paths = agentPaths();
  return {
    enabled: desktopConfig.agentMode,
    url: desktopConfig.agentUrl,
    state: agent?.state ?? "stopped",
    detail: agentDetail,
    hasSecrets: fs.existsSync(paths.tokenFile) && fs.existsSync(paths.keyFile),
  };
}

/** Grava a preferência e os segredos novos (cifrados) e reinicia o agente com eles. */
async function configureAgent(raw: unknown): Promise<AgentStatus> {
  const parsed = AgentConfigureSchema.safeParse(raw);
  if (!parsed.success) throw new Error("Dados do modo agente inválidos.");
  const input = parsed.data;
  const url = input.url.trim() === "" ? "" : normalizePanelUrl(input.url);
  if (url === null) {
    throw new Error("A URL do painel precisa ser HTTPS (ex.: https://painel.exemplo.com).");
  }
  const paths = agentPaths();
  const vault = new SafeStorageVault();
  if (input.token) {
    if (!validateToken(input.token)) {
      throw new Error("O token do agente não está no formato esperado (acag_...).");
    }
    await saveSecret(vault, paths.tokenFile, input.token);
  }
  if (input.signingKey) {
    if (!validateSigningKey(input.signingKey)) {
      throw new Error("A chave de assinatura precisa ser base64 de 32 bytes.");
    }
    await saveSecret(vault, paths.keyFile, input.signingKey);
  }
  desktopConfig = {
    ...desktopConfig,
    agentMode: input.enabled,
    agentUrl: url || desktopConfig.agentUrl,
  };
  await saveConfig(desktopConfigFile(), desktopConfig);
  // Reinicia para valer os segredos novos: o processo antigo termina antes do novo começar.
  await agent?.stop();
  agentDetail = "";
  if (input.enabled) {
    await startAgent();
  }
  refreshAgentTray();
  return agentStatusView();
}

function trusted(event: IpcMainInvokeEvent): void {
  assertTrustedSender(event.senderFrame?.url ?? "", currentUrl);
}

/** `%APPDATA%\Auto-Channel\desktop-config.json`. */
function desktopConfigFile(): string {
  return path.join(app.getPath("userData"), "desktop-config.json");
}

/** Mostra a janela (ou a traz para frente se já está aberta). */
function showWindow(): void {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function toggleWindow(): void {
  if (mainWindow?.isVisible()) {
    mainWindow.hide();
  } else {
    showWindow();
  }
}

/** Abre a fila de jobs na janela do app (só depois de o backend estar pronto). */
function openQueue(): void {
  showWindow();
  if (backendPort !== undefined) {
    show(`http://127.0.0.1:${String(backendPort)}/queue`);
  }
}

// Notificações (F2-T06, passo 5): assinatura do SSE do backend, cancelada ao sair ou reiniciar.
let notificationsAbort: AbortController | undefined;
// Evita diálogos empilhados quando "Sair" é clicado de novo enquanto a saída está em curso.
let quitRequested = false;

function showNotification(notification: AppNotification): void {
  if (!Notification.isSupported()) return;
  const native = new Notification({ title: notification.title, body: notification.body });
  native.on("click", () => {
    showWindow();
  });
  native.show();
}

function startNotifications(port: number, token: string): void {
  notificationsAbort?.abort();
  const controller = new AbortController();
  notificationsAbort = controller;
  void subscribeEvents({
    baseUrl: `http://127.0.0.1:${String(port)}`,
    token,
    fetch: globalThis.fetch,
    signal: controller.signal,
    onEvent: (event) => {
      handleSseEvent(event, desktopConfig.notifications, showNotification);
    },
  });
}

/** Pergunta antes de sair quando há render ou envio em andamento. */
async function confirmQuit(): Promise<QuitChoice> {
  const { response } = await dialog.showMessageBox({
    type: "question",
    title: "Auto-Channel",
    message: "Há um render ou envio em andamento.",
    detail: "Sair agora vai interrompê-lo; ele será retomado na próxima abertura.",
    buttons: ["Continuar em segundo plano", "Sair mesmo assim", "Cancelar"],
    defaultId: 0,
    cancelId: 2,
  });
  if (response === 0) return "background";
  return response === 1 ? "quit" : "cancel";
}

/** Encerra o backend com segurança e sai. `quitting` deixa o before-quit não repetir a parada. */
async function quitApp(): Promise<void> {
  quitting = true;
  notificationsAbort?.abort();
  try {
    await agent?.stop();
    await supervisor?.stop();
  } finally {
    tray?.destroy();
    app.quit();
  }
}

/** Saída pela bandeja, pelo menu e pelo botão Sair da SPA (IPC). */
function requestQuitApp(): void {
  if (quitRequested) return;
  quitRequested = true;
  void requestQuit({
    hasWork: () => {
      if (backendPort === undefined || backendToken === undefined) return Promise.resolve(false);
      return hasActiveWork({
        baseUrl: `http://127.0.0.1:${String(backendPort)}`,
        token: backendToken,
        fetch: globalThis.fetch,
      });
    },
    confirm: confirmQuit,
    quit: quitApp,
  })
    .then((outcome) => {
      if (outcome === "continue") mainWindow?.hide();
      if (outcome !== "quit") quitRequested = false;
    })
    .catch((error: unknown) => {
      quitRequested = false;
      logs?.error(`saída: ${error instanceof Error ? error.message : String(error)}`);
    });
}

function show(url: string): void {
  currentUrl = url;
  // Uma navegação substituída por outra rejeita com ERR_ABORTED: é esperado, não é erro.
  mainWindow?.loadURL(url).catch((error: unknown) => {
    const message = error instanceof Error ? error.message : String(error);
    if (!message.includes("ERR_ABORTED")) {
      logs?.error(`não foi possível carregar a janela: ${message}`);
    }
  });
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

async function startBackendOnce(): Promise<void> {
  // Já está de pé ou a caminho: um segundo início só mostraria um erro falso (e o IPC `retryBackend`
  // pode ser chamado a qualquer momento).
  if (!canStartBackend(supervisor?.state)) return;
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
    backendPort = port;
    backendToken = token;
    startNotifications(port, token);
    // Antes de carregar a página: o cookie precisa existir na primeira requisição.
    await setTokenCookie(session.defaultSession, port, token);
    logs?.info(`backend pronto na porta ${String(port)}`);
    show(`http://127.0.0.1:${String(port)}/`);
  } catch (error) {
    showError(error instanceof Error ? error.message : "Falha desconhecida ao iniciar o backend.");
  }
}

// Cliques duplos em "Tentar de novo" compartilham a mesma execução.
const startBackend = singleFlight(startBackendOnce);

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    showWindow();
  });

  ipcMain.handle(IPC.version, (event) => {
    trusted(event);
    return app.getVersion();
  });
  ipcMain.handle(IPC.quit, (event) => {
    trusted(event);
    requestQuitApp();
  });
  ipcMain.handle(IPC.retryBackend, async (event) => {
    trusted(event);
    await startBackend();
  });
  ipcMain.handle(IPC.setAutoStart, async (event, enabled: unknown) => {
    trusted(event);
    if (typeof enabled !== "boolean") {
      throw new Error("setAutoStart espera true ou false.");
    }
    desktopConfig = { ...desktopConfig, autoStart: enabled };
    await saveConfig(desktopConfigFile(), desktopConfig);
    applyAutoStart(enabled, app.isPackaged, (settings) => {
      app.setLoginItemSettings(settings);
    });
  });
  ipcMain.handle(IPC.gpuInfo, () => detectGpu());
  ipcMain.handle(IPC.agentStatus, (event) => {
    trusted(event);
    return agentStatusView();
  });
  ipcMain.handle(IPC.agentConfigure, async (event, input: unknown) => {
    trusted(event);
    return configureAgent(input);
  });
  ipcMain.handle(IPC.createShortcut, (event) => {
    trusted(event);
    return createDesktopShortcut(shell, app, process.execPath);
  });
  ipcMain.handle(IPC.componentsState, (event) => {
    trusted(event);
    return componentsState(app);
  });
  ipcMain.handle(IPC.legalText, async (event, name: unknown) => {
    trusted(event);
    if (typeof name !== "string" || !(LEGAL_NAMES as readonly string[]).includes(name)) {
      throw new Error("Documento legal desconhecido.");
    }
    const dir = path.join(resolvePaths(pathsInput()).resourcesDir, "legal");
    return fs.promises.readFile(path.join(dir, name), "utf8");
  });
  ipcMain.handle(IPC.repair, async (event) => {
    trusted(event);
    return repairInstallation(
      {
        confirm: async () => {
          const options = {
            type: "warning" as const,
            buttons: ["Reparar", "Cancelar"],
            defaultId: 0,
            cancelId: 1,
            message: "Reparar a instalação?",
            detail:
              "O Auto-Channel será fechado enquanto o reparo roda. Seus dados não são alterados.",
          };
          const choice = mainWindow
            ? await dialog.showMessageBox(mainWindow, options)
            : await dialog.showMessageBox(options);
          return choice.response === 0;
        },
        stopBackend: async () => {
          await supervisor?.stop();
        },
        startBackend,
        runRepair: (args) =>
          runToolWithCode(resolvePaths(pathsInput()).backendExe, args, {
            timeoutMs: 10 * 60 * 1000,
          }),
      },
      resolvePaths(pathsInput()).dataDir,
    );
  });
  ipcMain.handle(IPC.openLogs, async (event) => {
    trusted(event);
    // `openPath` não rejeita: devolve o texto do erro (pasta inexistente, sem programa associado).
    const failure = await shell.openPath(resolvePaths(pathsInput()).logsDir);
    if (failure !== "") {
      logs?.error(`não foi possível abrir a pasta de logs: ${failure}`);
    }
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

  void app.whenReady().then(async () => {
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
    supervisor.on("restarted", (info: { port: number; token: string }) => {
      // Porta e token podem mudar no reinício: a saída e as notificações usam os novos.
      backendPort = info.port;
      backendToken = info.token;
      startNotifications(info.port, info.token);
      // A janela ficou na tela "reconectando" (ou numa página sem backend): volta para o app.
      void setTokenCookie(session.defaultSession, info.port, info.token)
        .then(() => {
          show(`http://127.0.0.1:${String(info.port)}/`);
        })
        .catch((error: unknown) => {
          logs?.error(`reinício: ${error instanceof Error ? error.message : String(error)}`);
        });
    });
    supervisor.on("restarting", (info: { attempt: number; delayMs: number }) => {
      notificationsAbort?.abort();
      logs?.error(`backend caiu; reinício ${String(info.attempt)} em ${String(info.delayMs)} ms`);
      // Durante a espera (até 30 s) a página aberta não tem backend: mostra a tela de carregamento.
      show(loadingScreenUrl());
    });
    supervisor.on("failed", (info: { reason: string }) => {
      notificationsAbort?.abort();
      showError(`${info.reason} Veja o log para o motivo.`);
    });

    desktopConfig = await loadConfig(desktopConfigFile());
    if (desktopConfig.agentMode) {
      await startAgent();
    }
    // Auto-início (F2-T06, passo 4): aplica a preferência e abre só na bandeja se veio com --hidden.
    applyAutoStart(desktopConfig.autoStart, app.isPackaged, (settings) => {
      app.setLoginItemSettings(settings);
    });
    mainWindow = createMainWindow(currentUrl, () => currentUrl, {
      showOnReady: !startsHidden(process.argv),
    });
    // Fechar no X só esconde, se configurado; ao sair de verdade, a janela fecha.
    mainWindow.on("close", (event) => {
      if (quitting) return;
      // Com "fechar para a bandeja" só esconde; sem ele, o X passa pela mesma confirmação de Sair.
      event.preventDefault();
      if (shouldHideOnClose(desktopConfig, quitting)) {
        mainWindow?.hide();
      } else {
        requestQuitApp();
      }
    });
    tray = createTray(
      path.join(paths.resourcesDir, "icons", "tray.png"),
      trayHandlers(),
      agentTrayLabel(agentStatusView()),
    );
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
