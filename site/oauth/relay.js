/*
 * Relay OAuth (F5-T03, ADR-013): repassa `code` e `state` da plataforma ao loopback do app.
 * Só para 127.0.0.1, porta de 1024 a 65535 e plataforma de uma lista fixa. Não guarda nem envia nada.
 */
(function () {
  "use strict";
  var ALLOWED = ["tiktok", "instagram", "facebook", "x"];

  function buildTarget(search, pathname) {
    var params = new URLSearchParams(search);
    var port = (params.get("state") || "").split(".")[0];
    var platform = pathname.split("/").filter(Boolean).pop();
    if (ALLOWED.indexOf(platform) === -1) return null;
    if (!/^\d{4,5}$/.test(port)) return null;
    var number = Number(port);
    if (number < 1024 || number > 65535) return null;
    return "http://127.0.0.1:" + port + "/api/v1/oauth/" + platform + "/callback?" + params.toString();
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { buildTarget: buildTarget, ALLOWED: ALLOWED };
  }
  if (typeof window !== "undefined" && typeof document !== "undefined" && !window.__RELAY_TEST__) {
    var target = buildTarget(window.location.search, window.location.pathname);
    if (target) {
      window.location.replace(target);
    } else {
      document.getElementById("erro").hidden = false;
    }
  }
})();
