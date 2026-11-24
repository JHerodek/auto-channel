import { describe, expect, it, vi } from "vitest";

import { applyAutoStart, HIDDEN_ARG, loginItemSettings, startsHidden } from "./autostart";

describe("autostart", () => {
  it("ligado: abre com a sessão, sempre com --hidden", () => {
    expect(loginItemSettings(true)).toEqual({ openAtLogin: true, args: [HIDDEN_ARG] });
  });

  it("desligado: remove o item de inicialização", () => {
    expect(loginItemSettings(false)).toEqual({ openAtLogin: false, args: [HIDDEN_ARG] });
  });

  it("aplicar no app empacotado chama a API com openAtLogin true", () => {
    const set = vi.fn();
    expect(applyAutoStart(true, true, set)).toBe(true);
    expect(set).toHaveBeenCalledWith({ openAtLogin: true, args: ["--hidden"] });
  });

  it("em desenvolvimento não mexe no Windows", () => {
    const set = vi.fn();
    expect(applyAutoStart(true, false, set)).toBe(false);
    expect(set).not.toHaveBeenCalled();
  });

  it("detecta --hidden na linha de comando", () => {
    expect(startsHidden(["electron.exe", "--hidden"])).toBe(true);
    expect(startsHidden(["electron.exe"])).toBe(false);
  });
});
