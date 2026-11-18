// Armazena as entrevistas importadas pelo entrevistador em um JSON na pasta de dados do app.
const fs = require('node:fs');
const path = require('node:path');

function storePath(app) {
  return path.join(app.getPath('userData'), 'entrevistas.json');
}

function load(app) {
  try {
    const data = JSON.parse(fs.readFileSync(storePath(app), 'utf-8'));
    return {
      interviews: Array.isArray(data.interviews) ? data.interviews : [],
      pesos: data.pesos && typeof data.pesos === 'object' ? data.pesos : {},
    };
  } catch {
    return { interviews: [], pesos: {} };
  }
}

function save(app, store) {
  const file = storePath(app);
  const tmp = file + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(store, null, 2), 'utf-8');
  fs.renameSync(tmp, file); // troca atômica: não corrompe o arquivo se o app fechar no meio
}

// Valida o formato mínimo de uma entrevista exportada pelo entrevistado.
function validInterview(obj) {
  return (
    obj && typeof obj === 'object' &&
    typeof obj.id === 'string' && obj.id.length > 0 &&
    typeof obj.codigo === 'string' &&
    typeof obj.empresa === 'string' &&
    typeof obj.perfil === 'string' &&
    obj.answers && typeof obj.answers === 'object' && !Array.isArray(obj.answers) &&
    (obj.controls === undefined || Array.isArray(obj.controls)) &&
    (obj.review === undefined || (obj.review && typeof obj.review === 'object' && !Array.isArray(obj.review)))
  );
}

module.exports = { load, save, validInterview };
