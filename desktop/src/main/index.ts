import { app, BrowserWindow, ipcMain, IpcMainInvokeEvent, session } from "electron";
import path from "node:path";
import { createMainWindow } from "./window";
import { assertTrustedSender } from "./security";
import { IPC } from "../shared/ipc";

// Página de teste até a tarefa do supervisor (F2-T04) carregar o backend.
const APP_URL = "data:text/html,<h1>Auto-Channel</h1>";

function trusted(event: IpcMainInvokeEvent): void {
  assertTrustedSender(event.senderFrame?.url ?? "", APP_URL);
}

// Antes de whenReady: a pasta de dados fica sempre em %APPDATA%\Auto-Channel.
app.setName("Auto-Channel");
app.setPath("userData", path.join(app.getPath("appData"), "Auto-Channel"));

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

  void app.whenReady().then(() => {
    // Nenhuma permissão (câmera, microfone, notificações, geolocalização...) é concedida
    // por padrão. Liberar caso a caso, se algum recurso precisar.
    const ses = session.defaultSession;
    ses.setPermissionRequestHandler((_webContents, _permission, callback) => {
      callback(false);
    });
    ses.setPermissionCheckHandler(() => false);
    createMainWindow(APP_URL);
  });
}
