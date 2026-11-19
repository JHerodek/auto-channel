import { describe, expect, it } from "vitest";
import { setTokenCookie, TOKEN_COOKIE, type CookieDetails } from "./cookie";

function fakeSession(fail = false): {
  jar: { cookies: { set: (c: CookieDetails) => Promise<void> } };
  calls: CookieDetails[];
} {
  const calls: CookieDetails[] = [];
  return {
    calls,
    jar: {
      cookies: {
        set: (details) => {
          calls.push(details);
          return fail ? Promise.reject(new Error("cookie recusado")) : Promise.resolve();
        },
      },
    },
  };
}

describe("setTokenCookie", () => {
  it("grava o token como cookie HttpOnly e SameSite=Strict na origem do backend", async () => {
    const { jar, calls } = fakeSession();

    await setTokenCookie(jar, 51234, "token-de-teste");

    expect(calls).toEqual([
      {
        url: "http://127.0.0.1:51234",
        name: "ac_token",
        value: "token-de-teste",
        path: "/",
        httpOnly: true,
        sameSite: "strict",
      },
    ]);
  });

  it("usa o mesmo nome de cookie que o backend", () => {
    expect(TOKEN_COOKIE).toBe("ac_token");
  });

  it("é cookie de sessão: sem data de expiração, para nunca ir para o disco", async () => {
    const { jar, calls } = fakeSession();

    await setTokenCookie(jar, 8000, "t");

    expect(calls[0]).not.toHaveProperty("expirationDate");
  });

  it("não marca Secure: a origem é http://127.0.0.1", async () => {
    const { jar, calls } = fakeSession();

    await setTokenCookie(jar, 8000, "t");

    expect(calls[0]).not.toHaveProperty("secure");
  });

  it("falha sem expor o token na mensagem de erro", async () => {
    const { jar } = fakeSession(true);

    const error = await setTokenCookie(jar, 8000, "token-secreto-123").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(Error);
    expect((error as Error).message).not.toContain("token-secreto-123");
  });
});
