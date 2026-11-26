// Testes do relay (F5-T03 passo 2): `node --test site/oauth/relay.test.mjs`
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { relayTarget } = require("./relay.js");

test("caso feliz: porta válida vira URL do loopback com code e state", () => {
  const url = relayTarget("/oauth/tiktok/", "?code=abc&state=49213.k3Jx");
  assert.equal(
    url,
    "http://127.0.0.1:49213/api/v1/oauth/tiktok/callback?code=abc&state=49213.k3Jx",
  );
});

test("o destino é sempre 127.0.0.1, mesmo com outros hosts no state", () => {
  const url = relayTarget("/oauth/x/", "?code=abc&state=49213.evil.example");
  assert.ok(url.startsWith("http://127.0.0.1:49213/"));
});

for (const port of ["80", "abc", "99999", "1023", "65536", "", "12345678"]) {
  test(`porta inválida é recusada: "${port}"`, () => {
    assert.equal(relayTarget("/oauth/tiktok/", `?code=a&state=${port}.n`), null);
  });
}

test("plataforma fora da lista fixa é recusada", () => {
  assert.equal(relayTarget("/oauth/evil/", "?code=a&state=49213.n"), null);
  assert.equal(relayTarget("/oauth/", "?code=a&state=49213.n"), null);
});

test("sem state nenhum destino é gerado", () => {
  assert.equal(relayTarget("/oauth/tiktok/", "?code=a"), null);
});

test("a porta não sai do formato numérico (sem caminho nem host)", () => {
  assert.equal(relayTarget("/oauth/tiktok/", "?code=a&state=../49213.n"), null);
  assert.equal(relayTarget("/oauth/tiktok/", "?code=a&state=49213@evil.example.n"), null);
});
