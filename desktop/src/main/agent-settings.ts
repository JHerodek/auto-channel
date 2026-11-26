/**
 * Validação do que o usuário informa no modo agente (F6-T05). Função pura, sem Electron: as mesmas
 * regras de `autochannel agent run` (HTTPS, loopback só em desenvolvimento, token `acag_`, chave de
 * 32 bytes em base64), para o erro aparecer na tela e não só no log do agente.
 */
import { z } from "zod";
import { AGENT_TOKEN_PREFIX } from "./agent-constants";

/** O que a tela manda ao processo principal. Segredos só entram aqui, e saem assim que são guardados. */
export const AgentConfigureSchema = z.object({
  enabled: z.boolean(),
  url: z.string().max(300),
  token: z.string().max(200).optional(),
  signingKey: z.string().max(100).optional(),
});
export type AgentConfigurePayload = z.infer<typeof AgentConfigureSchema>;

export const AGENT_KEY_BYTES = 32;
const LOOPBACK = new Set(["127.0.0.1", "localhost"]);

export type AgentInputError = "url_not_https" | "token_format" | "key_format" | "missing_secrets";

/** HTTPS obrigatório; `http://` só para loopback. Devolve a URL sem barra final, ou `null`. */
export function normalizePanelUrl(raw: string): string | null {
  const trimmed = raw.trim();
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }
  const https = parsed.protocol === "https:";
  const loopback = parsed.protocol === "http:" && LOOPBACK.has(parsed.hostname);
  if (!parsed.hostname || !(https || loopback)) return null;
  return trimmed.replace(/\/+$/, "");
}

export function validateToken(token: string): boolean {
  return token.startsWith(AGENT_TOKEN_PREFIX) && token.length >= 40;
}

export function validateSigningKey(encoded: string): boolean {
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(encoded) || encoded.length % 4 !== 0) return false;
  return Buffer.from(encoded, "base64").length === AGENT_KEY_BYTES;
}
