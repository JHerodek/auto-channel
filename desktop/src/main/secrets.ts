/**
 * Cofre da KEK (F2-T05). Módulo sem Electron: a implementação real fica em `vault.ts`, e os
 * testes usam um cofre falso.
 */
import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import fs from "node:fs/promises";

export interface DecryptResult {
  plain: string;
  /** `true` quando a chave do sistema mudou: o blob deve ser regravado com a chave nova. */
  shouldReEncrypt: boolean;
}

export interface SecretVault {
  isAvailable(): Promise<boolean>;
  encrypt(plain: string): Promise<Buffer>;
  decrypt(blob: Buffer): Promise<DecryptResult>;
}

/** O sistema não liberou o cofre (sem DPAPI, sessão sem perfil, etc.). */
export class KekUnavailableError extends Error {
  constructor() {
    super("O Windows não liberou o armazenamento seguro.");
    this.name = "KekUnavailableError";
  }
}

/** O `kek.bin` existe, mas não pode ser decifrado (outro usuário ou outra máquina). */
export class KekUndecryptableError extends Error {
  constructor(cause: unknown) {
    super("A chave local não pode ser lida neste usuário.", { cause });
    this.name = "KekUndecryptableError";
  }
}

/** Escrita atômica: grava num `.tmp` ao lado e troca pelo arquivo final. */
async function writeAtomic(file: string, data: Buffer): Promise<void> {
  const tmp = `${file}.tmp`;
  await fs.writeFile(tmp, data);
  await fs.rename(tmp, file);
}

/**
 * Lê a KEK de `file` (cifrada pelo cofre) ou cria uma nova. Devolve a KEK em base64 (32 bytes,
 * 44 caracteres). Nunca sobrescreve um arquivo existente que não pode ser lido.
 */
export async function loadOrCreateKek(vault: SecretVault, file: string): Promise<string> {
  if (!(await vault.isAvailable())) {
    throw new KekUnavailableError();
  }
  if (existsSync(file)) {
    const blob = await fs.readFile(file);
    let decrypted: DecryptResult;
    try {
      decrypted = await vault.decrypt(blob);
    } catch {
      // Ilegível (outro usuário ou outra máquina): guarda uma cópia e cria uma KEK nova. As
      // credenciais cifradas com a antiga ficam `invalid` no backend (F2-T14), sem apagar nada.
      await preserveUnreadable(file);
      return createKek(vault, file);
    }
    if (decrypted.shouldReEncrypt) {
      // Chave do sistema rotacionada: regrava o blob com a chave nova.
      await writeAtomic(file, await vault.encrypt(decrypted.plain));
    }
    return decrypted.plain;
  }
  return createKek(vault, file);
}

async function createKek(vault: SecretVault, file: string): Promise<string> {
  const kekB64 = randomBytes(32).toString("base64");
  await writeAtomic(file, await vault.encrypt(kekB64));
  return kekB64;
}

/**
 * Copia o `kek.bin` ilegível para `kek.bin.<data>.bak` ao lado dele. Se a cópia falhar, a KEK
 * nova não é criada: o erro sobe e o arquivo original continua intacto.
 */
async function preserveUnreadable(file: string): Promise<string> {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const backup = `${file}.${stamp}.bak`;
  try {
    await fs.copyFile(file, backup);
  } catch (error) {
    throw new KekUndecryptableError(error);
  }
  return backup;
}
