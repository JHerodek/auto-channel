/**
 * Componentes do sistema no app (F2-T15, passo 1): atalho na área de trabalho e estado do
 * "Iniciar com o Windows". Só funcionam no app empacotado. Funções puras com dependências
 * injetadas, para testar sem Electron.
 */
import fs from "node:fs";
import path from "node:path";

export const SHORTCUT_FILE = "Auto-Channel.lnk";

export interface ShortcutAppLike {
  isPackaged: boolean;
  getPath(name: "desktop"): string;
  getLoginItemSettings(): { openAtLogin: boolean };
}

export interface ShellLike {
  writeShortcutLink(
    file: string,
    operation: "create",
    options: { target: string; description: string; icon: string; iconIndex: number },
  ): boolean;
}

export interface ComponentsState {
  shortcut: boolean;
  autoStart: boolean;
}

export function desktopShortcutPath(app: ShortcutAppLike): string {
  return path.join(app.getPath("desktop"), SHORTCUT_FILE);
}

export function createDesktopShortcut(
  shell: ShellLike,
  app: ShortcutAppLike,
  execPath: string,
): string {
  if (!app.isPackaged) {
    throw new Error("O atalho só pode ser criado no aplicativo instalado.");
  }
  const file = desktopShortcutPath(app);
  const ok = shell.writeShortcutLink(file, "create", {
    target: execPath,
    description: "Auto-Channel",
    icon: execPath,
    iconIndex: 0,
  });
  if (!ok) {
    throw new Error("Não foi possível criar o atalho na área de trabalho.");
  }
  return file;
}

export function componentsState(app: ShortcutAppLike): ComponentsState {
  return {
    shortcut: fs.existsSync(desktopShortcutPath(app)),
    autoStart: app.getLoginItemSettings().openAtLogin,
  };
}
