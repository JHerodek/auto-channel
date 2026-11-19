import { describe, expect, it, vi } from "vitest";

import {
  type AppNotification,
  handleSseEvent,
  nextBackoffMs,
  notificationFor,
  parseSse,
  type SseEvent,
  subscribeEvents,
} from "./notifications";

describe("parseSse", () => {
  it("lê um evento completo com id, tipo e dados", () => {
    const { events, rest } = parseSse(
      'id: 7\nevent: production.updated\ndata: {"status":"REVIEW"}\n\n',
    );
    expect(events).toEqual([{ id: "7", type: "production.updated", data: '{"status":"REVIEW"}' }]);
    expect(rest).toBe("");
  });

  it("guarda o quadro incompleto no resto", () => {
    const { events, rest } = parseSse('id: 1\nevent: job.updated\ndata: {"a":');
    expect(events).toEqual([]);
    expect(rest).toBe('id: 1\nevent: job.updated\ndata: {"a":');
  });

  it("ignora comentários de ping", () => {
    const { events } = parseSse(": ping\n\nevent: quota.exhausted\ndata: {}\n\n");
    expect(events.map((e) => e.type)).toEqual(["quota.exhausted"]);
  });
});

describe("notificationFor", () => {
  it("produção em REVIEW avisa para aprovar", () => {
    expect(notificationFor("production.updated", { status: "REVIEW" })?.title).toBe(
      "Vídeo pronto para aprovar",
    );
  });

  it("produção em FAILED avisa a falha", () => {
    expect(notificationFor("production.updated", { status: "FAILED" })?.title).toBe(
      "Produção falhou",
    );
  });

  it("outros estados de produção não avisam", () => {
    expect(notificationFor("production.updated", { status: "SCRIPTING" })).toBeNull();
  });

  it("publicação concluída, cota esgotada e alerta de armazenamento avisam", () => {
    expect(
      notificationFor("job.updated", { type: "publish.upload", status: "succeeded" })?.title,
    ).toBe("Publicação concluída");
    expect(notificationFor("quota.exhausted", {})?.title).toBe("Cota de publicação esgotada");
    expect(notificationFor("storage.alert", { state: "full", percent: 97.4 })?.body).toBe(
      "Uso em 97%.",
    );
  });

  it("evento que não avisa devolve null", () => {
    expect(notificationFor("idea.updated", {})).toBeNull();
  });
});

describe("handleSseEvent", () => {
  const review: SseEvent = {
    type: "production.updated",
    data: '{"production_id":"p1","status":"REVIEW"}',
  };

  it("com as notificações ligadas, mostra uma vez", () => {
    const show = vi.fn<(n: AppNotification) => void>();
    handleSseEvent(review, true, show);
    expect(show).toHaveBeenCalledTimes(1);
    expect(show.mock.calls[0]?.[0].title).toBe("Vídeo pronto para aprovar");
  });

  it("com as notificações desligadas, não mostra nada", () => {
    const show = vi.fn<(n: AppNotification) => void>();
    handleSseEvent(review, false, show);
    expect(show).not.toHaveBeenCalled();
  });

  it("dados que não são JSON são ignorados sem lançar", () => {
    const show = vi.fn<(n: AppNotification) => void>();
    handleSseEvent({ type: "production.updated", data: "{ruim" }, true, show);
    expect(show).not.toHaveBeenCalled();
  });
});

describe("nextBackoffMs", () => {
  it("cresce de 1 s em 1 s até o teto de 30 s", () => {
    expect([0, 1, 2, 3].map(nextBackoffMs)).toEqual([1000, 2000, 4000, 8000]);
    expect(nextBackoffMs(20)).toBe(30_000);
  });
});

describe("subscribeEvents", () => {
  it("entrega os eventos do SSE e para quando o sinal é abortado", async () => {
    const controller = new AbortController();
    const received: string[] = [];
    const encoder = new TextEncoder();
    const fetchImpl = vi.fn<typeof fetch>(() => {
      const body = new ReadableStream<Uint8Array>({
        start(streamController) {
          streamController.enqueue(
            encoder.encode('id: 1\nevent: quota.exhausted\ndata: {"publication_id":"x"}\n\n'),
          );
        },
      });
      return Promise.resolve(new Response(body, { status: 200 }));
    });

    await subscribeEvents({
      baseUrl: "http://127.0.0.1:9000",
      token: "t".repeat(43),
      fetch: fetchImpl,
      signal: controller.signal,
      sleep: () => Promise.resolve(),
      onEvent: (event) => {
        received.push(event.type);
        controller.abort();
      },
    });

    expect(received).toEqual(["quota.exhausted"]);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    const init = fetchImpl.mock.calls[0]?.[1];
    expect(init?.headers).toMatchObject({ Authorization: `Bearer ${"t".repeat(43)}` });
  });

  it("reconecta depois de uma falha, esperando o backoff", async () => {
    const controller = new AbortController();
    const sleeps: number[] = [];
    let calls = 0;
    const fetchImpl = vi.fn<typeof fetch>(() => {
      calls += 1;
      if (calls >= 3) controller.abort();
      return Promise.reject(new Error("ECONNREFUSED"));
    });

    await subscribeEvents({
      baseUrl: "http://127.0.0.1:9000",
      token: "t".repeat(43),
      fetch: fetchImpl,
      signal: controller.signal,
      sleep: (ms) => {
        sleeps.push(ms);
        return Promise.resolve();
      },
      onEvent: () => undefined,
    });

    expect(sleeps).toEqual([1000, 2000]);
  });
});
