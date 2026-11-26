import { describe, expect, it, vi } from "vitest";

import { agentTrayLabel, buildTrayMenu, shouldHideOnClose, TRAY_LABELS } from "./tray-menu";

describe("buildTrayMenu", () => {
  it("tem abrir, fila, separador e sair, nesta ordem", () => {
    const handlers = { open: vi.fn(), queue: vi.fn(), quit: vi.fn() };
    const menu = buildTrayMenu(handlers);

    expect(menu.map((item) => ("label" in item ? item.label : "---"))).toEqual([
      "Abrir Auto-Channel",
      "Fila",
      "---",
      "Sair do Auto-Channel",
    ]);
  });

  it("cada item chama o handler certo", () => {
    const handlers = { open: vi.fn(), queue: vi.fn(), quit: vi.fn() };
    const [open, queue, , quit] = buildTrayMenu(handlers);
    if (!open || !queue || !quit || !("click" in open) || !("click" in queue)) {
      throw new Error("menu inesperado");
    }
    if (!("click" in quit)) throw new Error("menu inesperado");

    open.click();
    queue.click();
    quit.click();

    expect(handlers.open).toHaveBeenCalledTimes(1);
    expect(handlers.queue).toHaveBeenCalledTimes(1);
    expect(handlers.quit).toHaveBeenCalledTimes(1);
  });

  it("os textos da bandeja estão em pt-BR", () => {
    expect(TRAY_LABELS.quit).toBe("Sair do Auto-Channel");
  });
});

describe("shouldHideOnClose", () => {
  it("com closeToTray ligado, fechar só esconde", () => {
    expect(shouldHideOnClose({ closeToTray: true }, false)).toBe(true);
  });

  it("com closeToTray desligado, fechar fecha de verdade", () => {
    expect(shouldHideOnClose({ closeToTray: false }, false)).toBe(false);
  });

  it("ao sair, nunca só esconde, mesmo com closeToTray ligado", () => {
    expect(shouldHideOnClose({ closeToTray: true }, true)).toBe(false);
  });
});

describe("estado do agente na bandeja (F6-T05)", () => {
  const handlers = { open: () => undefined, queue: () => undefined, quit: () => undefined };

  it("o texto do estado cobre desligado, ativo, parado e falho", () => {
    expect(agentTrayLabel({ enabled: false, state: "stopped" })).toBe("Modo agente desligado");
    expect(agentTrayLabel({ enabled: true, state: "running" })).toBe("Agente: ativo");
    expect(agentTrayLabel({ enabled: true, state: "stopped" })).toBe("Agente: parado");
    expect(agentTrayLabel({ enabled: true, state: "failed" })).toBe("Agente: falhou");
  });

  it("sem rótulo do agente, o menu é o de sempre", () => {
    expect(buildTrayMenu(handlers).map((item) => ("label" in item ? item.label : "-"))).toEqual([
      TRAY_LABELS.open,
      TRAY_LABELS.queue,
      "-",
      TRAY_LABELS.quit,
    ]);
  });

  it("com rótulo, o estado aparece como item desabilitado entre os separadores", () => {
    const items = buildTrayMenu(handlers, "Agente: ativo");
    const agentItem = items.find((item) => "label" in item && item.label === "Agente: ativo");
    expect(agentItem).toMatchObject({ enabled: false });
    expect(items.filter((item) => "type" in item)).toHaveLength(2);
  });
});
