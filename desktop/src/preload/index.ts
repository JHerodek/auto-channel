import { contextBridge, ipcRenderer } from "electron";
import type { AutochannelApi } from "../shared/ipc";

// Um preload em sandbox só consegue dar require em módulos nativos, então os
// canais ficam aqui em texto. Devem ser idênticos a `IPC` em shared/ipc.ts
// (coberto por teste em src/preload/channels.test.ts).
const CHANNEL_QUIT = "app:quit";
const CHANNEL_VERSION = "app:version";
const CHANNEL_RETRY_BACKEND = "backend:retry";
const CHANNEL_OPEN_LOGS = "logs:open";
const CHANNEL_SET_AUTOSTART = "autostart:set";
const CHANNEL_GPU_INFO = "gpu:info";
const CHANNEL_REPAIR = "backend:repair";
const CHANNEL_LEGAL_TEXT = "legal:read";
const CHANNEL_CREATE_SHORTCUT = "components:create-shortcut";
const CHANNEL_COMPONENTS_STATE = "components:state";
const CHANNEL_AGENT_STATUS = "agent:status";
const CHANNEL_AGENT_CONFIGURE = "agent:configure";

const api: AutochannelApi = {
  quit: () => ipcRenderer.invoke(CHANNEL_QUIT),
  version: () => ipcRenderer.invoke(CHANNEL_VERSION),
  retryBackend: () => ipcRenderer.invoke(CHANNEL_RETRY_BACKEND),
  openLogs: () => ipcRenderer.invoke(CHANNEL_OPEN_LOGS),
  setAutoStart: (enabled) => ipcRenderer.invoke(CHANNEL_SET_AUTOSTART, enabled),
  gpuInfo: () => ipcRenderer.invoke(CHANNEL_GPU_INFO),
  repair: () => ipcRenderer.invoke(CHANNEL_REPAIR),
  legalText: (name) => ipcRenderer.invoke(CHANNEL_LEGAL_TEXT, name),
  createShortcut: () => ipcRenderer.invoke(CHANNEL_CREATE_SHORTCUT),
  componentsState: () => ipcRenderer.invoke(CHANNEL_COMPONENTS_STATE),
  agentStatus: () => ipcRenderer.invoke(CHANNEL_AGENT_STATUS),
  agentConfigure: (input) => ipcRenderer.invoke(CHANNEL_AGENT_CONFIGURE, input),
};

contextBridge.exposeInMainWorld("autochannel", api);
