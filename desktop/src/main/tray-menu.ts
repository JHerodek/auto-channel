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
export type TrayMenuItem =
  { label: string; click: () => void; enabled?: boolean } | { type: "separator" };

/** Texto do estado do modo agente na bandeja (F6-T05). Só informa: não é clicável. */
export function agentTrayLabel(state: { enabled: boolean; state: string }): string {
  if (!state.enabled) return "Modo agente desligado";
  if (state.state === "running") return "Agente: ativo";
  if (state.state === "failed") return "Agente: falhou";
  return "Agente: parado";
}

/** Menu da bandeja: abrir, fila, separador, estado do agente (se houver), separador e sair. */
export function buildTrayMenu(handlers: TrayHandlers, agentLabel?: string): TrayMenuItem[] {
  const agent: TrayMenuItem[] =
    agentLabel === undefined ? [] : [{ label: agentLabel, click: () => undefined, enabled: false }];
  return [
    { label: TRAY_LABELS.open, click: handlers.open },
    { label: TRAY_LABELS.queue, click: handlers.queue },
    { type: "separator" },
    ...agent,
    ...(agentLabel === undefined ? [] : [{ type: "separator" as const }]),
    { label: TRAY_LABELS.quit, click: handlers.quit },
  ];
}

/** Fechar no `X` só esconde a janela quando `closeToTray` está ligado e o app não está saindo. */
export function shouldHideOnClose(config: { closeToTray: boolean }, quitting: boolean): boolean {
  return config.closeToTray && !quitting;
}
