export interface DevBackend {
  /** URL normalizada: sempre `127.0.0.1` (o cookie do token é gravado nesse host) e com `/`. */
  url: string;
  port: number;
}

/**
 * Valida `AUTOCHANNEL_DEV_BACKEND` (só em desenvolvimento): um backend já rodando na própria
 * máquina. Aceita apenas `http://127.0.0.1:<porta>` ou `http://localhost:<porta>`, sem
 * credenciais na URL: a janela nunca é apontada para fora do loopback (ADR-012).
 */
export function parseDevBackend(raw: string): DevBackend | undefined {
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return undefined;
  }
  const loopback = parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost";
  const hasCredentials = parsed.username !== "" || parsed.password !== "";
  if (parsed.protocol !== "http:" || !loopback || parsed.port === "" || hasCredentials) {
    return undefined;
  }
  return { url: `http://127.0.0.1:${parsed.port}/`, port: Number(parsed.port) };
}
