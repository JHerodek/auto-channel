import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { defaultConfig, loadConfig, saveConfig } from "./desktop-config";

describe("desktop-config", () => {
  let dir: string;
  let file: string;

  beforeEach(async () => {
    dir = await fs.mkdtemp(path.join(os.tmpdir(), "ac-desktop-config-"));
    file = path.join(dir, "desktop-config.json");
  });

  afterEach(async () => {
    await fs.rm(dir, { recursive: true, force: true });
  });

  it("arquivo ausente devolve os padrões", async () => {
    expect(await loadConfig(file)).toEqual({
      closeToTray: true,
      autoStart: false,
      notifications: true,
      agentMode: false,
      agentUrl: "",
    });
  });

  it("arquivo corrompido devolve os padrões sem lançar", async () => {
    await fs.writeFile(file, "{ isto não é json", "utf8");
    expect(await loadConfig(file)).toEqual(defaultConfig());
  });

  it("valor com tipo errado cai nos padrões", async () => {
    await fs.writeFile(file, JSON.stringify({ closeToTray: "sim" }), "utf8");
    expect(await loadConfig(file)).toEqual(defaultConfig());
  });

  it("chave faltante usa o padrão e as demais são lidas", async () => {
    await fs.writeFile(file, JSON.stringify({ autoStart: true }), "utf8");
    expect(await loadConfig(file)).toEqual({
      closeToTray: true,
      autoStart: true,
      notifications: true,
      agentMode: false,
      agentUrl: "",
    });
  });

  it("salvar e reler devolve a mesma configuração, sem sobra do temporário", async () => {
    const config = {
      closeToTray: false,
      autoStart: true,
      notifications: false,
      agentMode: true,
      agentUrl: "https://painel.exemplo.com",
    };
    await saveConfig(file, config);
    expect(await loadConfig(file)).toEqual(config);
    await expect(fs.access(`${file}.tmp`)).rejects.toThrow();
  });

  it("salvar rejeita configuração inválida", async () => {
    await expect(
      saveConfig(file, { closeToTray: "x" } as unknown as ReturnType<typeof defaultConfig>),
    ).rejects.toThrow();
  });
});

describe("desktop-config: modo agente (F6-T05)", () => {
  it("o modo agente vem desligado e sem URL", () => {
    const config = defaultConfig();
    expect(config.agentMode).toBe(false);
    expect(config.agentUrl).toBe("");
  });
});
