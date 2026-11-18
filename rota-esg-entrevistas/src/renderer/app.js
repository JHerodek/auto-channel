/* Rota ESG · Entrevistas — renderer. Sem frameworks: uma tela por vez, renderizada com innerHTML. */
(function () {
  const L = window.Logic;
  const api = window.api;
  const DRAFT_KEY = 'rota-esg:rascunho';
  const N_AREAS = 15;

  const state = {
    seed: null,
    view: 'home',          // home | entrevistado | entrevistador
    iv: null,              // entrevista em preenchimento (entrevistado)
    store: { interviews: [], pesos: {} },
    tab: 'painel',
    filtroEmpresa: '',
    busca: '',
  };

  const $app = document.getElementById('app');
  const $top = document.getElementById('topActions');

  // ---------- utilidades ----------
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const hoje = () => new Date().toISOString().slice(0, 10);
  const uid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  const toast = (msg, kind) => {
    const el = document.getElementById('toast') || Object.assign(document.body.appendChild(document.createElement('div')), { id: 'toast' });
    el.className = 'notice' + (kind === 'erro' ? ' danger-text' : '');
    el.style.cssText = 'position:fixed;bottom:16px;left:16px;right:16px;max-width:520px;z-index:9;box-shadow:0 4px 14px #0003';
    el.textContent = msg;
    clearTimeout(toast.t);
    toast.t = setTimeout(() => el.remove(), 5000);
  };
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

  function readDraft() {
    try { return JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch { return null; }
  }
  function writeDraft() {
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify(state.iv)); } catch { /* rascunho é só conveniência */ }
  }
  const saveDraftLater = debounce(writeDraft, 400);

  function novaEntrevista() {
    return {
      id: uid(), codigo: '', empresa: '', data: hoje(), perfil: L.PROFILES[0],
      answers: {}, controls: emptyControls(), review: {}, criadoEm: new Date().toISOString(),
    };
  }
  function emptyControls() {
    return state.seed.areas.map((a) => ({
      area: a.name, indicador: a.indicator, situacao: '', formato: '', onde: '', quem: '', freq: '', evidencia: '', obs: '',
    }));
  }

  // ---------- topo ----------
  function setTop(html) { $top.innerHTML = html; }

  // ---------- início ----------
  function renderHome() {
    state.view = 'home';
    setTop('');
    $app.innerHTML = `
      <h1>Quem está usando?</h1>
      <p class="muted">Cada pessoa usa a sua opção. O entrevistado preenche e exporta um arquivo; o entrevistador importa esses arquivos e acompanha o painel.</p>
      <div class="choice">
        <button data-go="entrevistado"><strong>Entrevistado</strong>Responder ao roteiro, por tipo de entrevistado. Ao final, salvar o arquivo para o entrevistador.</button>
        <button data-go="entrevistador"><strong>Entrevistador</strong>Importar as respostas, acompanhar o painel, revisar o registro e exportar a planilha Excel.</button>
      </div>`;
  }

  // ---------- entrevistado ----------
  function renderEntrevistado() {
    state.view = 'entrevistado';
    if (!state.iv) state.iv = readDraft() || novaEntrevista();
    if (!state.iv.controls || state.iv.controls.length !== N_AREAS) state.iv.controls = emptyControls();
    setTop(`<button class="btn ghost" data-go="home">Início</button> <button class="btn ghost" data-act="nova">Nova entrevista</button>`);

    const iv = state.iv;
    const qs = L.questionsFor(state.seed, iv.perfil);
    const blocos = [];
    for (const q of qs) if (!blocos.includes(q.block)) blocos.push(q.block);

    const cabecalho = `
      <div class="card">
        <h2 style="margin-top:0">Identificação</h2>
        <div class="row">
          <div class="field"><label for="f-codigo">Código do entrevistado</label>
            <input type="text" id="f-codigo" data-head="codigo" value="${esc(iv.codigo)}" placeholder="ex.: ENT01" maxlength="20"></div>
          <div class="field"><label for="f-empresa">Empresa (código)</label>
            <select id="f-empresa" data-head="empresa"><option value="">Escolha…</option>${state.seed.companies.map((c) => `<option ${c === iv.empresa ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select></div>
          <div class="field"><label for="f-data">Data</label>
            <input type="date" id="f-data" data-head="data" value="${esc(iv.data)}"></div>
          <div class="field"><label for="f-perfil">Tipo de entrevistado</label>
            <select id="f-perfil" data-head="perfil">${L.PROFILES.map((p) => `<option ${p === iv.perfil ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select></div>
        </div>
        <p class="muted" style="margin:10px 0 0">Use códigos, nunca nomes. Não informe dados de trabalhadores, diagnósticos ou detalhes de acidentes.</p>
      </div>`;

    const perguntas = blocos.map((bloco) => {
      const itens = qs.filter((q) => q.block === bloco);
      const isControles = bloco === 'Controles';
      const corpo = itens.map((q) => {
        const k = Number(q.id.slice(1)) - 1; // C1 -> área 0
        const ctl = isControles ? renderControle(k) : '';
        return `
          <div class="q">
            <div><span class="qid">${esc(q.id)}</span>${esc(q.text)}</div>
            <textarea data-q="${esc(q.id)}" aria-label="Resposta ${esc(q.id)}" placeholder="Anote a resposta com as palavras do entrevistado">${esc(iv.answers[q.id] || '')}</textarea>
            ${ctl}
          </div>`;
      }).join('');
      return `<div class="card"><h2 style="margin-top:0">${esc(bloco)}</h2>${isControles ? '<p class="muted">Para cada área: marque a situação e, se existir, onde fica, em que formato e quem mantém.</p>' : ''}${corpo}</div>`;
    }).join('');

    $app.innerHTML = `
      <h1>Entrevista · ${esc(iv.perfil)}</h1>
      ${cabecalho}
      ${perguntas}
      <div class="card row" style="justify-content:space-between">
        <span class="muted" id="estado">Rascunho salvo automaticamente neste computador.</span>
        <button class="btn" data-act="exportar">Concluir e salvar arquivo para o entrevistador</button>
      </div>`;
  }

  function renderControle(k) {
    const iv = state.iv;
    const c = iv.controls[k];
    const area = state.seed.areas[k];
    const sit = L.SITUACOES.map((s) => `
      <label><input type="radio" name="sit-${k}" value="${esc(s)}" data-ctl="${k}" data-f="situacao" ${c.situacao === s ? 'checked' : ''}>${esc(s)}</label>`).join('');
    const campo = (f, label) => `
      <div class="field"><label>${label}</label><input type="text" data-ctl="${k}" data-f="${f}" value="${esc(c[f])}"></div>`;
    return `
      <div class="control">
        <div><b>${esc(area.name)}</b> <span class="muted">· indicador ${esc(area.indicator || '—')}</span></div>
        <div class="sit" role="radiogroup" aria-label="Situação: ${esc(area.name)}">${sit}</div>
        <div class="row">
          ${campo('formato', 'Formato (papel, planilha, sistema, XML)')}
          ${campo('onde', 'Onde fica')}
          ${campo('quem', 'Quem mantém')}
          ${campo('freq', 'Frequência de atualização')}
        </div>
        <div class="row" style="margin-top:8px">
          <div class="field" style="max-width:260px"><label>Evidência vista pelo entrevistador?</label>
            <select data-ctl="${k}" data-f="evidencia"><option value="">—</option>${L.SIM_NAO.map((v) => `<option ${c.evidencia === v ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
          <div class="field"><label>Observação</label><input type="text" data-ctl="${k}" data-f="obs" value="${esc(c.obs)}"></div>
        </div>
      </div>`;
  }

  function onEntrevistadoInput(e) {
    const t = e.target;
    const iv = state.iv;
    if (t.dataset.head) {
      iv[t.dataset.head] = t.value.trim();
      if (t.dataset.head === 'perfil') { renderEntrevistado(); return; }
    } else if (t.dataset.q) {
      iv.answers[t.dataset.q] = t.value;
    } else if (t.dataset.ctl !== undefined) {
      iv.controls[Number(t.dataset.ctl)][t.dataset.f] = t.value;
    } else return;
    saveDraftLater();
  }

  async function exportarEntrevista() {
    const iv = state.iv;
    if (!iv.codigo || !iv.empresa || !iv.perfil || !iv.data) {
      toast('Preencha código do entrevistado, empresa, data e tipo antes de salvar.', 'erro');
      return;
    }
    // Exporta só as respostas do tipo atual (se o tipo mudou no meio, sobra lixo de outro roteiro).
    const qids = new Set(L.questionsFor(state.seed, iv.perfil).map((q) => q.id));
    const answers = Object.fromEntries(Object.entries(iv.answers).filter(([k]) => qids.has(k)));
    const controls = iv.perfil === L.PROFILE_OF_CONTROLS ? iv.controls : [];
    try {
      writeDraft();
      const r = await api.exportInterview({ ...iv, answers, controls });
      if (r.saved) toast(`Arquivo salvo em: ${r.path}`);
    } catch (err) {
      toast('Não foi possível salvar: ' + err.message, 'erro');
    }
  }

  // ---------- entrevistador ----------
  async function renderEntrevistador() {
    state.view = 'entrevistador';
    setTop(`
      <button class="btn ghost" data-go="home">Início</button>
      <button class="btn ghost" data-act="importar">Importar respostas (.json)</button>
      <button class="btn" data-act="excel">Exportar Excel</button>`);
    const tabs = [['painel', 'Painel'], ['registro', 'Registro'], ['inventario', 'Inventário'], ['perguntas', 'Perguntas'], ['depois', 'Fica para depois']];
    $app.innerHTML = `
      <h1>Painel do entrevistador</h1>
      <div class="tabs" role="tablist">${tabs.map(([k, n]) => `<button role="tab" data-tab="${k}" aria-selected="${state.tab === k}">${n}</button>`).join('')}</div>
      <div id="tab"></div>`;
    renderTab();
  }

  function renderTab() {
    const el = document.getElementById('tab');
    if (!el) return;
    const ivs = state.store.interviews;
    if (state.tab === 'painel') el.innerHTML = htmlPainel(ivs);
    if (state.tab === 'registro') el.innerHTML = htmlRegistro(ivs);
    if (state.tab === 'inventario') el.innerHTML = htmlInventario(ivs);
    if (state.tab === 'perguntas') el.innerHTML = htmlPerguntas(ivs);
    if (state.tab === 'depois') el.innerHTML = htmlDepois();
    document.querySelectorAll('[data-tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.tab === state.tab)));
  }

  function htmlPainel(ivs) {
    const P = L.painel(state.seed, ivs);
    if (!ivs.length) {
      return `<div class="notice">Ainda não há entrevistas. Peça aos entrevistados o arquivo .json e use “Importar respostas”.</div>`;
    }
    const kpi = (n, t) => `<div class="kpi"><b>${esc(n)}</b>${esc(t)}</div>`;
    const hip = P.hipoteses.map((h) => {
      const tot = h.confirma + h.contradiz + h.neutro || 1;
      const pc = (v) => (100 * v / tot).toFixed(1) + '%';
      return `<tr><td>${esc(h.hipotese)}</td><td>${h.confirma}</td><td>${h.contradiz}</td><td>${h.neutro}</td>
        <td class="wrap"><div class="bar"><i class="b-ok" style="width:${pc(h.confirma)}"></i><i class="b-bad" style="width:${pc(h.contradiz)}"></i><i class="b-nt" style="width:${pc(h.neutro)}"></i></div></td></tr>`;
    }).join('');
    const areas = P.areas.map((a) => `<tr><td>${esc(a.area)}</td>
      <td>${a['não tem']}</td><td>${a.informal}</td><td>${a.organizado}</td><td>${a.integrado}</td><td>${a['não levantado']}</td></tr>`).join('');
    const lista = ivs.map((iv) => `<tr><td>${esc(iv.data)}</td><td>${esc(iv.codigo)}</td><td>${esc(iv.empresa)}</td><td>${esc(iv.perfil)}</td>
      <td><button class="btn ghost danger-text" data-act="remover" data-id="${esc(iv.id)}">Remover</button></td></tr>`).join('');
    return `
      <div class="kpis">
        ${kpi(P.respostas, 'respostas registradas')}
        ${kpi(P.entrevistados, 'entrevistados')}
        ${kpi(P.empresas, 'empresas')}
        ${kpi(P.perguntasComResposta, 'perguntas com resposta')}
        ${kpi(P.evidenciaVista, 'respostas com evidência vista')}
      </div>
      <h2>Hipóteses</h2>
      <div class="table-wrap"><table><thead><tr><th>Hipótese</th><th>Confirma</th><th>Contradiz</th><th>Neutro</th><th>Distribuição</th></tr></thead><tbody>${hip}</tbody></table></div>
      <h2>Controles por área (gestores)</h2>
      <div class="table-wrap"><table><thead><tr><th>Área de controle</th><th>Não tem</th><th>Informal</th><th>Organizado</th><th>Integrado</th><th>Não levantado</th></tr></thead><tbody>${areas}</tbody></table></div>
      <h2>Entrevistas importadas</h2>
      <div class="table-wrap"><table><thead><tr><th>Data</th><th>Entrevistado</th><th>Empresa</th><th>Tipo</th><th></th></tr></thead><tbody>${lista}</tbody></table></div>`;
  }

  function htmlRegistro(ivs) {
    const todas = L.registroRows(state.seed, ivs);
    const empresas = [...new Set(state.seed.companies.concat(ivs.map((i) => i.empresa)))].filter(Boolean).sort();
    const f = state.filtroEmpresa;
    const busca = state.busca.toLowerCase();
    const rows = todas.filter((r) => (!f || r.empresa === f) && (!busca || (r.resposta + r.pergunta + r.entrevistado).toLowerCase().includes(busca)));
    const ivIdx = new Map(ivs.map((i) => [i.id, i]));
    const linhas = rows.map((r) => {
      const rv = (ivIdx.get(r.interviewId).review || {})[r.qid] || {};
      return `<tr>
        <td>${esc(r.data)}</td><td>${esc(r.entrevistado)}</td><td>${esc(r.empresa)}</td>
        <td><span class="qid">${esc(r.qid)}</span></td>
        <td class="wrap">${esc(r.pergunta)}</td>
        <td>${esc(r.hipotese)}</td>
        <td class="wrap">${esc(r.resposta)}</td>
        <td><select data-rev="${esc(r.interviewId)}" data-qid="${esc(r.qid)}" data-campo="evidencia"><option value="">—</option>${L.SIM_NAO.map((v) => `<option ${rv.evidencia === v ? 'selected' : ''}>${v}</option>`).join('')}</select></td>
        <td><select data-rev="${esc(r.interviewId)}" data-qid="${esc(r.qid)}" data-campo="efeito"><option value="">—</option>${L.EFEITOS.map((v) => `<option ${rv.efeito === v ? 'selected' : ''}>${v}</option>`).join('')}</select></td>
        <td class="wrap"><textarea data-rev="${esc(r.interviewId)}" data-qid="${esc(r.qid)}" data-campo="obs">${esc(rv.obs || '')}</textarea></td>
      </tr>`;
    }).join('');
    return `
      <div class="row" style="margin-bottom:10px">
        <div class="field" style="max-width:240px"><label for="flt-emp">Empresa</label>
          <select id="flt-emp" data-filtro="empresa"><option value="">Todas</option>${empresas.map((e) => `<option ${e === f ? 'selected' : ''}>${esc(e)}</option>`).join('')}</select></div>
        <div class="field"><label for="flt-busca">Buscar na resposta ou pergunta</label><input type="text" id="flt-busca" data-filtro="busca" value="${esc(state.busca)}"></div>
        <span class="muted">${rows.length} de ${todas.length} respostas</span>
      </div>
      <p class="muted">Você classifica aqui: se a evidência foi vista, se a resposta confirma ou contradiz a hipótese, e a observação. Preencha uma vez por resposta.</p>
      ${todas.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Data</th><th>Entrevistado</th><th>Empresa</th><th>Nº</th><th>Pergunta</th><th>Hipótese</th><th>Resposta resumida</th><th>Evidência vista?</th><th>Efeito na hipótese</th><th>Observação ou ação</th></tr></thead>
        <tbody>${linhas}</tbody></table></div>` : '<div class="notice">Nenhuma resposta importada ainda.</div>'}`;
  }

  function htmlInventario(ivs) {
    const inv = L.inventarioRows(ivs);
    if (!inv.length) return `<div class="notice">Nenhum inventário de controles ainda. Ele vem das entrevistas de gestores.</div>`;
    return `<div class="table-wrap"><table><thead><tr><th>Empresa</th><th>Área de controle</th><th>Indicador</th><th>Situação</th><th>Formato</th><th>Onde fica</th><th>Quem mantém</th><th>Frequência</th><th>Evidência vista?</th><th>Observações</th></tr></thead><tbody>
      ${inv.map((c) => `<tr><td>${esc(c.empresa)}</td><td>${esc(c.area)}</td><td>${esc(c.indicador)}</td><td>${esc(c.situacao) || '<span class="muted">—</span>'}</td>
      <td>${esc(c.formato)}</td><td>${esc(c.onde)}</td><td>${esc(c.quem)}</td><td>${esc(c.freq)}</td><td>${esc(c.evidencia)}</td><td>${esc(c.obs)}</td></tr>`).join('')}
      </tbody></table></div>`;
  }

  function htmlPerguntas(ivs) {
    const st = L.perguntasStatus(state.seed, ivs);
    return `<p class="muted">Só o peso (1 a 3) pode ser ajustado; ele entra na planilha exportada.</p>
      <div class="table-wrap"><table><thead><tr><th>Nº</th><th>Para quem</th><th>Bloco</th><th>Pergunta</th><th>Hipótese</th><th>Peso</th><th>Respostas</th><th>Situação</th></tr></thead><tbody>
      ${st.map((q) => {
        const peso = state.store.pesos[q.id] ?? q.weight;
        return `<tr><td><span class="qid">${esc(q.id)}</span></td><td>${esc(q.profile)}</td><td>${esc(q.block)}</td><td class="wrap">${esc(q.text)}</td><td>${esc(q.hypothesis)}</td>
        <td><select data-peso="${esc(q.id)}">${[1, 2, 3].map((n) => `<option ${Number(peso) === n ? 'selected' : ''}>${n}</option>`).join('')}</select></td>
        <td>${q.respostas}</td><td>${q.respostas ? '<span class="pill ok">respondida</span>' : '<span class="pill none">sem resposta</span>'}</td></tr>`;
      }).join('')}
      </tbody></table></div>`;
  }

  function htmlDepois() {
    return `<div class="table-wrap"><table><thead><tr><th>Tema</th><th>Quando</th><th>Com quem</th></tr></thead><tbody>
      ${state.seed.later.map((l) => `<tr><td class="wrap">${esc(l.theme)}</td><td>${esc(l.when)}</td><td>${esc(l.who)}</td></tr>`).join('')}
      </tbody></table></div>`;
  }

  async function persistStore() {
    try { await api.setStore(state.store); } catch (err) { toast('Falha ao gravar: ' + err.message, 'erro'); }
  }

  async function importar() {
    try {
      const r = await api.importInterviews();
      if (r.store) state.store = r.store;
      if (r.imported) toast(`${r.imported} entrevista(s) importada(s).` + (r.rejected.length ? ` Ignorados: ${r.rejected.join(', ')}` : ''));
      else if (r.rejected.length) toast('Arquivo(s) inválido(s): ' + r.rejected.join(', '), 'erro');
      renderEntrevistador();
    } catch (err) { toast('Falha ao importar: ' + err.message, 'erro'); }
  }

  async function exportarExcel() {
    try {
      const r = await api.exportExcel({ interviews: state.store.interviews, pesos: state.store.pesos });
      if (r.saved) toast(`Planilha salva em: ${r.path} (${r.respostas} respostas)`);
    } catch (err) { toast('Falha ao exportar: ' + err.message, 'erro'); }
  }

  // ---------- eventos ----------
  document.addEventListener('click', async (e) => {
    const go = e.target.closest('[data-go]');
    if (go) {
      const v = go.dataset.go;
      if (v === 'home') renderHome();
      if (v === 'entrevistado') renderEntrevistado();
      if (v === 'entrevistador') { state.store = await api.getStore(); state.store.pesos ||= {}; renderEntrevistador(); }
      return;
    }
    const tab = e.target.closest('[data-tab]');
    if (tab) { state.tab = tab.dataset.tab; renderTab(); return; }
    const act = e.target.closest('[data-act]');
    if (!act) return;
    const a = act.dataset.act;
    if (a === 'nova') {
      if (!confirm('Começar uma nova entrevista? O rascunho atual será apagado.')) return;
      state.iv = novaEntrevista();
      writeDraft();
      renderEntrevistado();
    }
    if (a === 'exportar') exportarEntrevista();
    if (a === 'importar') importar();
    if (a === 'excel') exportarExcel();
    if (a === 'remover') {
      if (!confirm('Remover esta entrevista e a revisão feita no painel?')) return;
      state.store.interviews = state.store.interviews.filter((i) => i.id !== act.dataset.id);
      await persistStore();
      renderEntrevistador();
    }
  });

  document.addEventListener('input', (e) => {
    if (state.view === 'entrevistado') onEntrevistadoInput(e);
    if (e.target.dataset.filtro === 'busca') {
      state.busca = e.target.value;
      renderTab();
      // A aba é redesenhada; devolve o foco ao campo para a pessoa continuar digitando.
      const busca = document.getElementById('flt-busca');
      if (busca) { busca.focus(); busca.setSelectionRange(busca.value.length, busca.value.length); }
    }
  });

  document.addEventListener('change', async (e) => {
    const t = e.target;
    if (state.view === 'entrevistado') {
      if (t.dataset.ctl !== undefined || t.dataset.head) onEntrevistadoInput(e);
      return;
    }
    if (t.dataset.filtro === 'empresa') { state.filtroEmpresa = t.value; renderTab(); return; }
    if (t.dataset.peso) {
      state.store.pesos[t.dataset.peso] = Number(t.value);
      await persistStore();
      return;
    }
    if (t.dataset.rev) {
      const iv = state.store.interviews.find((i) => i.id === t.dataset.rev);
      if (!iv) return;
      iv.review ||= {};
      iv.review[t.dataset.qid] ||= {};
      iv.review[t.dataset.qid][t.dataset.campo] = t.value;
      await persistStore();
    }
  });

  // ---------- início ----------
  (async function init() {
    try {
      state.seed = await api.getSeed();
    } catch (err) {
      $app.innerHTML = `<div class="notice danger-text">Não foi possível carregar o roteiro: ${esc(err.message)}</div>`;
      return;
    }
    renderHome();
  })();
})();
