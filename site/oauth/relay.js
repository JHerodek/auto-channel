// Relay OAuth (ADR-013): repassa `code` e `state` ao loopback do app, sem guardar nada.
// Só dois destinos são possíveis: a lista fixa de plataformas e 127.0.0.1 na porta do `state`.
(function () {
  "use strict";

  const ALLOWED = ["tiktok", "instagram", "facebook", "x"];

  // Devolve a URL do loopback, ou null quando a entrada não é válida.
  function relayTarget(pathname, search) {
    const params = new URLSearchParams(search);
    const port = (params.get("state") || "").split(".")[0];
    const platform = pathname.split("/").filter(Boolean).pop();
    if (!ALLOWED.includes(platform)) return null;
    if (!/^\d{4,5}$/.test(port)) return null;
    const number = Number(port);
    if (number < 1024 || number > 65535) return null;
    return `http://127.0.0.1:${number}/api/v1/oauth/${platform}/callback?${params.toString()}`;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { relayTarget, ALLOWED };
    return;
  }

  const target = relayTarget(window.location.pathname, window.location.search);
  if (target) {
    window.location.replace(target);
  } else {
    const error = document.getElementById("erro");
    if (error) error.hidden = false;
  }
})();
