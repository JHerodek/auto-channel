import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { redact } from "./logging";
import {
  type DecryptResult,
  KekUndecryptableError,
  KekUnavailableError,
  loadOrCreateKek,
  loadSecret,
  saveSecret,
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

  it("arquivo ilegível vira cópia .bak e uma KEK nova, sem perder o original", async () => {
    await fs.writeFile(file, "lixo-de-outro-usuario");

    const kek = await loadOrCreateKek(vault, file);

    expect(kek).toMatch(/^[A-Za-z0-9+/=]{44}$/);
    const backups = (await fs.readdir(dir)).filter((name) => name.endsWith(".bak"));
    expect(backups).toHaveLength(1);
    expect(await fs.readFile(path.join(dir, backups[0] ?? ""), "utf8")).toBe(
      "lixo-de-outro-usuario",
    );
    // O arquivo principal agora guarda a KEK nova, cifrada pelo cofre atual.
    expect(await loadOrCreateKek(vault, file)).toBe(kek);
  });

  it("se não der para guardar a cópia, não cria KEK nova por cima", async () => {
    await fs.writeFile(file, "lixo-de-outro-usuario");
    vault.decrypt = () => Promise.reject(new Error("ilegível"));
    const copy = vi.spyOn(fs, "copyFile").mockRejectedValue(new Error("disco cheio"));
    try {
      await expect(loadOrCreateKek(vault, file)).rejects.toBeInstanceOf(KekUndecryptableError);
    } finally {
      copy.mockRestore();
    }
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

  it("falha ao regravar o blob rotacionado não impede o app: devolve a KEK decifrada", async () => {
    const kek = await loadOrCreateKek(vault, file);
    const before = await fs.readFile(file, "utf8");
    vault.rotated = true;
    const rename = vi.spyOn(fs, "rename").mockRejectedValue(new Error("antivírus"));
    try {
      expect(await loadOrCreateKek(vault, file)).toBe(kek);
    } finally {
      rename.mockRestore();
    }
    expect(await fs.readFile(file, "utf8")).toBe(before); // o blob antigo segue legível
  });

  it("força o conteúdo para o disco (fsync) antes de trocar o arquivo", async () => {
    const synced: string[] = [];
    const realOpen = fs.open.bind(fs);
    const open = vi.spyOn(fs, "open").mockImplementation(async (...args) => {
      const handle = await realOpen(...args);
      const realSync = handle.sync.bind(handle);
      handle.sync = async () => {
        synced.push("sync");
        await realSync();
      };
      return handle;
    });
    try {
      await loadOrCreateKek(vault, file);
    } finally {
      open.mockRestore();
    }
    expect(synced).toEqual(["sync"]);
  });

  it("kek.bin vazio (gravação interrompida) vira uma KEK nova em vez de travar o app", async () => {
    await fs.writeFile(file, "");

    const kek = await loadOrCreateKek(vault, file);

    expect(kek).toMatch(/^[A-Za-z0-9+/=]{44}$/);
    expect(await loadOrCreateKek(vault, file)).toBe(kek); // agora o arquivo guarda a KEK nova
  });
});

describe("vazamento da KEK", () => {
  it("redige também a KEK codificada em URL ou escapada em JSON", () => {
    const kek = "a/b+c=dGVzdGUtZGUtY2hhdmUtYmFzZTY0LS0tLS0tLS0tLS0=";
    const lines = [
      `GET /x?key=${encodeURIComponent(kek)} 200`,
      `{"APP_MASTER_KEY": "${JSON.stringify(kek).slice(1, -1)}"}`,
      `{"k": "${kek.replaceAll("/", "\\/")}"}`,
    ];
    for (const line of lines) {
      const out = redact(line, [kek]);
      expect(out).not.toContain(encodeURIComponent(kek));
      expect(out).not.toContain(kek.replaceAll("/", "\\/"));
      expect(out).not.toContain(kek);
      expect(out).toContain("***");
    }
  });

  it("o log redigido não mostra a KEK, mesmo dentro de uma linha do backend", () => {
    const kek = "c2VncmVkbzEyMy1zZWdyZWRvLTMyLWJ5dGVzLWFxdWkuLi4=";
    const line = `APP_MASTER_KEY=${kek} carregada`;
    const out = redact(line, [kek]);
    expect(out).not.toContain(kek);
    expect(out).toContain("***");
  });
});

describe("saveSecret / loadSecret (modo agente, F6-T05)", () => {
  let dir: string;
  let file: string;
  let vault: FakeVault;

  beforeEach(async () => {
    dir = await fs.mkdtemp(path.join(os.tmpdir(), "ac-secret-"));
    file = path.join(dir, "agent-token.bin");
    vault = new FakeVault();
  });

  afterEach(async () => {
    await fs.rm(dir, { recursive: true, force: true });
  });

  it("grava cifrado e lê de volta o mesmo texto", async () => {
    const token = "acag_" + "x".repeat(43); // inventado
    await saveSecret(vault, file, token);
    expect(await loadSecret(vault, file)).toBe(token);
  });

  it("o texto puro não aparece no arquivo", async () => {
    const token = "acag_" + "y".repeat(43);
    await saveSecret(vault, file, token);
    expect((await fs.readFile(file, "utf8")).includes(token)).toBe(false);
  });

  it("arquivo ausente devolve null", async () => {
    expect(await loadSecret(vault, file)).toBeNull();
  });

  it("arquivo ilegível devolve null e não é apagado", async () => {
    await fs.writeFile(file, "lixo-que-nao-decifra");
    expect(await loadSecret(vault, file)).toBeNull();
    expect(await fs.readFile(file, "utf8")).toBe("lixo-que-nao-decifra");
  });

  it("sem cofre disponível não grava nada", async () => {
    vault.available = false;
    await expect(saveSecret(vault, file, "acag_z")).rejects.toBeInstanceOf(KekUnavailableError);
    await expect(fs.access(file)).rejects.toThrow();
  });
});
