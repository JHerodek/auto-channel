// Testes do relay (F5-T03): node --test site/oauth/relay.test.mjs
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";

const { buildTarget } = createRequire(import.meta.url)("./relay.js");

test("porta fora da faixa é recusada", () => {
  for (const state of ["80.n", "abc.n", "99999.n", ""]) {
    assert.equal(buildTarget(`?code=c&state=${state}`, "/oauth/tiktok/"), null, state);
  }
});

test("plataforma fora da lista fixa é recusada", () => {
  assert.equal(buildTarget("?code=c&state=49213.n", "/oauth/evil/"), null);
});

test("caso feliz vai só para 127.0.0.1 com a rota da plataforma", () => {
  const target = buildTarget("?code=abc&state=49213.k3Jx", "/repo/oauth/tiktok/");
  assert.equal(target, "http://127.0.0.1:49213/api/v1/oauth/tiktok/callback?code=abc&state=49213.k3Jx");
});

test("o destino é sempre o loopback, nunca outro host", () => {
  const target = buildTarget("?code=c&state=2000.n", "/oauth/x/");
  assert.ok(target.startsWith("http://127.0.0.1:2000/"));
});
