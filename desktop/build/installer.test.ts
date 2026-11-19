import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Rede de segurança textual do instalador: o teste real é a VM (F2-T17).
const script = readFileSync(resolve(__dirname, "installer.nsh"), "utf8");

describe("installer.nsh", () => {
  it("define os macros lidos pelo electron-builder", () => {
    expect(script).toMatch(/!macro customInit/);
    expect(script).toMatch(/!macro customWelcomePage/);
    expect(script).toMatch(/!macro customInstall/);
    expect(script).toMatch(/!macro customCheckAppRunning/);
  });

  it("nunca apaga a pasta de dados do usuário", () => {
    expect(script).not.toMatch(/RMDir\s+\/r\s+"?\$APPDATA/);
  });

  it("fecha o app e o servidor antes de sobrescrever", () => {
    expect(script).toMatch(/taskkill[^\n]*autochannel-server\.exe/);
    expect(script).toMatch(/taskkill[^\n]*\$\{APP_EXECUTABLE_FILENAME\}/);
  });

  it("chama o reparo sem argumentos que o CLI não aceita", () => {
    expect(script).toMatch(/autochannel-server\.exe" --repair/);
    expect(script).not.toMatch(/--data-dir/);
  });
});
