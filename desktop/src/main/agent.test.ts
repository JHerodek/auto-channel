import { EventEmitter } from "node:events";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  AgentProcess,
  buildAgentArgs,
  buildAgentEnv,
  writeAgentSecrets,
  type AgentState,
} from "./agent";

const TOKEN = "acag_" + "t".repeat(43); // token de teste, inventado
const KEY = Buffer.alloc(32, 7).toString("base64");

class FakeChild extends EventEmitter {
  killed = false;
  kill(): boolean {
    this.killed = true;
    return true;
  }
}

describe("buildAgentArgs", () => {
  it("passa caminhos de arquivo e nunca o segredo em texto", () => {
    const args = buildAgentArgs({
      url: "https://painel.exemplo.com",
      tokenFile: "/tmp/x/agent.token",
      signingKeyFile: "/tmp/x/agent.key",
      workDir: "/tmp/x/work",
    });
    expect(args.slice(0, 2)).toEqual(["agent", "run"]);
    expect(args).toContain("--token-file");
    expect(args).toContain("--signing-key-file");
    expect(args.join(" ")).not.toContain(TOKEN);
    expect(args.join(" ")).not.toContain(KEY);
  });
});

describe("buildAgentEnv", () => {
  it("monta o ambiente do zero e marca o perfil desktop", () => {
    const env = buildAgentEnv({ PATH: "/bin", APPDATA: "x", DATABASE_URL: "y" });
    expect(env).toEqual({ DEPLOY_PROFILE: "desktop", PATH: "/bin" });
  });
});

describe("writeAgentSecrets", () => {
  it("grava os segredos em arquivos privados", async () => {
    const dir = await fs.mkdtemp(path.join(os.tmpdir(), "ac-agent-"));
    try {
      const files = await writeAgentSecrets(path.join(dir, "s"), { token: TOKEN, signingKey: KEY });
      expect(await fs.readFile(files.tokenFile, "utf8")).toBe(TOKEN);
      expect(await fs.readFile(files.signingKeyFile, "utf8")).toBe(KEY);
      if (process.platform !== "win32") {
        const mode = (await fs.stat(files.tokenFile)).mode & 0o777;
        expect(mode).toBe(0o600);
      }
    } finally {
      await fs.rm(dir, { recursive: true, force: true });
    }
  });
});

describe("AgentProcess", () => {
  it("sobe o agente, informa o estado e apaga os segredos quando o processo sai", async () => {
    const dir = await fs.mkdtemp(path.join(os.tmpdir(), "ac-agent-"));
    const secretsDir = path.join(dir, "secrets");
    const states: AgentState[] = [];
    const spawned: { command: string; args: readonly string[] }[] = [];
    const child = new FakeChild();
    const agent = new AgentProcess({
      exe: "autochannel-server",
      secretsDir,
      workDir: dir,
      spawnFn: (command, args) => {
        spawned.push({ command, args });
        return child as never;
      },
      onState: (state) => states.push(state),
    });

    await agent.start("https://painel.exemplo.com", { token: TOKEN, signingKey: KEY });
    expect(agent.state).toBe("running");
    expect(spawned[0]?.args.join(" ")).not.toContain(TOKEN);
    expect(await fs.readdir(secretsDir)).toHaveLength(2);

    child.emit("exit", 3);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(agent.state).toBe("failed");
    expect(states).toEqual(["running", "failed"]);
    await expect(fs.access(secretsDir)).rejects.toThrow();
    await fs.rm(dir, { recursive: true, force: true });
  });

  it("parar pelo usuário mata o processo e marca como parado", async () => {
    const dir = await fs.mkdtemp(path.join(os.tmpdir(), "ac-agent-"));
    const child = new FakeChild();
    const agent = new AgentProcess({
      exe: "autochannel-server",
      secretsDir: path.join(dir, "secrets"),
      workDir: dir,
      spawnFn: () => child as never,
    });
    await agent.start("https://painel.exemplo.com", { token: TOKEN, signingKey: KEY });
    agent.stop();
    expect(child.killed).toBe(true);
    expect(agent.state).toBe("stopped");
    await fs.rm(dir, { recursive: true, force: true });
  });
});
