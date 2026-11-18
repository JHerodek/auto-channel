const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const store = require('./store');
const { buildWorkbook } = require('./excel');

const SEED = require('../shared/seed.json');
const Logic = require('../shared/logic.js');

// Pasta de dados fixa, igual em desenvolvimento e no app instalado
// (senão o nome do produto mudaria a pasta e as entrevistas importadas "sumiriam").
app.setPath('userData', path.join(app.getPath('appData'), 'rota-esg-entrevistas'));

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 900,
    minHeight: 600,
    title: 'Rota ESG · Entrevistas',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: 'deny' }; });
  win.loadFile(path.join(__dirname, '..', 'renderer', 'index.html'));
}

app.whenReady().then(() => {
  ipcMain.handle('seed:get', () => SEED);

  ipcMain.handle('store:get', () => store.load(app));

  // Entrevistador importa os arquivos .json que os entrevistados exportaram.
  ipcMain.handle('interviews:import', async (event) => {
    const win = BrowserWindow.fromWebContents(event.sender);
    const res = await dialog.showOpenDialog(win, {
      title: 'Importar respostas de entrevistas',
      filters: [{ name: 'Entrevista (JSON)', extensions: ['json'] }],
      properties: ['openFile', 'multiSelections'],
    });
    if (res.canceled) return { imported: 0, rejected: [] };
    const data = store.load(app);
    const rejected = [];
    let imported = 0;
    for (const file of res.filePaths) {
      try {
        const parsed = JSON.parse(fs.readFileSync(file, 'utf-8'));
        const list = Array.isArray(parsed) ? parsed : [parsed];
        for (const iv of list) {
          if (!store.validInterview(iv)) { rejected.push(path.basename(file)); continue; }
          const idx = data.interviews.findIndex((x) => x.id === iv.id);
          // Mantém a revisão do entrevistador se a mesma entrevista for importada de novo.
          if (idx >= 0) {
            data.interviews[idx] = { ...iv, review: data.interviews[idx].review || {} };
          } else {
            data.interviews.push({ ...iv, review: iv.review || {} });
          }
          imported++;
        }
      } catch {
        rejected.push(path.basename(file));
      }
    }
    store.save(app, data);
    return { imported, rejected, store: data };
  });

  // Gravação do estado do entrevistador (revisões, remoções).
  ipcMain.handle('store:set', (_e, data) => {
    if (!data || !Array.isArray(data.interviews)) throw new Error('dados inválidos');
    store.save(app, data);
    return true;
  });

  // Entrevistado exporta a própria entrevista em um arquivo .json.
  ipcMain.handle('interview:export', async (event, interview) => {
    if (!store.validInterview(interview)) throw new Error('entrevista inválida');
    const win = BrowserWindow.fromWebContents(event.sender);
    const name = `entrevista_${interview.empresa}_${interview.codigo}_${interview.data}.json`;
    const res = await dialog.showSaveDialog(win, {
      title: 'Salvar respostas da entrevista',
      defaultPath: name,
      filters: [{ name: 'Entrevista (JSON)', extensions: ['json'] }],
    });
    if (res.canceled || !res.filePath) return { saved: false };
    fs.writeFileSync(res.filePath, JSON.stringify(interview, null, 2), 'utf-8');
    return { saved: true, path: res.filePath };
  });

  // Entrevistador exporta todos os dados para Excel.
  ipcMain.handle('excel:export', async (event, payload) => {
    const interviews = payload && payload.interviews;
    const pesos = (payload && payload.pesos) || {};
    if (!Array.isArray(interviews)) throw new Error('dados inválidos');
    const win = BrowserWindow.fromWebContents(event.sender);
    const res = await dialog.showSaveDialog(win, {
      title: 'Exportar planilha do entrevistador',
      defaultPath: `rota-esg-entrevistas_${new Date().toISOString().slice(0, 10)}.xlsx`,
      filters: [{ name: 'Excel', extensions: ['xlsx'] }],
    });
    if (res.canceled || !res.filePath) return { saved: false };
    // Só o peso é editável pelo entrevistador; o resto vem do seed.
    const seed = {
      ...SEED,
      questions: SEED.questions.map((q) => ({ ...q, weight: pesos[q.id] ?? q.weight })),
    };
    const wb = await buildWorkbook(seed, interviews);
    await wb.xlsx.writeFile(res.filePath);
    return { saved: true, path: res.filePath, respostas: Logic.registroRows(seed, interviews).length };
  });

  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
