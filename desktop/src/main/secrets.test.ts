import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { redact } from "./logging";
import {
  type DecryptResult,
  KekUndecryptableError,
  KekUnavailableError,
  loadOrCreateKek,
  type SecretVault,
} from "./secrets";

// Cofre falso: "cifra" com hex e um contador (cada cifragem gera um blob diferente, como
// a real). Nunca usa o safeStorage real.
class FakeVault implements SecretVault {
  available = true;
  rotated = false;
  encrypts = 0;

  isAvailable(): Promise<boolean> {
    return Promise.resolve(this.available);
  }

  encrypt(plain: string): Promise<Buffer> {
    this.encrypts += 1;
    return Promise.resolve(
      Buffer.from(`fake:${String(this.encrypts)}:${Buffer.from(plain).toString("hex")}`),
    );
  }

  decrypt(blob: Buffer): Promise<DecryptResult> {
    const match = /^fake:\d+:([0-9a-f]*)$/.exec(blob.toString("utf8"));
    if (!match) {
      return Promise.reject(new Error("blob inválido"));
    }
    return Promise.resolve({
      plain: Buffer.from(match[1] ?? "", "hex").toString("utf8"),
      shouldReEncrypt: this.rotated,
    });
  }
}

describe("loadOrCreateKek", () => {
  let dir: string;
  let file: string;
  let vault: FakeVault;

  beforeEach(async () => {
    dir = await fs.mkdtemp(path.join(os.tmpdir(), "ac-kek-"));
    file = path.join(dir, "kek.bin");
    vault = new FakeVault();
  });

  afterEach(async () => {
    await fs.rm(dir, { recursive: true, force: true });
  });

  it("cria a KEK na primeira vez: 32 bytes em base64 (44 caracteres)", async () => {
    const kek = await loadOrCreateKek(vault, file);
    expect(kek).toHaveLength(44);
    expect(Buffer.from(kek, "base64")).toHaveLength(32);
    const stored = await fs.readFile(file, "utf8");
    expect(stored).not.toContain(kek);
  });

  it("reaproveita a mesma KEK nas execuções seguintes", async () => {
    const first = await loadOrCreateKek(vault, file);
    const second = await loadOrCreateKek(vault, file);
    expect(second).toBe(first);
    expect(vault.encrypts).toBe(1);
  });

  it("não deixa arquivo temporário para trás", async () => {
    await loadOrCreateKek(vault, file);
    await expect(fs.access(`${file}.tmp`)).rejects.toThrow();
  });

  it("arquivo corrompido gera KekUndecryptableError e não é sobrescrito", async () => {
    await fs.writeFile(file, "lixo-de-outro-usuario");
    await expect(loadOrCreateKek(vault, file)).rejects.toBeInstanceOf(KekUndecryptableError);
    expect(await fs.readFile(file, "utf8")).toBe("lixo-de-outro-usuario");
  });

  it("cofre indisponível gera KekUnavailableError e não cria arquivo", async () => {
    vault.available = false;
    await expect(loadOrCreateKek(vault, file)).rejects.toBeInstanceOf(KekUnavailableError);
    await expect(fs.access(file)).rejects.toThrow();
  });

  it("regrava o blob quando a chave do sistema rotacionou, mantendo a mesma KEK", async () => {
    const kek = await loadOrCreateKek(vault, file);
    const before = await fs.readFile(file, "utf8");
    vault.rotated = true;
    expect(await loadOrCreateKek(vault, file)).toBe(kek);
    expect(await fs.readFile(file, "utf8")).not.toBe(before);
  });
});

describe("vazamento da KEK", () => {
  it("o log redigido não mostra a KEK, mesmo dentro de uma linha do backend", () => {
    const kek = "c2VncmVkbzEyMy1zZWdyZWRvLTMyLWJ5dGVzLWFxdWkuLi4=";
    const line = `APP_MASTER_KEY=${kek} carregada`;
    const out = redact(line, [kek]);
    expect(out).not.toContain(kek);
    expect(out).toContain("***");
  });
});
