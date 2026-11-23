// Fonte única dos canais IPC. Canal novo entra aqui e na interface tipada.
export const IPC = {
  quit: "app:quit",
  version: "app:version",
  retryBackend: "backend:retry",
  openLogs: "logs:open",
  setAutoStart: "autostart:set",
  gpuInfo: "gpu:info",
} as const;

export interface AutochannelApi {
  quit(): Promise<void>;
  version(): Promise<string>;
  /** Tela de erro: tenta iniciar o backend de novo. */
  retryBackend(): Promise<void>;
  /** Abre a pasta de logs no explorador de arquivos. */
  openLogs(): Promise<void>;
  /** Liga ou desliga abrir com o Windows (só o app instalado). */
  setAutoStart(enabled: boolean): Promise<void>;
  /** GPU NVIDIA e VRAM (sem erro: `vendor: "unknown"` quando não há). */
  gpuInfo(): Promise<GpuInfo>;
}

export type GpuInfo = { vendor: "nvidia"; name: string; vramMb: number } | { vendor: "unknown" };
