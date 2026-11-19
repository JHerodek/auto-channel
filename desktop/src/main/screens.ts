// Telas estáticas da janela (carregamento e erro), como páginas `data:`: não dependem de
// nenhum arquivo extra no pacote. Nada é carregado de fora delas.

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const STYLE = `
  body { margin: 0; height: 100vh; display: grid; place-items: center; background: #181a1e;
         color: #e8eaed; font-family: system-ui, "Segoe UI", sans-serif; }
  main { max-width: 32rem; padding: 2rem; text-align: center; }
  h1 { font-size: 1.25rem; margin: 0 0 .75rem; }
  p { margin: 0 0 1.25rem; line-height: 1.5; color: #b8bcc4; }
  button { font: inherit; padding: .5rem 1rem; margin: 0 .25rem; border-radius: .375rem;
           border: 1px solid #5b6270; background: #262a31; color: inherit; cursor: pointer; }
  button:focus-visible { outline: 2px solid #8ab4f8; outline-offset: 2px; }
`;

function page(csp: string, body: string): string {
  const html = `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<title>Auto-Channel</title><style>${STYLE}</style></head><body>${body}</body></html>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

export function loadingScreenUrl(): string {
  return page(
    "default-src 'none'; style-src 'unsafe-inline'",
    `<main role="status"><h1>Iniciando o Auto-Channel…</h1><p>Isso leva alguns segundos.</p></main>`,
  );
}

export function errorScreenUrl(message: string): string {
  return page(
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'",
    `<main role="alert"><h1>Não foi possível iniciar o Auto-Channel</h1>
<p>${escapeHtml(message)}</p>
<button type="button" onclick="window.autochannel.openLogs()">Ver log</button>
<button type="button" onclick="window.autochannel.retryBackend()">Tentar de novo</button></main>`,
  );
}
