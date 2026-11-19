import { contextBridge, ipcRenderer } from "electron";
import type { AutochannelApi } from "../shared/ipc";

// Um preload em sandbox só consegue dar require em módulos nativos, então os
// canais ficam aqui em texto. Devem ser idênticos a `IPC` em shared/ipc.ts
// (coberto por teste em src/preload/channels.test.ts).
const CHANNEL_QUIT = "app:quit";
const CHANNEL_VERSION = "app:version";

const api: AutochannelApi = {
  quit: () => ipcRenderer.invoke(CHANNEL_QUIT),
  version: () => ipcRenderer.invoke(CHANNEL_VERSION),
};

contextBridge.exposeInMainWorld("autochannel", api);
