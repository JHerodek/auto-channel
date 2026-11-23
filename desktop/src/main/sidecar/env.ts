import crypto from "node:crypto";
import net from "node:net";
import path from "node:path";

export interface SidecarEnvParams {
  token: string;
  dataDir: string;
  /**
   * KEK em base64, lida do safeStorage (F2-T05). Vazia = sem cofre: `APP_MASTER_KEY` não vai
   * para o backend, que então avisa que o cofre de credenciais não está pronto.
   */
  kekB64: string;
  resourcesDir: string;
  /** Pasta do build do frontend, servida pelo backend. */
  staticDir: string;
}

// Única parte do ambiente do usuário que o backend recebe: o Windows e o Python precisam delas
// para achar DLLs, criar arquivos temporários e resolver a pasta do usuário (`Path.home()` falha
// sem USERPROFILE). O resto (chaves de API, proxies, bancos) não entra.
const INHERITED = [
  "PATH",
  "SystemRoot",
  "windir",
  "TEMP",
  "TMP",
  "USERPROFILE",
  "HOMEDRIVE",
  "HOMEPATH",
  "APPDATA",
  "LOCALAPPDATA",
] as const;

/** Porta livre em 127.0.0.1 (o SO escolhe; a porta é liberada antes de o backend usá-la). */
export async function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address() as net.AddressInfo;
      srv.close(() => {
        resolve(port);
      });
    });
  });
}

/** `true` se dá para escutar em 127.0.0.1:`port` agora (ninguém ocupou a porta no intervalo). */
export async function isPortFree(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.once("error", () => {
      resolve(false);
    });
    srv.listen(port, "127.0.0.1", () => {
      srv.close(() => {
        resolve(true);
      });
    });
  });
}

/** Token por instância: 32 bytes aleatórios, novo a cada início do app. */
export function generateToken(): string {
  return crypto.randomBytes(32).toString("base64url");
}

/**
 * Ambiente do processo do backend, montado do zero (lista de permissão): nunca herda o
 * `process.env` inteiro, para não vazar variáveis do usuário para o filho.
 */
export function buildEnv(
  params: SidecarEnvParams,
  parent: NodeJS.ProcessEnv = process.env,
  platform: NodeJS.Platform = process.platform,
): NodeJS.ProcessEnv {
  const join = platform === "win32" ? path.win32.join : path.posix.join;
  const exe = (name: string): string => (platform === "win32" ? `${name}.exe` : name);
  // Layout de scripts/build-desktop-resources.sh: <resources>/ffmpeg/bin/<binário>.
  const bin = (name: string): string => join(params.resourcesDir, "ffmpeg", "bin", exe(name));

  const env: NodeJS.ProcessEnv = {
    DEPLOY_PROFILE: "desktop",
    AUTOCHANNEL_DATA_DIR: params.dataDir,
    AUTOCHANNEL_INSTANCE_TOKEN: params.token,
    AUTOCHANNEL_STATIC_DIR: params.staticDir,
    FFMPEG_PATH: bin("ffmpeg"),
    FFPROBE_PATH: bin("ffprobe"),
  };
  if (params.kekB64 !== "") {
    env.APP_MASTER_KEY = params.kekB64;
  }
  for (const name of INHERITED) {
    const value = parent[name];
    if (value !== undefined) {
      env[name] = value;
    }
  }
  return env;
}
