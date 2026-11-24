import { describe, expect, it } from "vitest";
import net from "node:net";
import { buildEnv, findFreePort, generateToken, type SidecarEnvParams } from "./env";

const PARAMS: SidecarEnvParams = {
  token: "t".repeat(43),
  dataDir: "C:\\Users\\ana\\AppData\\Roaming\\Auto-Channel\\data",
  kekB64: "a2V5LWRlLXRlc3RlLTMyLWJ5dGVzLS0tLS0tLS0tLS0=",
  resourcesDir: "C:\\Program Files\\Auto-Channel\\resources",
  staticDir: "C:\\Program Files\\Auto-Channel\\resources\\app\\web",
};

// Ambiente "sujo" do usuário: nada daqui pode vazar para o backend.
const USER_ENV: NodeJS.ProcessEnv = {
  PATH: "C:\\Windows\\system32",
  SystemRoot: "C:\\Windows",
  TEMP: "C:\\Temp",
  TMP: "C:\\Temp",
  USERPROFILE: "C:\\Users\\ana",
  APPDATA: "C:\\Users\\ana\\AppData\\Roaming",
  LOCALAPPDATA: "C:\\Users\\ana\\AppData\\Local",
  GEMINI_API_KEY: "segredo-do-usuario",
  AWS_SECRET_ACCESS_KEY: "outro-segredo",
  APP_MASTER_KEY: "chave-antiga-do-ambiente",
  DATABASE_URL: "sqlite:///outro-banco.db",
  HTTP_PROXY: "http://proxy.interno",
};

describe("findFreePort", () => {
  it("devolve uma porta de usuário", async () => {
    const port = await findFreePort();
    expect(port).toBeGreaterThanOrEqual(1024);
    expect(port).toBeLessThanOrEqual(65535);
  });

  it("devolve uma porta que ainda está livre", async () => {
    const port = await findFreePort();
    await new Promise<void>((resolve, reject) => {
      const srv = net.createServer();
      srv.once("error", reject);
      srv.listen(port, "127.0.0.1", () => {
        srv.close(() => {
          resolve();
        });
      });
    });
  });
});

describe("generateToken", () => {
  it("gera 32 bytes em base64url, diferente a cada chamada", () => {
    const a = generateToken();
    const b = generateToken();
    expect(a).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(a).not.toBe(b);
  });
});

describe("buildEnv", () => {
  it("monta o ambiente do zero, sem herdar variáveis do usuário", () => {
    const env = buildEnv(PARAMS, USER_ENV, "win32");

    expect(Object.keys(env).sort()).toEqual(
      [
        "APP_MASTER_KEY",
        "AUTOCHANNEL_DATA_DIR",
        "AUTOCHANNEL_INSTANCE_TOKEN",
        "AUTOCHANNEL_STATIC_DIR",
        "DEPLOY_PROFILE",
        "FFMPEG_PATH",
        "FFPROBE_PATH",
        "PATH",
        "SystemRoot",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
      ].sort(),
    );
  });

  it("não deixa vazar segredos nem configurações do ambiente do usuário", () => {
    const env = buildEnv(PARAMS, USER_ENV, "win32");
    const values = Object.values(env).join("|");

    expect(values).not.toContain("segredo-do-usuario");
    expect(values).not.toContain("outro-segredo");
    expect(values).not.toContain("outro-banco");
    expect(values).not.toContain("proxy.interno");
    expect(env.APP_MASTER_KEY).toBe(PARAMS.kekB64);
  });

  it("sem KEK (antes do safeStorage), não manda APP_MASTER_KEY: o backend avisa que o cofre não está pronto", () => {
    const env = buildEnv({ ...PARAMS, kekB64: "" }, USER_ENV, "win32");

    expect(env).not.toHaveProperty("APP_MASTER_KEY");
  });

  it("usa o perfil desktop e entrega o token e as pastas", () => {
    const env = buildEnv(PARAMS, USER_ENV, "win32");

    expect(env.DEPLOY_PROFILE).toBe("desktop");
    expect(env.AUTOCHANNEL_INSTANCE_TOKEN).toBe(PARAMS.token);
    expect(env.AUTOCHANNEL_DATA_DIR).toBe(PARAMS.dataDir);
    expect(env.AUTOCHANNEL_STATIC_DIR).toBe(PARAMS.staticDir);
  });

  it("aponta o FFmpeg para a pasta bin dos recursos (layout do fetch-ffmpeg)", () => {
    const env = buildEnv(PARAMS, USER_ENV, "win32");

    expect(env.FFMPEG_PATH).toBe(`${PARAMS.resourcesDir}\\ffmpeg\\bin\\ffmpeg.exe`);
    expect(env.FFPROBE_PATH).toBe(`${PARAMS.resourcesDir}\\ffmpeg\\bin\\ffprobe.exe`);
  });

  it("sem .exe fora do Windows", () => {
    const env = buildEnv(
      { ...PARAMS, resourcesDir: "/opt/auto-channel/resources" },
      USER_ENV,
      "linux",
    );

    expect(env.FFMPEG_PATH).toBe("/opt/auto-channel/resources/ffmpeg/bin/ffmpeg");
  });

  it("omite as variáveis permitidas que o usuário não tem (nada de 'undefined')", () => {
    const env = buildEnv(PARAMS, { PATH: "C:\\Windows" }, "win32");

    expect(env).not.toHaveProperty("TEMP");
    expect(Object.values(env)).not.toContain(undefined);
  });
});
