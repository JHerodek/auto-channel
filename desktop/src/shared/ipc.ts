// Fonte única dos canais IPC. Canal novo entra aqui e na interface tipada.
export const IPC = { quit: "app:quit", version: "app:version" } as const;

export interface AutochannelApi {
  quit(): Promise<void>;
  version(): Promise<string>;
}
