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

/**
 * `allowedUrl` devolve a URL que a janela mostra agora (tela de carregamento, de erro ou o app):
 * a navegação só é permitida dentro dela, e ela muda quando o backend fica pronto.
 */
export interface MainWindowOptions {
  /** `false` quando o app abre com a sessão (`--hidden`): só a bandeja aparece. */
  showOnReady?: boolean;
}

export function createMainWindow(
  url: string,
  allowedUrl: () => string = () => url,
  options: MainWindowOptions = {},
): BrowserWindow {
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
    if (options.showOnReady !== false) win.show();
  });
  win.webContents.setWindowOpenHandler(({ url: target }) => {
    openExternalIfHttps(target);
    return { action: "deny" };
  });
  // Navegação (inclusive redirecionamento) só dentro da própria janela.
  const blockForeign = (event: { preventDefault: () => void }, target: string): void => {
    if (!isAppUrl(target, allowedUrl())) {
      event.preventDefault();
    }
  };
  win.webContents.on("will-navigate", blockForeign);
  win.webContents.on("will-redirect", blockForeign);
  // A primeira tela é logo substituída pela de carregamento (`show` em index.ts, que registra os
  // erros): uma navegação abortada por outra não pode virar rejeição não tratada.
  win.loadURL(url).catch(() => undefined);
  return win;
}
