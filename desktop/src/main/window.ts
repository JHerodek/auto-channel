import { BrowserWindow, shell } from "electron";
import path from "node:path";
import { isAppUrl } from "./security";

// Só https: sai para o navegador do sistema; qualquer outra coisa é negada.
function openExternalIfHttps(target: string): void {
  try {
    const parsed = new URL(target);
    if (parsed.protocol === "https:") {
      void shell.openExternal(parsed.toString());
    }
  } catch {
    // URL inválida: nada a abrir.
  }
}

export function createMainWindow(url: string): BrowserWindow {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    show: false,
    backgroundColor: "#181a1e",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      preload: path.join(__dirname, "..", "preload", "index.js"),
    },
  });
  win.once("ready-to-show", () => {
    win.show();
  });
  win.webContents.setWindowOpenHandler(({ url: target }) => {
    openExternalIfHttps(target);
    return { action: "deny" };
  });
  // Navegação (inclusive redirecionamento) só dentro da própria janela.
  const blockForeign = (event: { preventDefault: () => void }, target: string): void => {
    if (!isAppUrl(target, url)) {
      event.preventDefault();
    }
  };
  win.webContents.on("will-navigate", blockForeign);
  win.webContents.on("will-redirect", blockForeign);
  void win.loadURL(url);
  return win;
}
