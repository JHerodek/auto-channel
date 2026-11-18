// Teste de fumaça: regras da planilha e exportação Excel, sem abrir a janela do Electron.
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
const L = require('../src/shared/logic.js');
const seed = require('../src/shared/seed.json');
const { buildWorkbook } = require('../src/main/excel.js');

const gestor = L.PROFILES[0];
const controls = seed.areas.map((a, i) => ({
  area: a.name, indicador: a.indicator,
  situacao: i === 0 ? 'informal' : '', formato: '', onde: '', quem: '', freq: '', evidencia: '', obs: '',
}));
const interviews = [{
  id: 'teste-1', codigo: 'ENT01', empresa: 'EMP01', data: '2026-12-02', perfil: gestor,
  answers: { P1: 'Dono, 15 anos', D1: 'Cliente pediu emissões', C1: 'Abastecem em postos' },
  controls, review: { D1: { evidencia: 'sim', efeito: 'confirma', obs: 'Pedir cópia' } },
}];

// 1) Regras: respostas por pergunta e hipótese
const reg = L.registroRows(seed, interviews);
assert.equal(reg.length, 3, 'uma linha de Registro por resposta preenchida');
const dor = L.painel(seed, interviews).hipoteses.find((h) => h.hipotese === 'Dor existe');
assert.equal(dor.confirma, 1, 'D1 confirma "Dor existe"');
const P = L.painel(seed, interviews);
assert.equal(P.respostas, 3);
assert.equal(P.entrevistados, 1);
assert.equal(P.empresas, 1);
assert.equal(P.perguntasComResposta, '3 de 60');
assert.equal(P.evidenciaVista, 1);
const combustivel = P.areas.find((a) => a.area === 'Combustível');
assert.equal(combustivel.informal, 1);
assert.equal(combustivel['não levantado'], 0);

// 2) Planilha: abas e linhas
(async () => {
  const wb = await buildWorkbook(seed, interviews);
  assert.deepEqual(wb.worksheets.map((w) => w.name),
    ['Como usar', 'Perguntas', 'Registro', 'Inventário', 'Painel', 'Fica para depois']);
  assert.equal(wb.getWorksheet('Registro').getRow(5).getCell(5).value, 'P1');
  assert.equal(wb.getWorksheet('Inventário').getRow(5).getCell(4).value, 'informal');
  const out = path.join(process.env.SMOKE_OUT || os.tmpdir(), 'smoke-rota-esg.xlsx');
  await wb.xlsx.writeFile(out);
  console.log('OK: regras e planilha. Arquivo de teste:', out);
})().catch((e) => { console.error(e); process.exit(1); });
