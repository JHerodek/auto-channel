import { describe, expect, it, vi } from "vitest";

import { hasActiveWork, requestQuit, type QuitChoice, WORK_QUERIES } from "./quit";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** `fetch` falso: responde por consulta, com o `items` pedido. */
type FetchFn = typeof globalThis.fetch;

function fakeFetch(itemsByQuery: Record<string, unknown[]>) {
  return vi.fn<FetchFn>((input) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const query = Object.keys(itemsByQuery).find((q) => url.endsWith(q));
    if (!query) return Promise.resolve(jsonResponse({ items: [] }));
    return Promise.resolve(jsonResponse({ items: itemsByQuery[query], next_cursor: null }));
  });
}

const BASE = "http://127.0.0.1:9000";
const TOKEN = "t".repeat(43);

describe("hasActiveWork", () => {
  it("sem jobs em andamento, não há trabalho", async () => {
    const fetchImpl = fakeFetch({});
    const busy = await hasActiveWork({ baseUrl: BASE, token: TOKEN, fetch: fetchImpl });
    expect(busy).toBe(false);
    expect(fetchImpl).toHaveBeenCalledTimes(WORK_QUERIES.length);
  });

  it("consulta com o token no cabeçalho Bearer", async () => {
    const fetchImpl = fakeFetch({});
    await hasActiveWork({ baseUrl: BASE, token: TOKEN, fetch: fetchImpl });
    const init = fetchImpl.mock.calls[0]?.[1];
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` });
    expect(init?.signal).toBeDefined();
  });

  it("um job leased conta como trabalho", async () => {
    const fetchImpl = fakeFetch({ [WORK_QUERIES[0]]: [{ id: "j1", status: "leased" }] });
    expect(await hasActiveWork({ baseUrl: BASE, token: TOKEN, fetch: fetchImpl })).toBe(true);
  });

  it("um envio agendado conta como trabalho", async () => {
    const fetchImpl = fakeFetch({ [WORK_QUERIES[1]]: [{ id: "p1" }] });
    expect(await hasActiveWork({ baseUrl: BASE, token: TOKEN, fetch: fetchImpl })).toBe(true);
  });

  it("falha de rede conta como trabalho (pergunta antes de sair)", async () => {
    const fetchImpl = vi.fn<FetchFn>(() => Promise.reject(new Error("ECONNREFUSED")));
    expect(await hasActiveWork({ baseUrl: BASE, token: TOKEN, fetch: fetchImpl })).toBe(true);
  });

  it("resposta de erro HTTP conta como trabalho", async () => {
    const fetchImpl = vi.fn<FetchFn>(() => Promise.resolve(jsonResponse({}, 500)));
    expect(await hasActiveWork({ baseUrl: BASE, token: TOKEN, fetch: fetchImpl })).toBe(true);
  });
});

describe("requestQuit", () => {
  function deps(overrides: Partial<Parameters<typeof requestQuit>[0]> = {}) {
    return {
      hasWork: vi.fn(() => Promise.resolve(false)),
      confirm: vi.fn((): Promise<QuitChoice> => Promise.resolve("cancel")),
      quit: vi.fn(() => Promise.resolve()),
      ...overrides,
    };
  }

  it("sem trabalho, sai direto sem perguntar", async () => {
    const d = deps();
    expect(await requestQuit(d)).toBe("quit");
    expect(d.confirm).not.toHaveBeenCalled();
    expect(d.quit).toHaveBeenCalledTimes(1);
  });

  it("com trabalho, mostra a confirmação", async () => {
    const d = deps({ hasWork: vi.fn(() => Promise.resolve(true)) });
    await requestQuit(d);
    expect(d.confirm).toHaveBeenCalledTimes(1);
  });

  it("Cancelar não sai", async () => {
    const d = deps({
      hasWork: vi.fn(() => Promise.resolve(true)),
      confirm: vi.fn(() => Promise.resolve<QuitChoice>("cancel")),
    });
    expect(await requestQuit(d)).toBe("cancel");
    expect(d.quit).not.toHaveBeenCalled();
  });

  it("Continuar em segundo plano não sai e avisa que segue rodando", async () => {
    const d = deps({
      hasWork: vi.fn(() => Promise.resolve(true)),
      confirm: vi.fn(() => Promise.resolve<QuitChoice>("background")),
    });
    expect(await requestQuit(d)).toBe("continue");
    expect(d.quit).not.toHaveBeenCalled();
  });

  it("Sair mesmo assim sai", async () => {
    const d = deps({
      hasWork: vi.fn(() => Promise.resolve(true)),
      confirm: vi.fn(() => Promise.resolve<QuitChoice>("quit")),
    });
    expect(await requestQuit(d)).toBe("quit");
    expect(d.quit).toHaveBeenCalledTimes(1);
  });
});
