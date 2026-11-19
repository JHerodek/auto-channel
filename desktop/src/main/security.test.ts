import { describe, expect, it } from "vitest";
import { assertTrustedSender, isAppUrl } from "./security";

const APP = "http://127.0.0.1:8765/";
const PAGE = "data:text/html,<h1>Auto-Channel</h1>";

describe("assertTrustedSender", () => {
  it("aceita remetente da mesma origem da janela", () => {
    expect(() => {
      assertTrustedSender("http://127.0.0.1:8765/projetos", APP);
    }).not.toThrow();
  });

  it("rejeita outra origem", () => {
    expect(() => {
      assertTrustedSender("https://evil.example/", APP);
    }).toThrow(/não confiável/);
  });

  it("rejeita file://", () => {
    expect(() => {
      assertTrustedSender("file:///C:/Windows/win.ini", APP);
    }).toThrow(/não confiável/);
  });

  it("rejeita remetente sem URL", () => {
    expect(() => {
      assertTrustedSender("", APP);
    }).toThrow(/sem URL/);
  });

  it("aceita a página data: exatamente igual à da janela", () => {
    expect(() => {
      assertTrustedSender(PAGE, PAGE);
    }).not.toThrow();
  });

  it("rejeita outra página data:", () => {
    expect(() => {
      assertTrustedSender("data:text/html,<h1>x</h1>", PAGE);
    }).toThrow(/não confiável/);
  });
});

describe("isAppUrl (navegação)", () => {
  it("bloqueia file:// quando a janela está em data:", () => {
    expect(isAppUrl("file:///C:/Users/x/AppData/Roaming/Auto-Channel/data/", PAGE)).toBe(false);
  });

  it("bloqueia about:, javascript: e outras páginas data: com a janela em data:", () => {
    expect(isAppUrl("about:blank", PAGE)).toBe(false);
    expect(isAppUrl("javascript:alert(1)", PAGE)).toBe(false);
    expect(isAppUrl("data:text/html,<script>x</script>", PAGE)).toBe(false);
  });

  it("permite a própria página data:", () => {
    expect(isAppUrl(PAGE, PAGE)).toBe(true);
  });

  it("permite a origem http da janela e bloqueia outras origens", () => {
    expect(isAppUrl("http://127.0.0.1:8765/x", APP)).toBe(true);
    expect(isAppUrl("http://127.0.0.1:9999/x", APP)).toBe(false);
    expect(isAppUrl("https://evil.example/", APP)).toBe(false);
  });

  it("nega URL inválida (fail-closed)", () => {
    expect(isAppUrl("não é url", APP)).toBe(false);
  });
});
