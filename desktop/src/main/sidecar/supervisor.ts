import { spawn, type ChildProcess } from "node:child_process";
import crypto from "node:crypto";
import { EventEmitter } from "node:events";
import { findFreePort, generateToken, isPortFree } from "./env";

export type SupervisorErrorCode =
  | "backend_start_timeout"
  | "backend_spawn_failed"
  | "backend_exited_early"
  | "backend_untrusted_responder"
  | "backend_start_cancelled";

export class SupervisorError extends Error {
  constructor(
    readonly code: SupervisorErrorCode,
    message: string,
  ) {
    super(message);
    this.name = "SupervisorError";
  }
}

export type SupervisorState =
  "idle" | "starting" | "running" | "restarting" | "stopping" | "failed";

export interface SupervisorOptions {
  /** Executável do backend (`autochannel-server.exe`). */
  exe: string;
  /** Argumentos do executável; o padrão é `serve --port <porta>`. */
  args?: (port: number) => string[];
  /**
   * Pasta de trabalho do filho. Sem ela, ele herdaria a pasta atual do Electron, e um `.env`
   * plantado lá poderia afrouxar a segurança do backend. Use uma pasta do usuário que existe.
   */
  cwd?: string;
  /** Ambiente do filho, montado do zero (ver `buildEnv`). Recebe o token da instância. */
  makeEnv: (ctx: { token: string }) => NodeJS.ProcessEnv;
  /** Saída do filho, uma linha por chamada (o log redige o token antes de gravar). */
  onLog?: (stream: "stdout" | "stderr", line: string) => void;
  healthTimeoutMs?: number;
  healthIntervalMs?: number;
  maxRestarts?: number;
  restartWindowMs?: number;
  /** Espera antes da `attempt`-ésima tentativa de reinício (1, 2, 3...). */
  backoffMs?: (attempt: number) => number;
  findPort?: () => Promise<number>;
  /** Num reinício, a porta anterior só é reutilizada se continua livre (senão `findPort`). */
  isPortFree?: (port: number) => Promise<boolean>;
  makeToken?: () => string;
  spawnFn?: typeof spawn;
  /** Mata o processo e os filhos dele quando o desligamento educado não funciona. */
  forceKill?: (child: ChildProcess) => Promise<void>;
  now?: () => number;
}

export interface Started {
  port: number;
  token: string;
}

const DEFAULTS = {
  healthTimeoutMs: 30_000,
  healthIntervalMs: 300,
  maxRestarts: 5,
  restartWindowMs: 120_000,
};

/** 1 s, 2 s, 4 s, 8 s, 16 s... com teto de 30 s. */
export function defaultBackoff(attempt: number): number {
  return Math.min(1000 * 2 ** (attempt - 1), 30_000);
}

/**
 * No Windows `child.kill()` não derruba os processos filhos do backend (FFmpeg, por exemplo),
 * então usa `taskkill /T /F`. O PID é um número do próprio processo, nunca texto de fora.
 */
export function defaultForceKill(child: ChildProcess): Promise<void> {
  const pid = child.pid;
  if (pid === undefined) {
    return Promise.resolve();
  }
  if (process.platform !== "win32") {
    child.kill("SIGKILL");
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    const killer = spawn("taskkill", ["/PID", String(pid), "/T", "/F"], {
      windowsHide: true,
      stdio: "ignore",
    });
    killer.once("error", () => {
      child.kill("SIGKILL");
      resolve();
    });
    killer.once("close", () => {
      resolve();
    });
  });
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Inicia o backend empacotado, espera o `/healthz`, o reinicia se cair e o encerra no fim.
 *
 * Eventos: `started` ({port, token}), `restarting` ({attempt, delayMs}), `restarted`
 * ({port, token}), `failed` ({reason}) e `stopped`. Em reinícios a porta e o token são os
 * mesmos, então a janela aberta continua válida.
 */
export class Supervisor extends EventEmitter {
  restartCount = 0;
  state: SupervisorState = "idle";

  private child: ChildProcess | undefined;
  private port = 0;
  private token = "";
  private starting = false;
  private stopping = false;
  private restartTimes: number[] = [];
  private restartTimer: NodeJS.Timeout | undefined;
  private readonly opts: Required<
    Pick<
      SupervisorOptions,
      "healthTimeoutMs" | "healthIntervalMs" | "maxRestarts" | "restartWindowMs"
    >
  > &
    SupervisorOptions;

  constructor(options: SupervisorOptions) {
    super();
    this.opts = { ...DEFAULTS, ...options };
  }

  /** PID do filho, ou `undefined` se não há um rodando. */
  get pid(): number | undefined {
    return this.child?.pid;
  }

  async start(): Promise<Started> {
    if (this.child || this.state === "starting" || this.state === "restarting") {
      throw new Error("O backend já foi iniciado.");
    }
    // O estado muda antes do primeiro `await`: um segundo `start()` (clique duplo em "Tentar de
    // novo") cai na guarda acima em vez de subir um segundo backend.
    this.state = "starting";
    this.starting = true;
    this.stopping = false;
    this.restartCount = 0;
    this.restartTimes = [];
    try {
      this.port = await (this.opts.findPort ?? findFreePort)();
      this.token = (this.opts.makeToken ?? generateToken)(); // token novo a cada início
      await this.launch(); // `launch` não sobe nada se o `stop()` já foi pedido
    } catch (error) {
      this.starting = false;
      this.state = "idle";
      await this.discardChild();
      throw error;
    }
    this.starting = false;
    this.state = "running";
    this.emit("started", { port: this.port, token: this.token });
    return { port: this.port, token: this.token };
  }

  /** Desliga pelo endpoint autenticado e, passado `graceMs`, mata à força. */
  async stop(graceMs = 15_000): Promise<void> {
    this.stopping = true;
    if (this.restartTimer) {
      clearTimeout(this.restartTimer);
      this.restartTimer = undefined;
    }
    const child = this.child;
    if (!child) {
      if (this.state !== "failed") {
        this.state = "idle";
      }
      return;
    }
    this.state = "stopping";
    const exited = this.exitOf(child);
    await this.requestShutdown();
    const stopped = await Promise.race([exited.then(() => true), sleep(graceMs).then(() => false)]);
    if (!stopped) {
      await (this.opts.forceKill ?? defaultForceKill)(child);
      await Promise.race([exited, sleep(3000)]);
    }
    this.child = undefined;
    this.state = "idle";
    this.emit("stopped");
  }

  private async requestShutdown(): Promise<void> {
    try {
      await fetch(`http://127.0.0.1:${String(this.port)}/api/v1/system/shutdown`, {
        method: "POST",
        headers: { Authorization: `Bearer ${this.token}` },
        redirect: "error", // o Bearer nunca vai para outro destino
        signal: AbortSignal.timeout(3000),
      });
    } catch {
      // Sem resposta: o `stop()` cai no kill depois da espera.
    }
  }

  private exitOf(child: ChildProcess): Promise<void> {
    if (child.exitCode !== null || child.signalCode !== null) {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      child.once("exit", () => {
        resolve();
      });
    });
  }

  private async launch(): Promise<void> {
    // O usuário pode fechar o app enquanto a chave ou a porta ainda eram preparadas. Sem esta
    // checagem o `spawn` aconteceria depois do `stop()` e o backend ficaria órfão no Windows.
    if (this.stopping) {
      throw new SupervisorError(
        "backend_start_cancelled",
        "O backend não foi iniciado porque o aplicativo está fechando.",
      );
    }
    const args = this.opts.args ?? ((port: number) => ["serve", "--port", String(port)]);
    const child = (this.opts.spawnFn ?? spawn)(this.opts.exe, args(this.port), {
      env: this.opts.makeEnv({ token: this.token }),
      ...(this.opts.cwd === undefined ? {} : { cwd: this.opts.cwd }),
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    this.child = child;
    this.pipeOutput(child);
    let spawnError: Error | undefined;
    // `on`, não `once`: um segundo `error` (falha de `kill`) sem ouvinte derrubaria o processo.
    child.on("error", (error) => {
      spawnError ??= error;
    });
    child.once("exit", () => {
      this.onExit(child);
    });
    await this.waitHealthy(child, () => spawnError);
    // `onExit` é ignorado durante a partida: se o filho morreu logo depois de provar o /healthz,
    // sem esta checagem o estado viraria `running` com o backend morto e sem reinício.
    if (child.exitCode !== null || child.signalCode !== null) {
      throw new SupervisorError(
        "backend_exited_early",
        `O backend saiu logo depois de ficar pronto (código ${String(child.exitCode)}).`,
      );
    }
  }

  /** O log nunca derruba o supervisor: uma falha de disco é engolida aqui. */
  private log(stream: "stdout" | "stderr", line: string): void {
    try {
      this.opts.onLog?.(stream, line);
    } catch {
      // Sem como registrar o erro de log; seguir é melhor que derrubar o processo principal.
    }
  }

  private pipeOutput(child: ChildProcess): void {
    for (const stream of ["stdout", "stderr"] as const) {
      let pending = "";
      child[stream]?.setEncoding("utf8");
      child[stream]?.on("data", (chunk: string) => {
        pending += chunk;
        const lines = pending.split(/\r\n|\r|\n/);
        pending = lines.pop() ?? "";
        for (const line of lines) {
          this.log(stream, line);
        }
      });
      child[stream]?.on("end", () => {
        if (pending !== "") {
          this.log(stream, pending);
          pending = "";
        }
      });
    }
  }

  private async waitHealthy(
    child: ChildProcess,
    spawnError: () => Error | undefined,
  ): Promise<void> {
    const clock = this.opts.now ?? Date.now;
    const deadline = clock() + this.opts.healthTimeoutMs;
    for (;;) {
      const failure = spawnError();
      if (failure) {
        throw new SupervisorError(
          "backend_spawn_failed",
          `Não foi possível iniciar: ${failure.message}`,
        );
      }
      if (child.exitCode !== null || child.signalCode !== null) {
        throw new SupervisorError(
          "backend_exited_early",
          `O backend saiu antes de ficar pronto (código ${String(child.exitCode)}).`,
        );
      }
      const nonce = crypto.randomBytes(16).toString("hex");
      let answered: { ok: boolean; body: unknown } | undefined;
      try {
        const res = await fetch(
          `http://127.0.0.1:${String(this.port)}/healthz?challenge=${nonce}`,
          { redirect: "error", signal: AbortSignal.timeout(1000) },
        );
        answered = { ok: res.ok, body: await res.json().catch(() => undefined) };
      } catch {
        // Ainda subindo.
      }
      if (answered?.ok) {
        // Só o backend desta instância conhece o token. Quem ocupou a porta no lugar dele
        // responde 200 ao /healthz, mas não prova nada: nenhum token nem cookie vai para ele.
        if (this.hasValidProof(answered.body, nonce)) {
          return;
        }
        throw new SupervisorError(
          "backend_untrusted_responder",
          "Outro programa está respondendo na porta do backend. Feche-o e tente de novo.",
        );
      }
      if (clock() >= deadline) {
        throw new SupervisorError(
          "backend_start_timeout",
          `O backend não respondeu em ${String(this.opts.healthTimeoutMs / 1000)} s.`,
        );
      }
      await sleep(this.opts.healthIntervalMs);
    }
  }

  private hasValidProof(body: unknown, nonce: string): boolean {
    const proof = (body as { proof?: unknown } | undefined)?.proof;
    if (typeof proof !== "string") {
      return false;
    }
    const expected = crypto.createHmac("sha256", this.token).update(nonce).digest("hex");
    const a = Buffer.from(proof);
    const b = Buffer.from(expected);
    return a.length === b.length && crypto.timingSafeEqual(a, b);
  }

  private async discardChild(): Promise<void> {
    const child = this.child;
    this.child = undefined;
    if (child && child.exitCode === null && child.signalCode === null) {
      await (this.opts.forceKill ?? defaultForceKill)(child);
    }
  }

  private onExit(child: ChildProcess): void {
    if (child !== this.child) {
      return;
    }
    if (this.stopping) {
      return; // `stop()` espera pelo evento e fecha o resto.
    }
    if (this.starting) {
      return; // quem está iniciando percebe a saída em `waitHealthy`.
    }
    this.child = undefined;
    this.scheduleRestart();
  }

  private scheduleRestart(): void {
    if (this.stopping) {
      return; // durante o encerramento uma queda não vira reinício nem muda o estado
    }
    const now = (this.opts.now ?? Date.now)();
    this.restartTimes = this.restartTimes.filter((t) => now - t < this.opts.restartWindowMs);
    if (this.restartTimes.length >= this.opts.maxRestarts) {
      this.state = "failed";
      this.emit("failed", {
        reason: `O backend caiu ${String(this.opts.maxRestarts)} vezes em ${String(this.opts.restartWindowMs / 1000)} s.`,
      });
      return;
    }
    this.restartTimes.push(now);
    this.restartCount += 1;
    this.state = "restarting";
    const attempt = this.restartTimes.length;
    const delayMs = (this.opts.backoffMs ?? defaultBackoff)(attempt);
    this.emit("restarting", { attempt, delayMs });
    this.restartTimer = setTimeout(() => {
      this.restartTimer = undefined;
      void this.relaunch();
    }, delayMs);
  }

  /** Lê o flag de novo: o `stop()` pode tê-lo ligado durante um `await` (o TS não enxerga isso). */
  private isStopping(): boolean {
    return this.stopping;
  }

  private async relaunch(): Promise<void> {
    if (this.stopping) {
      return;
    }
    this.starting = true;
    try {
      // Em geral a porta é a mesma (a janela aberta continua válida). Se outro programa a
      // ocupou enquanto o backend estava fora, escolhe outra em vez de falhar até desistir.
      if (!(await (this.opts.isPortFree ?? isPortFree)(this.port))) {
        this.port = await (this.opts.findPort ?? findFreePort)();
      }
      await this.launch();
    } catch {
      this.starting = false;
      await this.discardChild();
      this.scheduleRestart(); // falhar ao subir também conta como queda
      return;
    }
    this.starting = false;
    if (this.isStopping()) {
      return; // o `stop()` já cuida do filho e do estado final
    }
    this.state = "running";
    this.emit("restarted", { port: this.port, token: this.token });
  }
}
