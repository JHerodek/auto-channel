import path from "node:path";

export interface PathsInput {
  isPackaged: boolean;
  platform: NodeJS.Platform;
  /** `app.getPath("appData")` (no Windows, `%APPDATA%`). */
  appData: string;
  /** `process.resourcesPath` (só vale empacotado). */
  resourcesPath: string;
  /** `app.getAppPath()`: em dev, a pasta `desktop/`. */
  appPath: string;
}

export interface AppPaths {
  /** Banco, storage, backups e exportações (`AUTOCHANNEL_DATA_DIR`). */
  dataDir: string;
  logsDir: string;
  /** Pasta de `ffmpeg/` e `legal/`. */
  resourcesDir: string;
  backendExe: string;
  /** Build do frontend, servido pelo backend. */
  staticDir: string;
}

/**
 * Onde ficam as coisas. Dados e logs são sempre do usuário (`%APPDATA%\Auto-Channel`), no app
 * instalado e em desenvolvimento, e nunca dentro do repositório.
 */
export function resolvePaths(input: PathsInput): AppPaths {
  const p = input.platform === "win32" ? path.win32 : path.posix;
  const exe = input.platform === "win32" ? "autochannel-server.exe" : "autochannel-server";
  const home = p.join(input.appData, "Auto-Channel");

  if (input.isPackaged) {
    return {
      dataDir: p.join(home, "data"),
      logsDir: p.join(home, "logs"),
      resourcesDir: input.resourcesPath,
      backendExe: p.join(input.resourcesPath, "backend", exe),
      // Layout do pacote (F2-T09): o build do frontend é copiado para resources/web.
      staticDir: p.join(input.resourcesPath, "web"),
    };
  }
  const repo = p.join(input.appPath, "..");
  return {
    dataDir: p.join(home, "data"),
    logsDir: p.join(home, "logs"),
    resourcesDir: p.join(input.appPath, "resources"),
    backendExe: p.join(repo, "backend", "dist", "autochannel-server", exe),
    staticDir: p.join(repo, "frontend", "dist"),
  };
}
