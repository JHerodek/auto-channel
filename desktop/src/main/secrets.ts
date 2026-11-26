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

/**
 * Escrita atômica: grava num `.tmp` ao lado, força o conteúdo para o disco e só então troca pelo
 * arquivo final. Sem o `sync`, uma queda de energia logo depois do `rename` podia deixar o
 * `kek.bin` com 0 bytes.
 */
async function writeAtomic(file: string, data: Buffer): Promise<void> {
  const tmp = `${file}.tmp`;
  const handle = await fs.open(tmp, "w");
  try {
    await handle.writeFile(data);
    await handle.sync();
  } finally {
    await handle.close();
  }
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
    if (blob.length === 0) {
      // Arquivo vazio (gravação interrompida): não há o que preservar nem o que decifrar. Uma KEK
      // nova é criada por cima; nenhuma credencial pôde ter sido cifrada com uma chave que nunca
      // chegou ao disco.
      return createKek(vault, file);
    }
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
      // Chave do sistema rotacionada: regrava o blob com a chave nova. A KEK já foi decifrada, então
      // falhar aqui (disco cheio, antivírus) não pode impedir o app de abrir: tenta de novo no
      // próximo início.
      try {
        await writeAtomic(file, await vault.encrypt(decrypted.plain));
      } catch {
        // Mantém o blob antigo, que continua legível.
      }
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
 * Guarda um segredo (ex.: token do agente, F6-T05) cifrado pelo cofre, na escrita atômica.
 * Mesmo mecanismo da KEK: o texto puro não vai ao disco.
 */
export async function saveSecret(vault: SecretVault, file: string, plain: string): Promise<void> {
  if (!(await vault.isAvailable())) {
    throw new KekUnavailableError();
  }
  await writeAtomic(file, await vault.encrypt(plain));
}

/**
 * Lê um segredo guardado por `saveSecret`. Arquivo ausente ou ilegível devolve `null`: o usuário
 * informa o valor de novo, e o arquivo ilegível não é apagado.
 */
export async function loadSecret(vault: SecretVault, file: string): Promise<string | null> {
  if (!existsSync(file)) return null;
  try {
    const blob = await fs.readFile(file);
    if (blob.length === 0) return null;
    const decrypted = await vault.decrypt(blob);
    if (decrypted.shouldReEncrypt) {
      try {
        await writeAtomic(file, await vault.encrypt(decrypted.plain));
      } catch {
        // Blob antigo continua legível: tenta de novo no próximo início.
      }
    }
    return decrypted.plain;
  } catch {
    return null;
  }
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
