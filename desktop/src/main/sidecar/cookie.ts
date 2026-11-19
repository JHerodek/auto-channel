/** Mesmo nome que o backend lê (`COOKIE_NAME` em api/security.py). */
export const TOKEN_COOKIE = "ac_token";

export interface CookieDetails {
  url: string;
  name: string;
  value: string;
  path: string;
  httpOnly: boolean;
  sameSite: "strict";
}

/** O pedaço de `session` que importa aqui (facilita o teste sem Electron). */
export interface CookieJar {
  cookies: { set: (details: CookieDetails) => Promise<void> };
}

/**
 * Entrega o token da instância à janela como cookie de sessão HttpOnly. Chamar **antes** do
 * `loadURL`. Sem `expirationDate`, ele nunca vai para o disco; o JavaScript da página não o lê.
 * O token nunca entra em log nem em mensagem de erro.
 */
export async function setTokenCookie(jar: CookieJar, port: number, token: string): Promise<void> {
  try {
    await jar.cookies.set({
      url: `http://127.0.0.1:${String(port)}`,
      name: TOKEN_COOKIE,
      value: token,
      path: "/",
      httpOnly: true,
      sameSite: "strict",
    });
  } catch {
    throw new Error("Não foi possível entregar o token de acesso à janela.");
  }
}
