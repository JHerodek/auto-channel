/**
 * Modo agente do desktop (F6-T05, passo 5). Sobe `autochannel agent run` como subprocesso, pelo
 * mesmo executável do backend, e passa o token e a chave do agente por ARQUIVOS (nunca por
 * argumento, que aparece na lista de processos). Só há conexões de saída HTTPS: nenhuma porta do
 * PC fica aberta. Não usa segredo de nuvem: só o token e a chave do agente criado na tela Agentes.
 */
import { spawn, type ChildProcess, type SpawnOptions } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";

export interface AgentLaunch {
  url: string;
  tokenFile: string;
  signingKeyFile: string;
  workDir: string;
}

export interface AgentSecrets {
  token: string;
  /** Chave de assinatura em base64, como a tela Agentes a mostra uma única vez. */
  signingKey: string;
}

export type AgentState = "stopped" | "running" | "failed";

export type AgentSpawn = (
  command: string,
  args: readonly string[],
  options: SpawnOptions,
) => ChildProcess;

/** Argumentos do `autochannel agent run`: só caminhos de arquivo, nunca o segredo em texto. */
export function buildAgentArgs(launch: AgentLaunch): string[] {
  return [
    "agent",
    "run",
    "--url",
    launch.url,
    "--token-file",
    launch.tokenFile,
    "--signing-key-file",
    launch.signingKeyFile,
    "--work-dir",
    launch.workDir,
  ];
}

/** Ambiente do filho montado do zero: sem `.env` do diretório atual (perfil desktop). */
export function buildAgentEnv(base: NodeJS.ProcessEnv): NodeJS.ProcessEnv {
  const env: NodeJS.ProcessEnv = { DEPLOY_PROFILE: "desktop" };
  for (const name of ["PATH", "SYSTEMROOT", "TEMP", "TMP"] as const) {
    const value = base[name];
    if (value !== undefined) env[name] = value;
  }
  return env;
}

/** Grava os segredos numa pasta privada (0700) e os arquivos com 0600. */
export async function writeAgentSecrets(
  dir: string,
  secrets: AgentSecrets,
): Promise<{ tokenFile: string; signingKeyFile: string }> {
  await fs.mkdir(dir, { recursive: true, mode: 0o700 });
  const tokenFile = path.join(dir, "agent.token");
  const signingKeyFile = path.join(dir, "agent.key");
  await fs.writeFile(tokenFile, secrets.token, { mode: 0o600 });
  await fs.writeFile(signingKeyFile, secrets.signingKey, { mode: 0o600 });
  return { tokenFile, signingKeyFile };
}

export interface AgentProcessOptions {
  /** Executável do backend empacotado (o mesmo do sidecar). */
  exe: string;
  /** Pasta privada dos arquivos de segredo; apagada quando o agente para. */
  secretsDir: string;
  /** Pasta de trabalho do agente (jobs temporários). */
  workDir: string;
  spawnFn?: AgentSpawn;
  onState?: (state: AgentState, detail: string) => void;
}

/** Um agente por vez, com estado para a bandeja. Nunca reinicia sozinho: quem decide é o usuário. */
export class AgentProcess {
  private child: ChildProcess | null = null;
  private current: AgentState = "stopped";
  private runDir: string | null = null;
  private exited: Promise<void> = Promise.resolve();
  private markExited: () => void = () => undefined;

  constructor(private readonly options: AgentProcessOptions) {}

  get state(): AgentState {
    return this.current;
  }

  async start(url: string, secrets: AgentSecrets): Promise<void> {
    if (this.child !== null) return;
    // Cada execução tem a própria pasta: o fim de uma não apaga os segredos de outra.
    const runDir = path.join(this.options.secretsDir, randomUUID());
    const files = await writeAgentSecrets(runDir, secrets);
    const spawnFn = this.options.spawnFn ?? spawn;
    const child = spawnFn(
      this.options.exe,
      buildAgentArgs({ url, ...files, workDir: this.options.workDir }),
      {
        cwd: this.options.workDir,
        env: buildAgentEnv(process.env),
        stdio: "ignore",
        windowsHide: true,
      },
    );
    this.child = child;
    this.runDir = runDir;
    this.exited = new Promise<void>((resolve) => {
      this.markExited = resolve;
    });
    this.setState("running", "Agente de render ativo");
    const finish = (state: AgentState, detail: string): void => {
      this.child = null;
      void this.wipeSecrets(runDir);
      this.setState(state, detail);
      this.markExited();
    };
    child.on("exit", (code) => {
      if (code === 0 || this.current === "stopped") {
        finish("stopped", "Agente parado");
      } else {
        finish("failed", `Agente parou (código ${String(code ?? "desconhecido")})`);
      }
    });
    child.on("error", () => {
      finish("failed", "Não foi possível iniciar o agente");
    });
  }

  /** Para o processo e resolve quando ele já saiu (para poder iniciar de novo com outros segredos). */
  stop(): Promise<void> {
    if (this.child === null) return Promise.resolve();
    this.setState("stopped", "Agente parado");
    this.child.kill();
    return this.exited;
  }

  private setState(state: AgentState, detail: string): void {
    this.current = state;
    this.options.onState?.(state, detail);
  }

  private async wipeSecrets(runDir: string): Promise<void> {
    await fs.rm(runDir, { recursive: true, force: true });
  }
}
