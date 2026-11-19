/** Notificações nativas (F2-T06, passo 5): o main lê o SSE do backend e avisa o que importa. */

export interface SseEvent {
  id?: string;
  type: string;
  data: string;
}

export interface AppNotification {
  title: string;
  body: string;
}

/** Quebra um pedaço de SSE em eventos completos. O resto (quadro ainda incompleto) volta em `rest`. */
export function parseSse(buffer: string): { events: SseEvent[]; rest: string } {
  const frames = buffer.split("\n\n");
  const rest = frames.pop() ?? "";
  const events: SseEvent[] = [];
  for (const frame of frames) {
    let id: string | undefined;
    let type = "message";
    const dataLines: string[] = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith(":") || line === "") continue;
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
      if (field === "id") id = value;
      else if (field === "event") type = value;
      else if (field === "data") dataLines.push(value);
    }
    if (dataLines.length > 0) {
      events.push({ id, type, data: dataLines.join("\n") });
    }
  }
  return { events, rest };
}

/** Texto da notificação para um evento, ou `null` quando o evento não avisa nada. */
export function notificationFor(type: string, data: unknown): AppNotification | null {
  const payload =
    typeof data === "object" && data !== null ? (data as Record<string, unknown>) : {};
  if (type === "production.updated") {
    if (payload.status === "REVIEW") {
      return { title: "Vídeo pronto para aprovar", body: "Uma produção chegou à revisão." };
    }
    if (payload.status === "FAILED") {
      return { title: "Produção falhou", body: "Abra a produção para ver o motivo." };
    }
    return null;
  }
  if (type === "job.updated") {
    if (payload.type === "publish.upload" && payload.status === "succeeded") {
      return { title: "Publicação concluída", body: "O vídeo foi enviado." };
    }
    return null;
  }
  if (type === "quota.exhausted") {
    return {
      title: "Cota de publicação esgotada",
      body: "O envio foi reagendado automaticamente.",
    };
  }
  if (type === "storage.alert") {
    const percent = typeof payload.percent === "number" ? Math.round(payload.percent) : null;
    const state = payload.state === "full" ? "cheio" : "quase cheio";
    return {
      title: `Armazenamento ${state}`,
      body: percent === null ? "Libere espaço nas Configurações." : `Uso em ${String(percent)}%.`,
    };
  }
  return null;
}

/** Espera antes de reconectar o SSE: 1 s, 2 s, 4 s... até 30 s. */
export function nextBackoffMs(attempt: number): number {
  return Math.min(1000 * 2 ** attempt, 30_000);
}

/** Mostra a notificação só se o usuário a deixou ligada. */
export function handleSseEvent(
  event: SseEvent,
  enabled: boolean,
  show: (notification: AppNotification) => void,
): void {
  if (!enabled) return;
  let data: unknown;
  try {
    data = JSON.parse(event.data);
  } catch {
    return;
  }
  const notification = notificationFor(event.type, data);
  if (notification) show(notification);
}

export interface SubscribeInput {
  baseUrl: string;
  token: string;
  fetch: typeof globalThis.fetch;
  onEvent: (event: SseEvent) => void;
  signal: AbortSignal;
  /** Espera entre tentativas (injetável nos testes). */
  sleep?: (ms: number) => Promise<void>;
}

/**
 * Assina `/api/v1/events` até `signal` ser abortado. Quando a conexão cai, reconecta com
 * backoff (1 s, 2 s, 4 s... até 30 s); quem recebe um evento zera o backoff.
 */
export async function subscribeEvents(input: SubscribeInput): Promise<void> {
  const sleep = input.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const decoder = new TextDecoder();
  let attempt = 0;
  // Função: o TypeScript não estreita o sinal entre chamadas, então a checagem é sempre atual.
  const stopped = (): boolean => input.signal.aborted;
  while (!stopped()) {
    try {
      const response = await input.fetch(`${input.baseUrl}/api/v1/events`, {
        headers: { Authorization: `Bearer ${input.token}`, Accept: "text/event-stream" },
        redirect: "error",
        signal: input.signal,
      });
      if (!response.ok || response.body === null) {
        throw new Error(`eventos: HTTP ${String(response.status)}`);
      }
      const reader = response.body.getReader();
      let buffer = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parsed = parseSse(buffer);
        buffer = parsed.rest;
        for (const event of parsed.events) {
          attempt = 0;
          input.onEvent(event);
          if (stopped()) return;
        }
      }
    } catch {
      // Cair a conexão é normal (reinício do backend). Só o abort encerra o laço.
    }
    if (stopped()) return;
    await sleep(nextBackoffMs(attempt));
    attempt += 1;
  }
}
