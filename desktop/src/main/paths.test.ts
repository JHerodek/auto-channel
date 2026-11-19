import { describe, expect, it } from "vitest";
import { resolvePaths } from "./paths";

describe("resolvePaths (app empacotado, Windows)", () => {
  const paths = resolvePaths({
    isPackaged: true,
    platform: "win32",
    appData: "C:\\Users\\ana\\AppData\\Roaming",
    resourcesPath: "C:\\Users\\ana\\AppData\\Local\\Programs\\Auto-Channel\\resources",
    appPath: "C:\\Users\\ana\\AppData\\Local\\Programs\\Auto-Channel\\resources\\app.asar",
  });

  it("dados e logs ficam em %APPDATA%\\Auto-Channel, separados", () => {
    expect(paths.dataDir).toBe("C:\\Users\\ana\\AppData\\Roaming\\Auto-Channel\\data");
    expect(paths.logsDir).toBe("C:\\Users\\ana\\AppData\\Roaming\\Auto-Channel\\logs");
  });

  it("o backend e o FFmpeg ficam em resources, no layout do pacote", () => {
    const resources = "C:\\Users\\ana\\AppData\\Local\\Programs\\Auto-Channel\\resources";
    expect(paths.resourcesDir).toBe(resources);
    expect(paths.backendExe).toBe(`${resources}\\backend\\autochannel-server.exe`);
  });

  it("a SPA vem do build copiado para resources/web", () => {
    expect(paths.staticDir).toBe(
      "C:\\Users\\ana\\AppData\\Local\\Programs\\Auto-Channel\\resources\\web",
    );
  });
});

describe("resolvePaths (desenvolvimento)", () => {
  const paths = resolvePaths({
    isPackaged: false,
    platform: "linux",
    appData: "/home/ana/.config",
    resourcesPath: "/nao/usado/em/dev",
    appPath: "/repo/desktop",
  });

  it("usa os recursos e os builds do próprio repositório", () => {
    expect(paths.resourcesDir).toBe("/repo/desktop/resources");
    expect(paths.backendExe).toBe("/repo/backend/dist/autochannel-server/autochannel-server");
    expect(paths.staticDir).toBe("/repo/frontend/dist");
  });

  it("os dados de dev também ficam na pasta do usuário, nunca dentro do repositório", () => {
    expect(paths.dataDir).toBe("/home/ana/.config/Auto-Channel/data");
    expect(paths.logsDir).toBe("/home/ana/.config/Auto-Channel/logs");
  });
});
