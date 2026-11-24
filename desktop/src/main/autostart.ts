/** Argumento que o Windows passa ao abrir com a sessão: só a bandeja, sem a janela. */
export const HIDDEN_ARG = "--hidden";

export interface LoginItemSettings {
  openAtLogin: boolean;
  args: string[];
}

/** Configuração do item de inicialização do Windows para a preferência do usuário. */
export function loginItemSettings(autoStart: boolean): LoginItemSettings {
  return { openAtLogin: autoStart, args: [HIDDEN_ARG] };
}

/**
 * Aplica o auto-início. Só no app empacotado: em desenvolvimento não se mexe no Windows.
 * Devolve se a configuração foi aplicada.
 */
export function applyAutoStart(
  autoStart: boolean,
  isPackaged: boolean,
  setLoginItem: (settings: LoginItemSettings) => void,
): boolean {
  if (!isPackaged) return false;
  setLoginItem(loginItemSettings(autoStart));
  return true;
}

/** Iniciado com a sessão (`--hidden`): a janela não abre, só a bandeja. */
export function startsHidden(argv: readonly string[]): boolean {
  return argv.includes(HIDDEN_ARG);
}
