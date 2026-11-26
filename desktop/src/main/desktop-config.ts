import fs from "node:fs/promises";
import path from "node:path";
import { z } from "zod";

/** Preferências do desktop (F2-T06, passo 1). Ficam em `%APPDATA%\Auto-Channel\desktop-config.json`. */
export const DesktopConfigSchema = z.object({
  /** Fechar no `X` só esconde a janela (a bandeja continua). */
  closeToTray: z.boolean().default(true),
  /** Abrir com o Windows, só na bandeja. */
  autoStart: z.boolean().default(false),
  /** Notificações nativas (produção pronta, falhas, cota, armazenamento). */
  notifications: z.boolean().default(true),
  /** Modo agente (F6-T05): o PC renderiza segmentos para o painel online. Desligado por padrão. */
  agentMode: z.boolean().default(false),
  /** URL do painel online para o agente (HTTPS). Não é segredo. */
  agentUrl: z.string().max(300).default(""),
});

export type DesktopConfig = z.infer<typeof DesktopConfigSchema>;

export function defaultConfig(): DesktopConfig {
  return DesktopConfigSchema.parse({});
}

/** Lê a configuração. Arquivo ausente, corrompido ou inválido devolve os padrões; nunca lança. */
export async function loadConfig(file: string): Promise<DesktopConfig> {
  try {
    const raw: unknown = JSON.parse(await fs.readFile(file, "utf8"));
    const parsed = DesktopConfigSchema.safeParse(raw);
    return parsed.success ? parsed.data : defaultConfig();
  } catch {
    return defaultConfig();
  }
}

/** Grava a configuração de forma atômica (arquivo temporário e troca). */
export async function saveConfig(file: string, config: DesktopConfig): Promise<void> {
  const valid = DesktopConfigSchema.parse(config);
  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp`;
  await fs.writeFile(tmp, `${JSON.stringify(valid, null, 2)}\n`, "utf8");
  await fs.rename(tmp, file);
}
