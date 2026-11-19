import { describe, expect, it } from "vitest";
import { errorScreenUrl, loadingScreenUrl } from "./screens";

function html(url: string): string {
  expect(url.startsWith("data:text/html;charset=utf-8,")).toBe(true);
  return decodeURIComponent(url.slice("data:text/html;charset=utf-8,".length));
}

describe("telas de carregamento e de erro", () => {
  it("a tela de carregamento diz que o app está iniciando", () => {
    expect(html(loadingScreenUrl())).toContain("Iniciando o Auto-Channel");
  });

  it("a tela de erro tem Ver log e Tentar de novo, ligados à API do preload", () => {
    const page = html(errorScreenUrl("O backend não respondeu em 30 s."));

    expect(page).toContain("Ver log");
    expect(page).toContain("Tentar de novo");
    expect(page).toContain("window.autochannel.openLogs()");
    expect(page).toContain("window.autochannel.retryBackend()");
    expect(page).toContain("O backend não respondeu em 30 s.");
  });

  it("escapa o HTML da mensagem de erro (nada de injeção na tela de erro)", () => {
    const page = html(errorScreenUrl('<img src=x onerror="alert(1)">'));

    expect(page).not.toContain("<img");
    expect(page).toContain("&lt;img");
  });

  it("não carrega nada de fora (sem links nem scripts externos)", () => {
    const page = html(errorScreenUrl("x")) + html(loadingScreenUrl());

    expect(page).not.toMatch(/https?:\/\//);
    expect(page).not.toMatch(/<script[^>]*src=/);
  });

  it("a tela de erro tem a própria CSP, só com script em linha", () => {
    expect(html(errorScreenUrl("x"))).toContain("Content-Security-Policy");
  });
});
