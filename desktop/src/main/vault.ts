import { safeStorage } from "electron";
import type { DecryptResult, SecretVault } from "./secrets";

/** Cofre do sistema (DPAPI do usuário no Windows), pela API assíncrona do Electron. */
export class SafeStorageVault implements SecretVault {
  async isAvailable(): Promise<boolean> {
    return safeStorage.isAsyncEncryptionAvailable();
  }

  async encrypt(plain: string): Promise<Buffer> {
    return safeStorage.encryptStringAsync(plain);
  }

  async decrypt(blob: Buffer): Promise<DecryptResult> {
    const first = await safeStorage.decryptStringAsync(blob);
    if (!first.shouldReEncrypt) {
      return { plain: first.result, shouldReEncrypt: false };
    }
    // A doc do Electron pede nova chamada para obter o texto já com a chave rotacionada.
    const again = await safeStorage.decryptStringAsync(blob);
    return { plain: again.result, shouldReEncrypt: true };
  }
}
