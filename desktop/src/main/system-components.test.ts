import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  componentsState,
  createDesktopShortcut,
  desktopShortcutPath,
  type ShellLike,
  type ShortcutAppLike,
} from "./system-components";

describe("atalho e estado dos componentes", () => {
  let desktop: string;
  let app: ShortcutAppLike;

  beforeEach(async () => {
    desktop = await fs.mkdtemp(path.join(os.tmpdir(), "ac-desktop-"));
    app = {
      isPackaged: true,
      getPath: () => desktop,
      getLoginItemSettings: () => ({ openAtLogin: false }),
    };
  });

  afterEach(async () => {
    await fs.rm(desktop, { recursive: true, force: true });
  });

  it("chama writeShortcutLink com 'create' no app empacotado", () => {
    const write = vi.fn(() => true);
    const shell: ShellLike = { writeShortcutLink: write };

    const file = createDesktopShortcut(shell, app, "C:\\Apps\\Auto-Channel.exe");

    expect(write).toHaveBeenCalledWith(file, "create", {
      target: "C:\\Apps\\Auto-Channel.exe",
      description: "Auto-Channel",
      icon: "C:\\Apps\\Auto-Channel.exe",
      iconIndex: 0,
    });
    expect(file).toBe(desktopShortcutPath(app));
  });

  it("fora do app instalado recusa e não cria nada", () => {
    const write = vi.fn(() => true);
    const dev: ShortcutAppLike = { ...app, isPackaged: false };

    expect(() => createDesktopShortcut({ writeShortcutLink: write }, dev, "x")).toThrow(
      "instalado",
    );
    expect(write).not.toHaveBeenCalled();
  });

  it("falha do shell vira erro claro", () => {
    expect(() => createDesktopShortcut({ writeShortcutLink: () => false }, app, "x")).toThrow(
      "Não foi possível criar o atalho",
    );
  });

  it("estado: reflete o arquivo do atalho e o login automático", async () => {
    expect(componentsState(app)).toEqual({ shortcut: false, autoStart: false });
    await fs.writeFile(desktopShortcutPath(app), "");
    const onLogin: ShortcutAppLike = {
      ...app,
      getLoginItemSettings: () => ({ openAtLogin: true }),
    };
    expect(componentsState(onLogin)).toEqual({ shortcut: true, autoStart: true });
  });
});
