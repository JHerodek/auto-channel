// Regra única de "é a própria janela do app?", usada pelo IPC e pela navegação.
// `appUrl` é a URL carregada na janela principal.
// Origem opaca (data:, file:, about:) só é confiável se for exatamente a URL da janela.
export function isAppUrl(candidate: string, appUrl: string): boolean {
  try {
    const target = new URL(candidate);
    const app = new URL(appUrl);
    if (target.origin === "null") {
      return candidate === appUrl;
    }
    return target.origin === app.origin;
  } catch {
    return false;
  }
}

export function assertTrustedSender(senderUrl: string, appUrl: string): void {
  if (senderUrl === "") {
    throw new Error("IPC rejeitado: remetente sem URL");
  }
  if (!isAppUrl(senderUrl, appUrl)) {
    throw new Error(`IPC rejeitado de origem não confiável: ${senderUrl}`);
  }
}
