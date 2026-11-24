import { afterEach, describe, expect, it } from "vitest";
import crypto from "node:crypto";
import { EventEmitter } from "node:events";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import { spawn, type ChildProcess, type SpawnOptions } from "node:child_process";
import { findFreePort } from "./env";
import { Supervisor, SupervisorError, type SupervisorOptions } from "./supervisor";

// Filho falso: sobe um servidor HTTP em 127.0.0.1:<porta> com /healthz e o shutdown do backend.
const SERVER = `
const http = require("http");
const crypto = require("crypto");
const port = Number(process.argv[1]);
const mode = process.argv[2] || "ok";
http.createServer((req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (url.pathname === "/healthz") {
    const body = { status: "ok", leak: process.env.SEGREDO_DO_USUARIO || null };
    const challenge = url.searchParams.get("challenge");
    if (challenge !== null) {
      body.proof = crypto.createHmac("sha256", process.env.AUTOCHANNEL_INSTANCE_TOKEN)
        .update(challenge).digest("hex");
    }
    res.end(JSON.stringify(body));
    return;
  }
  if (url.pathname === "/api/v1/system/shutdown" && req.method === "POST") {
    if (mode === "ignore-shutdown") { res.statusCode = 202; res.end("{}"); return; }
    if (req.headers.authorization !== "Bearer " + process.env.AUTOCHANNEL_INSTANCE_TOKEN) {
      res.statusCode = 401; res.end("{}"); return;
    }
    res.statusCode = 202; res.end("{}"); setTimeout(() => process.exit(0), 20); return;
  }
  res.statusCode = 404; res.end();
}).listen(port, "127.0.0.1");
console.log("fake backend ouvindo em " + port);
if (mode === "crash-soon") setTimeout(() => process.exit(1), 400);
`;
const NEVER_LISTENS = `setInterval(() => {}, 1000);`;

const active: Supervisor[] = [];

function make(over: Partial<SupervisorOptions> & { script?: string; mode?: string } = {}) {
  const { script = SERVER, mode = "ok", ...rest } = over;
  const logs: string[] = [];
  const sup = new Supervisor({
    exe: process.execPath,
    args: (port) => ["-e", script, String(port), mode],
    makeEnv: ({ token }) => ({ AUTOCHANNEL_INSTANCE_TOKEN: token }),
    onLog: (stream, line) => logs.push(`${stream}:${line}`),
    healthIntervalMs: 50,
    healthTimeoutMs: 8000,
    backoffMs: () => 20,
    ...rest,
  });
  active.push(sup);
  return { sup, logs };
}

async function healthy(port: number): Promise<boolean> {
  try {
    const res = await fetch(`http://127.0.0.1:${String(port)}/healthz`);
    return res.ok;
  } catch {
    return false;
  }
}

function once<T>(sup: Supervisor, event: string): Promise<T> {
  return new Promise((resolve) => {
    sup.once(event, (payload: T) => {
      resolve(payload);
    });
  });
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

afterEach(async () => {
  await Promise.all(active.splice(0).map((s) => s.stop(500).catch(() => undefined)));
});

describe("Supervisor", () => {
  it("inicia o backend em porta livre e espera o /healthz", async () => {
    const { sup } = make();

    const { port, token } = await sup.start();

    expect(port).toBeGreaterThanOrEqual(1024);
    expect(token).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(await healthy(port)).toBe(true);
  });

  it("stop() encerra o processo com o shutdown autenticado, sem kill e sem reiniciar", async () => {
    const killed: number[] = [];
    const { sup } = make({
      forceKill: (child: ChildProcess) => {
        killed.push(child.pid ?? 0);
        child.kill("SIGKILL");
        return Promise.resolve();
      },
    });
    const { port } = await sup.start();

    await sup.stop(5000);

    expect(killed).toEqual([]); // o Bearer certo bastou: o filho saiu sozinho
    expect(await healthy(port)).toBe(false);
    expect(sup.restartCount).toBe(0);
  });

  it("encaminha a saída do filho para o log, linha por linha", async () => {
    const { sup, logs } = make();
    const { port } = await sup.start();

    await sup.stop(5000);

    expect(logs).toContain(`stdout:fake backend ouvindo em ${String(port)}`);
  });

  it("reinicia o filho que cai, na mesma porta e com o mesmo token", async () => {
    const { sup } = make();
    const first = await sup.start();
    const restarted = once<{ port: number; token: string }>(sup, "restarted");

    process.kill(sup.pid ?? 0, "SIGKILL");
    const again = await restarted;

    expect(again).toEqual(first);
    expect(sup.restartCount).toBe(1);
    expect(await healthy(first.port)).toBe(true);
  }, 15000);

  it("desiste depois de 5 reinícios seguidos e emite failed", async () => {
    const { sup } = make({ mode: "crash-soon" });
    const failed = once<{ reason: string }>(sup, "failed");

    await sup.start();
    const result = await failed;

    expect(result.reason).toContain("5");
    expect(sup.restartCount).toBe(5);
    expect(sup.state).toBe("failed");
  }, 30000);

  it("falha com backend_start_timeout se o /healthz não responde, e mata o filho", async () => {
    const { sup } = make({ script: NEVER_LISTENS, healthTimeoutMs: 400 });

    const error = await sup.start().catch((e: unknown) => e);

    expect(error).toBeInstanceOf(SupervisorError);
    expect((error as SupervisorError).code).toBe("backend_start_timeout");
    expect(sup.pid).toBeUndefined();
  });

  it("falha rápido com backend_exited_early se o filho morre antes de ficar saudável", async () => {
    const { sup } = make({ script: "process.exit(3)" });

    const error = await sup.start().catch((e: unknown) => e);

    expect((error as SupervisorError).code).toBe("backend_exited_early");
  });

  it("falha com backend_spawn_failed se o executável não existe", async () => {
    const { sup } = make({ exe: "/caminho/que/nao/existe/autochannel-server" });

    const error = await sup.start().catch((e: unknown) => e);

    expect((error as SupervisorError).code).toBe("backend_spawn_failed");
  });

  it("mata à força quando o shutdown educado não encerra o processo", async () => {
    const killed: number[] = [];
    const { sup } = make({
      mode: "ignore-shutdown",
      forceKill: (child: ChildProcess) => {
        killed.push(child.pid ?? 0);
        child.kill("SIGKILL");
        return Promise.resolve();
      },
    });
    const { port } = await sup.start();

    await sup.stop(300);

    expect(killed).toHaveLength(1);
    expect(await healthy(port)).toBe(false);
  });

  it("inicia o filho sem janela de console e sem entrada padrão", async () => {
    const seen: SpawnOptions[] = [];
    const { sup } = make({
      spawnFn: ((exe: string, args: string[], options: SpawnOptions) => {
        seen.push(options);
        return spawn(exe, args, options);
      }) as SupervisorOptions["spawnFn"],
    });

    await sup.start();

    expect(seen[0]?.windowsHide).toBe(true);
    expect(seen[0]?.stdio).toEqual(["ignore", "pipe", "pipe"]);
  });

  it("monta o ambiente do filho só com o que o makeEnv devolve", async () => {
    process.env.SEGREDO_DO_USUARIO = "nao-pode-vazar";
    const { sup } = make();

    const { port } = await sup.start();
    const body = (await (await fetch(`http://127.0.0.1:${String(port)}/healthz`)).json()) as {
      leak: string | null;
    };

    expect(body.leak).toBeNull();
    delete process.env.SEGREDO_DO_USUARIO;
  });

  it("depois de failed ou stop, start() pode ser chamado de novo", async () => {
    const { sup } = make();
    await sup.start();
    await sup.stop(5000);

    const { port } = await sup.start();

    expect(await healthy(port)).toBe(true);
  });
});

describe("Supervisor (achados da auditoria de segurança)", () => {
  it("recusa quem ocupou a porta e não prova que conhece o token (M1)", async () => {
    const requests: { url: string; authorization?: string; cookie?: string }[] = [];
    const impostor = http.createServer((req, res) => {
      requests.push({
        url: req.url ?? "",
        authorization: req.headers.authorization,
        cookie: req.headers.cookie,
      });
      res.end('{"status":"ok"}'); // responde 200, mas sem `proof`
    });
    await new Promise<void>((resolve) => impostor.listen(0, "127.0.0.1", resolve));
    const port = (impostor.address() as net.AddressInfo).port;
    const { sup } = make({ findPort: () => Promise.resolve(port) });

    const error = await sup.start().catch((e: unknown) => e);
    await new Promise<void>((resolve) =>
      impostor.close(() => {
        resolve();
      }),
    );

    expect((error as SupervisorError).code).toBe("backend_untrusted_responder");
    // O impostor nunca recebeu o token: nem em cabeçalho, nem em cookie.
    expect(requests.every((r) => r.authorization === undefined && r.cookie === undefined)).toBe(
      true,
    );
  });

  it("recusa uma prova errada (impostor que adivinha o formato)", async () => {
    const impostor = http.createServer((_req, res) => {
      res.end('{"status":"ok","proof":"' + "0".repeat(64) + '"}');
    });
    await new Promise<void>((resolve) => impostor.listen(0, "127.0.0.1", resolve));
    const port = (impostor.address() as net.AddressInfo).port;
    const { sup } = make({ findPort: () => Promise.resolve(port) });

    const error = await sup.start().catch((e: unknown) => e);
    await new Promise<void>((resolve) =>
      impostor.close(() => {
        resolve();
      }),
    );

    expect((error as SupervisorError).code).toBe("backend_untrusted_responder");
  });

  it("duas chamadas de start() ao mesmo tempo sobem um só backend (B1)", async () => {
    let spawned = 0;
    const { sup } = make({
      spawnFn: ((exe: string, args: string[], options: SpawnOptions) => {
        spawned += 1;
        return spawn(exe, args, options);
      }) as SupervisorOptions["spawnFn"],
    });

    const results = await Promise.allSettled([sup.start(), sup.start()]);

    expect(results.filter((r) => r.status === "fulfilled")).toHaveLength(1);
    expect(results.filter((r) => r.status === "rejected")).toHaveLength(1);
    expect(spawned).toBe(1);
  });

  it("um token novo a cada start(), mesmo depois de parar (B2)", async () => {
    const { sup } = make();
    const first = await sup.start();
    await sup.stop(5000);

    const second = await sup.start();

    expect(second.token).not.toBe(first.token);
  });

  it("inicia o filho na pasta pedida, e não na pasta atual do Electron (M2)", async () => {
    const seen: SpawnOptions[] = [];
    const { sup } = make({
      cwd: os.tmpdir(),
      spawnFn: ((exe: string, args: string[], options: SpawnOptions) => {
        seen.push(options);
        return spawn(exe, args, options);
      }) as SupervisorOptions["spawnFn"],
    });

    await sup.start();

    expect(seen[0]?.cwd).toBe(os.tmpdir());
  });

  it("um log que falha não derruba o supervisor (B6)", async () => {
    const { sup } = make({
      onLog: () => {
        throw new Error("disco cheio");
      },
    });

    const { port } = await sup.start();

    expect(await healthy(port)).toBe(true);
  });

  it("não segue redirecionamentos do que responde na porta", async () => {
    const hits: string[] = [];
    const sink = http.createServer((req, res) => {
      hits.push(req.url ?? "");
      res.end("{}");
    });
    await new Promise<void>((resolve) => sink.listen(0, "127.0.0.1", resolve));
    const sinkPort = (sink.address() as net.AddressInfo).port;
    const redirector = http.createServer((_req, res) => {
      res.statusCode = 302;
      res.setHeader("Location", `http://127.0.0.1:${String(sinkPort)}/roubado`);
      res.end();
    });
    await new Promise<void>((resolve) => redirector.listen(0, "127.0.0.1", resolve));
    const port = (redirector.address() as net.AddressInfo).port;
    const { sup } = make({ findPort: () => Promise.resolve(port), healthTimeoutMs: 500 });

    await sup.start().catch(() => undefined);
    await new Promise<void>((resolve) =>
      redirector.close(() => {
        resolve();
      }),
    );
    await new Promise<void>((resolve) =>
      sink.close(() => {
        resolve();
      }),
    );

    expect(hits).toEqual([]);
  });

  it("stop() durante a partida impede o spawn (nada de backend órfão)", async () => {
    let spawned = 0;
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const { sup } = make({
      findPort: () => gate.then(() => 45678),
      spawnFn: (() => {
        spawned += 1;
        throw new Error("não deveria subir");
      }) as unknown as typeof spawn,
    });

    const starting = sup.start();
    await sup.stop(500); // o usuário fecha o app antes de a porta ser escolhida
    release();

    await expect(starting).rejects.toMatchObject({ code: "backend_start_cancelled" });
    expect(spawned).toBe(0);
    expect(sup.state).toBe("idle");
  });

  it("stop() durante um reinício não agenda outro nem muda o estado final", async () => {
    const { sup } = make({ mode: "crash-soon" });
    const events: string[] = [];
    sup.on("restarting", () => events.push("restarting"));
    sup.on("restarted", () => events.push("restarted"));
    await sup.start();
    await once(sup, "restarting"); // o primeiro filho caiu; o segundo está sendo lançado
    await sleep(30);
    events.length = 0;

    await sup.stop(500);
    await sleep(400);

    expect(events).toEqual([]);
    expect(sup.state).toBe("idle");
    expect(sup.pid).toBeUndefined();
  });

  it("filho que morre logo depois de provar o /healthz não vira `running`", async () => {
    // Filho falso: o "backend" HTTP é real, mas o processo é marcado como morto ao responder.
    const token = "t".repeat(43);
    const fake = Object.assign(new EventEmitter(), {
      pid: 4242,
      exitCode: null as number | null,
      signalCode: null,
      stdout: null,
      stderr: null,
    });
    const server = http.createServer((req, res) => {
      const challenge = new URL(req.url ?? "/", "http://127.0.0.1").searchParams.get("challenge");
      const proof = crypto
        .createHmac("sha256", token)
        .update(challenge ?? "")
        .digest("hex");
      fake.exitCode = 1; // morreu no instante em que respondeu
      res.end(JSON.stringify({ status: "ok", proof }));
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const port = (server.address() as net.AddressInfo).port;
    const { sup } = make({
      findPort: () => Promise.resolve(port),
      makeToken: () => token,
      spawnFn: (() => fake) as unknown as typeof spawn,
    });

    await expect(sup.start()).rejects.toMatchObject({ code: "backend_exited_early" });
    await new Promise<void>((resolve) =>
      server.close(() => {
        resolve();
      }),
    );

    expect(sup.state).toBe("idle");
  });

  it("no reinício, escolhe outra porta se a anterior foi ocupada", async () => {
    const ports: number[] = [];
    const { sup } = make({
      mode: "crash-soon",
      findPort: async () => {
        const port = await findFreePort();
        ports.push(port);
        return port;
      },
      isPortFree: () => Promise.resolve(false), // alguém tomou a porta enquanto o backend caía
    });
    const first = await sup.start();

    const restarted = await once<{ port: number; token: string }>(sup, "restarted");

    expect(restarted.port).not.toBe(first.port);
    expect(restarted.port).toBe(ports[1]);
    expect(restarted.token).toBe(first.token); // o token continua o mesmo
  });

  it("o prazo do healthcheck usa o relógio injetado (`now`)", async () => {
    let t = 0;
    const { sup } = make({
      script: NEVER_LISTENS,
      healthTimeoutMs: 10_000,
      now: () => {
        t += 6000; // cada leitura avança 6 s: estoura o prazo na 2ª volta, sem esperar 10 s reais
        return t;
      },
    });

    await expect(sup.start()).rejects.toMatchObject({ code: "backend_start_timeout" });
  });
});
