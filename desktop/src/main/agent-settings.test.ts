import { describe, expect, it } from "vitest";
import { normalizePanelUrl, validateSigningKey, validateToken } from "./agent-settings";

describe("normalizePanelUrl", () => {
  it("aceita HTTPS e tira a barra final", () => {
    expect(normalizePanelUrl("https://painel.exemplo.com/")).toBe("https://painel.exemplo.com");
  });

  it("aceita HTTP só para loopback (desenvolvimento)", () => {
    expect(normalizePanelUrl("http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000");
    expect(normalizePanelUrl("http://localhost:8000")).toBe("http://localhost:8000");
  });

  it.each([
    "http://painel.exemplo.com",
    "ftp://painel.exemplo.com",
    "https://",
    "painel.exemplo.com",
    "",
  ])("recusa %s", (raw) => {
    expect(normalizePanelUrl(raw)).toBeNull();
  });
});

describe("validateToken", () => {
  it("exige o prefixo acag_ e tamanho mínimo", () => {
    expect(validateToken(`acag_${"t".repeat(43)}`)).toBe(true);
    expect(validateToken(`xxxx_${"t".repeat(43)}`)).toBe(false);
    expect(validateToken("acag_curto")).toBe(false);
  });
});

describe("validateSigningKey", () => {
  it("aceita base64 de exatamente 32 bytes", () => {
    expect(validateSigningKey(Buffer.alloc(32, 7).toString("base64"))).toBe(true);
  });

  it("recusa tamanho errado, caracteres inválidos e base64 sem múltiplo de 4", () => {
    expect(validateSigningKey(Buffer.alloc(16, 7).toString("base64"))).toBe(false);
    expect(validateSigningKey("não é base64!!")).toBe(false);
    expect(validateSigningKey("abc")).toBe(false);
  });
});
