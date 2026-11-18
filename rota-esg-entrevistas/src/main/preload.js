const { contextBridge, ipcRenderer } = require('electron');

// Superfície mínima exposta ao renderer: nenhuma chamada genérica ao sistema de arquivos.
contextBridge.exposeInMainWorld('api', {
  getSeed: () => ipcRenderer.invoke('seed:get'),
  getStore: () => ipcRenderer.invoke('store:get'),
  setStore: (data) => ipcRenderer.invoke('store:set', data),
  importInterviews: () => ipcRenderer.invoke('interviews:import'),
  exportInterview: (interview) => ipcRenderer.invoke('interview:export', interview),
  exportExcel: (payload) => ipcRenderer.invoke('excel:export', payload),
});
