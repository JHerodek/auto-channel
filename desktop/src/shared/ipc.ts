// Fonte única dos canais IPC. Canal novo entra aqui e na interface tipada.
export const IPC = {
  quit: "app:quit",
  version: "app:version",
  retryBackend: "backend:retry",
  openLogs: "logs:open",
} as const;

export interface AutochannelApi {
  quit(): Promise<void>;
  version(): Promise<string>;
  /** Tela de erro: tenta iniciar o backend de novo. */
  retryBackend(): Promise<void>;
  /** Abre a pasta de logs no explorador de arquivos. */
  openLogs(): Promise<void>;
}
