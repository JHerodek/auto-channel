/** Textos da bandeja (pt-BR). */
export const TRAY_LABELS = {
  open: "Abrir Auto-Channel",
  queue: "Fila",
  quit: "Sair do Auto-Channel",
} as const;

export interface TrayHandlers {
  open: () => void;
  queue: () => void;
  quit: () => void;
}

/** Item de menu, sem depender do tipo do Electron (testável). */
export type TrayMenuItem = { label: string; click: () => void } | { type: "separator" };

/** Menu da bandeja: abrir, fila, separador e sair. */
export function buildTrayMenu(handlers: TrayHandlers): TrayMenuItem[] {
  return [
    { label: TRAY_LABELS.open, click: handlers.open },
    { label: TRAY_LABELS.queue, click: handlers.queue },
    { type: "separator" },
    { label: TRAY_LABELS.quit, click: handlers.quit },
  ];
}

/** Fechar no `X` só esconde a janela quando `closeToTray` está ligado e o app não está saindo. */
export function shouldHideOnClose(config: { closeToTray: boolean }, quitting: boolean): boolean {
  return config.closeToTray && !quitting;
}
