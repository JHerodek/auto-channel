import { describe, expect, it } from "vitest";
import { canStartBackend, singleFlight } from "./startGuard";

describe("canStartBackend", () => {
  it("permite com o backend parado, falho ou ainda sem supervisor", () => {
    expect(canStartBackend(undefined)).toBe(true);
    expect(canStartBackend("idle")).toBe(true);
    expect(canStartBackend("failed")).toBe(true);
  });

  it("recusa com o backend iniciando, reiniciando, rodando ou parando", () => {
    for (const state of ["starting", "restarting", "running", "stopping"] as const) {
      expect(canStartBackend(state)).toBe(false);
    }
  });
});

describe("singleFlight", () => {
  it("chamadas simultâneas compartilham uma só execução", async () => {
    let calls = 0;
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const run = singleFlight(async () => {
      calls += 1;
      await gate;
      return "ok";
    });

    const a = run();
    const b = run();
    release();

    expect(await a).toBe("ok");
    expect(await b).toBe("ok");
    expect(calls).toBe(1);
  });

  it("depois de terminar (ou falhar), a próxima chamada começa outra execução", async () => {
    let calls = 0;
    const run = singleFlight(() => {
      calls += 1;
      return calls === 1 ? Promise.reject(new Error("falhou")) : Promise.resolve("ok");
    });

    await expect(run()).rejects.toThrow("falhou");
    expect(await run()).toBe("ok");
    expect(calls).toBe(2);
  });
});
