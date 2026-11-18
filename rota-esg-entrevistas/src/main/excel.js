// Gera a planilha do entrevistador com as mesmas abas e colunas da planilha original.
// Painel e as colunas de status usam fórmulas, então a planilha continua viva depois de aberta.
const ExcelJS = require('exceljs');
const Logic = require('../shared/logic.js');

const HEADER_FILL = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FF1F3A5F' } };
const HEADER_FONT = { bold: true, color: { argb: 'FFFFFFFF' } };

function header(ws, row, labels) {
  const r = ws.getRow(row);
  labels.forEach((l, i) => {
    const c = r.getCell(i + 1);
    c.value = l;
    c.fill = HEADER_FILL;
    c.font = HEADER_FONT;
    c.alignment = { wrapText: true, vertical: 'middle' };
  });
  r.height = 32;
}

function widths(ws, list) {
  list.forEach((w, i) => { ws.getColumn(i + 1).width = w; });
}

async function buildWorkbook(seed, interviews) {
  const wb = new ExcelJS.Workbook();
  wb.created = new Date();
  // Excel recalcula todas as fórmulas ao abrir, sem depender do valor em cache.
  wb.calcProperties = { fullCalcOnLoad: true };

  // Última linha dos intervalos das fórmulas: no mínimo o tamanho da planilha original
  // (300 respostas, 75 controles), com folga para o entrevistador incluir linhas no Excel.
  const reg = Logic.registroRows(seed, interviews);
  const inv = Logic.inventarioRows(interviews);
  const R = Math.max(304, 4 + reg.length + 50);
  const I = Math.max(79, 4 + inv.length + 15);
  const Q = 4 + seed.questions.length;

  // --- Como usar
  const cu = wb.addWorksheet('Como usar');
  cu.getColumn(1).width = 22; cu.getColumn(2).width = 100;
  cu.getCell('A1').value = 'PERGUNTAS DE ENTREVISTA';
  cu.getCell('A1').font = { bold: true, size: 14 };
  cu.getCell('A2').value = 'Rota ESG do Transportador · exportado em ' + new Date().toLocaleString('pt-BR');
  const notas = [
    ['PARA QUE SERVE', 'Registrar as entrevistas. Gerado pelo app; os dados vêm das respostas dos entrevistados.'],
    ['REGISTRO', 'Uma linha por resposta. Efeito na hipótese e evidência vista são definidos pelo entrevistador no app.'],
    ['INVENTÁRIO', 'Uma linha por empresa e área de controle, preenchida pelo gestor na entrevista.'],
    ['PAINEL', 'Totais calculados por fórmula a partir do Registro e do Inventário.'],
    ['FICA PARA DEPOIS', 'Temas que dependem do resultado das entrevistas.'],
    ['CUIDADO', 'Não registre nomes de trabalhadores, diagnósticos, detalhes de acidentes nem dados de CAT.'],
  ];
  notas.forEach((n, i) => {
    cu.getCell(4 + i, 1).value = n[0];
    cu.getCell(4 + i, 1).font = { bold: true };
    cu.getCell(4 + i, 2).value = n[1];
    cu.getCell(4 + i, 2).alignment = { wrapText: true };
  });

  // --- Perguntas (status por fórmula)
  const pe = wb.addWorksheet('Perguntas');
  pe.getCell('A1').value = 'LISTA DE PERGUNTAS';
  pe.getCell('A1').font = { bold: true, size: 14 };
  header(pe, 4, ['Nº', 'PARA QUEM', 'BLOCO', 'PERGUNTA', 'O QUE QUEREMOS SABER', 'HIPÓTESE', 'INDICADOR CANDIDATO', 'PESO (1 A 3)', 'RESPOSTAS', 'SITUAÇÃO']);
  seed.questions.forEach((q, i) => {
    const r = 5 + i;
    pe.getCell(r, 1).value = q.id;
    pe.getCell(r, 2).value = q.profile;
    pe.getCell(r, 3).value = q.block;
    pe.getCell(r, 4).value = q.text;
    pe.getCell(r, 5).value = q.purpose;
    pe.getCell(r, 6).value = q.hypothesis;
    pe.getCell(r, 7).value = q.indicator;
    pe.getCell(r, 8).value = q.weight;
    pe.getCell(r, 9).value = { formula: `COUNTIF(Registro!$E$5:$E$${R},A${r})`, result: 0 };
    pe.getCell(r, 10).value = { formula: `IF(I${r}=0,"sem resposta","respondida")`, result: 'sem resposta' };
    for (const c of [4, 5]) pe.getCell(r, c).alignment = { wrapText: true, vertical: 'top' };
  });
  widths(pe, [7, 30, 20, 60, 36, 26, 18, 12, 12, 14]);
  pe.views = [{ state: 'frozen', ySplit: 4 }];

  // --- Registro
  const re = wb.addWorksheet('Registro');
  re.getCell('A1').value = 'REGISTRO DAS RESPOSTAS';
  re.getCell('A1').font = { bold: true, size: 14 };
  header(re, 4, ['DATA', 'ENTREVISTADO', 'PERFIL', 'EMPRESA', 'Nº DA PERGUNTA', 'PERGUNTA', 'HIPÓTESE', 'RESPOSTA RESUMIDA', 'EVIDÊNCIA VISTA?', 'EFEITO NA HIPÓTESE', 'OBSERVAÇÃO OU AÇÃO']);
  reg.forEach((r, i) => {
    const row = re.getRow(5 + i);
    [r.data, r.entrevistado, r.perfil, r.empresa, r.qid, r.pergunta, r.hipotese, r.resposta, r.evidencia, r.efeito, r.obs]
      .forEach((v, j) => { row.getCell(j + 1).value = v || null; });
    row.getCell(8).alignment = { wrapText: true, vertical: 'top' };
    row.getCell(6).alignment = { wrapText: true, vertical: 'top' };
  });
  re.dataValidations.add(`I5:I${R}`, { type: 'list', allowBlank: true, formulae: ['"sim,não"'] });
  re.dataValidations.add(`J5:J${R}`, { type: 'list', allowBlank: true, formulae: ['"confirma,contradiz,neutro"'] });
  widths(re, [12, 14, 30, 11, 10, 50, 24, 60, 12, 16, 40]);
  re.views = [{ state: 'frozen', ySplit: 4 }];

  // --- Inventário
  const iv = wb.addWorksheet('Inventário');
  iv.getCell('A1').value = 'INVENTÁRIO DE CONTROLES';
  iv.getCell('A1').font = { bold: true, size: 14 };
  header(iv, 4, ['EMPRESA', 'ÁREA DE CONTROLE', 'INDICADOR CANDIDATO', 'SITUAÇÃO', 'FORMATO', 'ONDE FICA', 'QUEM MANTÉM', 'FREQUÊNCIA', 'EVIDÊNCIA VISTA?', 'OBSERVAÇÕES']);
  inv.forEach((c, i) => {
    const row = iv.getRow(5 + i);
    [c.empresa, c.area, c.indicador, c.situacao, c.formato, c.onde, c.quem, c.freq, c.evidencia, c.obs]
      .forEach((v, j) => { row.getCell(j + 1).value = v || null; });
  });
  iv.dataValidations.add(`D5:D${I}`, { type: 'list', allowBlank: true, formulae: ['"não tem,informal,organizado,integrado"'] });
  iv.dataValidations.add(`I5:I${I}`, { type: 'list', allowBlank: true, formulae: ['"sim,não"'] });
  widths(iv, [11, 28, 18, 14, 18, 22, 20, 16, 14, 40]);
  iv.views = [{ state: 'frozen', ySplit: 4 }];

  // --- Painel (mesmas fórmulas da planilha original)
  const pa = wb.addWorksheet('Painel', { views: [{ showGridLines: false }] });
  const P = Logic.painel(seed, interviews);
  pa.getCell('A1').value = 'PAINEL DA RODADA';
  pa.getCell('A1').font = { bold: true, size: 14 };
  const kpi = [
    ['RESPOSTAS REGISTRADAS', `=COUNTIF(Registro!$E$5:$E$${R},"?*")`, P.respostas],
    ['ENTREVISTADOS', `=SUMPRODUCT((Registro!$B$5:$B$${R}<>"")/COUNTIF(Registro!$B$5:$B$${R},Registro!$B$5:$B$${R}&""))`, P.entrevistados],
    ['EMPRESAS', `=SUMPRODUCT((Registro!$D$5:$D$${R}<>"")/COUNTIF(Registro!$D$5:$D$${R},Registro!$D$5:$D$${R}&""))`, P.empresas],
    ['PERGUNTAS COM RESPOSTA', `=COUNTIF(Perguntas!$I$5:$I$${Q},">0")&" de "&COUNTA(Perguntas!$A$5:$A$${Q})`, P.perguntasComResposta],
    ['RESPOSTAS COM EVIDÊNCIA VISTA', `=COUNTIF(Registro!$I$5:$I$${R},"sim")`, P.evidenciaVista],
  ];
  kpi.forEach((k, i) => {
    pa.getCell(5 + i, 1).value = k[0];
    pa.getCell(5 + i, 2).value = { formula: k[1].slice(1), result: k[2] };
    pa.getCell(5 + i, 1).font = { bold: true };
  });
  header(pa, 12, ['HIPÓTESE', 'CONFIRMA', 'CONTRADIZ', 'NEUTRO', 'TOTAL']);
  P.hipoteses.forEach((h, i) => {
    const r = 13 + i;
    pa.getCell(r, 1).value = h.hipotese;
    const f = (efeito) => `COUNTIFS(Registro!$G$5:$G$${R},$A${r},Registro!$J$5:$J$${R},"${efeito}")`;
    pa.getCell(r, 2).value = { formula: f('confirma'), result: h.confirma };
    pa.getCell(r, 3).value = { formula: f('contradiz'), result: h.contradiz };
    pa.getCell(r, 4).value = { formula: f('neutro'), result: h.neutro };
    pa.getCell(r, 5).value = { formula: `SUM(B${r}:D${r})`, result: h.confirma + h.contradiz + h.neutro };
  });
  header(pa, 23, ['ÁREA DE CONTROLE', 'NÃO TEM', 'INFORMAL', 'ORGANIZADO', 'INTEGRADO', 'NÃO LEVANTADO']);
  P.areas.forEach((a, i) => {
    const r = 24 + i;
    pa.getCell(r, 1).value = a.area;
    const cnt = (s) => `COUNTIFS(Inventário!$B$5:$B$${I},$A${r},Inventário!$D$5:$D$${I},"${s}")`;
    pa.getCell(r, 2).value = { formula: cnt('não tem'), result: a['não tem'] };
    pa.getCell(r, 3).value = { formula: cnt('informal'), result: a.informal };
    pa.getCell(r, 4).value = { formula: cnt('organizado'), result: a.organizado };
    pa.getCell(r, 5).value = { formula: cnt('integrado'), result: a.integrado };
    pa.getCell(r, 6).value = { formula: `COUNTIF(Inventário!$B$5:$B$${I},$A${r})-SUM(B${r}:E${r})`, result: a['não levantado'] };
  });
  widths(pa, [34, 16, 16, 16, 16, 18]);

  // --- Fica para depois
  const fd = wb.addWorksheet('Fica para depois');
  fd.getCell('A1').value = 'FICA PARA DEPOIS';
  fd.getCell('A1').font = { bold: true, size: 14 };
  header(fd, 4, ['TEMA', 'QUANDO', 'COM QUEM']);
  seed.later.forEach((l, i) => {
    fd.getCell(5 + i, 1).value = l.theme;
    fd.getCell(5 + i, 2).value = l.when;
    fd.getCell(5 + i, 3).value = l.who;
    fd.getCell(5 + i, 1).alignment = { wrapText: true, vertical: 'top' };
  });
  widths(fd, [70, 40, 36]);

  return wb;
}

module.exports = { buildWorkbook };
