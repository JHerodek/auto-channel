/**
 * Detecta dados de uma instalação anterior (F2-T14). Só observa: não cria, não altera nada.
 * `dataDir` é `%APPDATA%\Auto-Channel\data`; a KEK fica um nível acima (`kek.bin`).
 */
import { existsSync, statSync } from "node:fs";
import path from "node:path";

export interface ExistingData {
  hasDb: boolean;
  hasKek: boolean;
  dbSizeBytes: number;
}

export function detectExistingData(dataDir: string): ExistingData {
  const db = path.join(dataDir, "autochannel.db");
  const hasDb = existsSync(db);
  return {
    hasDb,
    hasKek: existsSync(path.join(path.dirname(dataDir), "kek.bin")),
    dbSizeBytes: hasDb ? statSync(db).size : 0,
  };
}
