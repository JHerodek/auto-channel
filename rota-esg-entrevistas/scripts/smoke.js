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

  // 3) Regressão: mais de 300 respostas e 75 controles não podem ficar fora das fórmulas.
  const qsGestor = L.questionsFor(seed, gestor);
  const muitas = Array.from({ length: 8 }, (_, n) => ({
    id: `g${n}`, codigo: `ENT${n}`, empresa: `EMP0${(n % 5) + 1}`, data: '2026-12-02', perfil: gestor,
    answers: Object.fromEntries(qsGestor.map((q) => [q.id, 'resposta'])),
    controls: seed.areas.map((a) => ({ area: a.name, indicador: a.indicator, situacao: 'organizado' })),
    review: {},
  }));
  const regMuitas = L.registroRows(seed, muitas);
  assert.equal(regMuitas.length, 8 * qsGestor.length);
  assert.ok(regMuitas.length > 300, 'o caso de teste precisa passar de 300 respostas');
  const wb2 = await buildWorkbook(seed, muitas);
  const lastReg = 4 + regMuitas.length;
  const lastInv = 4 + L.inventarioRows(muitas).length;
  const rangeEnd = (f, col, sheet) => Number(new RegExp(`${sheet}!\\$${col}\\$5:\\$${col}\\$(\\d+)`).exec(f)[1]);
  const pa2 = wb2.getWorksheet('Painel');
  assert.ok(rangeEnd(pa2.getCell('B5').value.formula, 'E', 'Registro') >= lastReg, 'KPI cobre todo o Registro');
  assert.ok(rangeEnd(pa2.getCell('B13').value.formula, 'G', 'Registro') >= lastReg, 'hipóteses cobrem todo o Registro');
  assert.ok(rangeEnd(pa2.getCell('B24').value.formula, 'B', 'Inventário') >= lastInv, 'áreas cobrem todo o Inventário');
  const pe2 = wb2.getWorksheet('Perguntas');
  assert.ok(rangeEnd(pe2.getCell('I5').value.formula, 'E', 'Registro') >= lastReg, 'Perguntas cobre todo o Registro');

  // 4) Importação rejeita arquivos com estrutura errada.
  const { validInterview } = require('../src/main/store.js');
  const base = { id: 'a', codigo: 'ENT01', empresa: 'EMP01', perfil: gestor, answers: {} };
  assert.ok(validInterview(base));
  assert.ok(!validInterview({ ...base, controls: 'x' }), 'controls precisa ser lista');
  assert.ok(!validInterview({ ...base, review: [] }), 'review precisa ser objeto');
  assert.ok(!validInterview({ ...base, answers: [] }), 'answers precisa ser objeto');
  console.log('OK: regras e planilha. Arquivo de teste:', out);
})().catch((e) => { console.error(e); process.exit(1); });
