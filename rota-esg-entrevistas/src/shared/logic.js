// Regras compartilhadas entre o renderer e o processo principal (exportação Excel).
(function (root) {
  const PROFILES = [
    'Gestor ou administrativo de transportadora',
    'Técnico do Despoluir ou da federação',
    'Especialista (emissões, SST ou ESG)',
  ];
  const SITUACOES = ['não tem', 'informal', 'organizado', 'integrado'];
  const EFEITOS = ['confirma', 'contradiz', 'neutro'];
  const SIM_NAO = ['sim', 'não'];
  const PROFILE_OF_CONTROLS = PROFILES[0];

  // Respostas que contam para o Painel: qualquer texto não vazio.
  function answered(text) {
    return typeof text === 'string' && text.trim() !== '';
  }

  function questionsFor(seed, profile) {
    return seed.questions.filter((q) => q.profile === profile);
  }

  // Uma linha do Registro por resposta preenchida.
  function registroRows(seed, interviews) {
    const rows = [];
    for (const iv of interviews) {
      for (const q of questionsFor(seed, iv.perfil)) {
        const texto = iv.answers && iv.answers[q.id];
        if (!answered(texto)) continue;
        const rv = (iv.review && iv.review[q.id]) || {};
        rows.push({
          interviewId: iv.id,
          data: iv.data,
          entrevistado: iv.codigo,
          perfil: iv.perfil,
          empresa: iv.empresa,
          qid: q.id,
          pergunta: q.text,
          hipotese: q.hypothesis,
          resposta: texto.trim(),
          evidencia: rv.evidencia || '',
          efeito: rv.efeito || '',
          obs: rv.obs || '',
        });
      }
    }
    return rows;
  }

  // Uma linha do Inventário por empresa e área, só para entrevistas de gestor.
  function inventarioRows(interviews) {
    const rows = [];
    for (const iv of interviews) {
      if (iv.perfil !== PROFILE_OF_CONTROLS) continue;
      for (const c of iv.controls || []) {
        rows.push({ interviewId: iv.id, empresa: iv.empresa, ...c });
      }
    }
    return rows;
  }

  function countBy(list, fn) {
    const m = new Map();
    for (const x of list) {
      const k = fn(x);
      if (k) m.set(k, (m.get(k) || 0) + 1);
    }
    return m;
  }

  // Painel: mesmos números da aba Painel da planilha.
  function painel(seed, interviews) {
    const reg = registroRows(seed, interviews);
    const inv = inventarioRows(interviews);
    const qs = seed.questions;
    const perguntasComResposta = qs.filter((q) => reg.some((r) => r.qid === q.id)).length;
    const hipoteses = seed.hypotheses.map((h) => {
      const linhas = reg.filter((r) => r.hipotese === h);
      return {
        hipotese: h,
        confirma: linhas.filter((r) => r.efeito === 'confirma').length,
        contradiz: linhas.filter((r) => r.efeito === 'contradiz').length,
        neutro: linhas.filter((r) => r.efeito === 'neutro').length,
      };
    });
    const areas = seed.areas.map((a) => {
      const linhas = inv.filter((r) => r.area === a.name);
      const cont = (s) => linhas.filter((r) => r.situacao === s).length;
      const nao = cont('não tem'), informal = cont('informal'),
        organizado = cont('organizado'), integrado = cont('integrado');
      return {
        area: a.name,
        'não tem': nao, informal, organizado, integrado,
        'não levantado': linhas.length - nao - informal - organizado - integrado,
      };
    });
    return {
      respostas: reg.length,
      entrevistados: new Set(interviews.map((i) => i.codigo)).size,
      empresas: new Set(interviews.map((i) => i.empresa)).size,
      perguntasComResposta: `${perguntasComResposta} de ${qs.length}`,
      evidenciaVista: reg.filter((r) => r.evidencia === 'sim').length,
      hipoteses,
      areas,
    };
  }

  function perguntasStatus(seed, interviews) {
    const reg = registroRows(seed, interviews);
    return seed.questions.map((q) => ({
      ...q,
      respostas: reg.filter((r) => r.qid === q.id).length,
    }));
  }

  const api = {
    PROFILES, SITUACOES, EFEITOS, SIM_NAO, PROFILE_OF_CONTROLS,
    answered, questionsFor, registroRows, inventarioRows, painel, perguntasStatus,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Logic = api;
})(typeof window !== 'undefined' ? window : globalThis);
