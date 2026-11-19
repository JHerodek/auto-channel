/** Primeira verificação 30 s depois do início; depois, a cada 6 h. */
export const FIRST_CHECK_MS = 30_000;
export const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000;

/** Parte do `autoUpdater` que o controlador usa (o teste troca por um EventEmitter). */
export interface UpdaterLike {
  autoDownload: boolean;
  on(
    event: "update-available" | "update-downloaded" | "error",
    listener: (payload: unknown) => void,
  ): unknown;
  checkForUpdates: () => Promise<unknown>;
  downloadUpdate: () => Promise<unknown>;
  quitAndInstall: () => void;
}

/** Perguntas e ações do app. Os diálogos são nativos e ficam em `index.ts`. */
export interface UpdateHooks {
  /** Oferece o download de uma versão nova. Devolve `true` se o usuário aceitar. */
  confirmDownload: (version: string) => Promise<boolean>;
  /** Oferece reiniciar para instalar a versão já baixada. */
  confirmRestart: (version: string) => Promise<boolean>;
  /** Para o backend antes de o instalador substituir os arquivos. */
  stopBackend: () => Promise<void>;
  logError: (message: string) => void;
}

/** Extrai a versão do evento do updater (`UpdateInfo.version`); sem ela, não se confia no evento. */
function versionOf(payload: unknown): string {
  if (typeof payload === "object" && payload !== null && "version" in payload) {
    const { version } = payload;
    if (typeof version === "string") return version;
  }
  return "desconhecida";
}

/**
 * Atualização automática (F2-T09, passo 4). Nunca instala sem o usuário: o download e a
 * reinicialização dependem de confirmação. Quem chama decide se o app é empacotado.
 */
export class UpdateController {
  private firstTimer: NodeJS.Timeout | undefined;
  private repeatTimer: NodeJS.Timeout | undefined;

  constructor(
    private readonly updater: UpdaterLike,
    private readonly hooks: UpdateHooks,
  ) {
    updater.autoDownload = false;
    updater.on("update-available", (payload) => {
      void this.onAvailable(versionOf(payload));
    });
    updater.on("update-downloaded", (payload) => {
      void this.onDownloaded(versionOf(payload));
    });
    updater.on("error", (error: unknown) => {
      this.hooks.logError(`atualização: ${error instanceof Error ? error.message : String(error)}`);
    });
  }

  /** Agenda a primeira verificação e as seguintes. Chamar só em app empacotado. */
  start(): void {
    this.stop();
    this.firstTimer = setTimeout(() => {
      void this.check();
      this.repeatTimer = setInterval(() => {
        void this.check();
      }, CHECK_INTERVAL_MS);
    }, FIRST_CHECK_MS);
  }

  stop(): void {
    if (this.firstTimer) clearTimeout(this.firstTimer);
    if (this.repeatTimer) clearInterval(this.repeatTimer);
    this.firstTimer = undefined;
    this.repeatTimer = undefined;
  }

  private async check(): Promise<void> {
    try {
      await this.updater.checkForUpdates();
    } catch (error) {
      this.hooks.logError(
        `verificação de atualização falhou: ${error instanceof Error ? error.message : String(error)}`,
      );
    }
  }

  private async onAvailable(version: string): Promise<void> {
    if (await this.hooks.confirmDownload(version)) {
      await this.updater.downloadUpdate();
    }
  }

  private async onDownloaded(version: string): Promise<void> {
    if (!(await this.hooks.confirmRestart(version))) return;
    // Primeiro o backend para (sem deixar processo órfão); só então o instalador roda.
    await this.hooks.stopBackend();
    this.updater.quitAndInstall();
  }
}
