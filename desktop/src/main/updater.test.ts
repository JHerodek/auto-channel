import { EventEmitter } from "node:events";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CHECK_INTERVAL_MS,
  FIRST_CHECK_MS,
  type UpdateHooks,
  UpdateController,
  type UpdaterLike,
} from "./updater";

/** `autoUpdater` falso: um EventEmitter com as funções que o controlador chama. */
class FakeUpdater extends EventEmitter implements UpdaterLike {
  autoDownload = true;
  checkForUpdates = vi.fn(() => Promise.resolve(null));
  downloadUpdate = vi.fn(() => Promise.resolve([] as string[]));
  quitAndInstall = vi.fn();
}

function makeHooks(overrides: Partial<UpdateHooks> = {}): UpdateHooks {
  return {
    confirmDownload: vi.fn(() => Promise.resolve(true)),
    confirmRestart: vi.fn(() => Promise.resolve(true)),
    stopBackend: vi.fn(() => Promise.resolve()),
    logError: vi.fn(),
    ...overrides,
  };
}

/** Deixa as promessas pendentes dos handlers terminarem. */
async function flush(): Promise<void> {
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
}

describe("UpdateController", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("nunca baixa sozinho: desliga o autoDownload", () => {
    const updater = new FakeUpdater();
    new UpdateController(updater, makeHooks());
    expect(updater.autoDownload).toBe(false);
  });

  it("versão disponível: baixa só se o usuário aceitar", async () => {
    const updater = new FakeUpdater();
    const hooks = makeHooks();
    new UpdateController(updater, hooks);

    updater.emit("update-available", { version: "0.2.0" });
    await flush();
    expect(hooks.confirmDownload).toHaveBeenCalledWith("0.2.0");
    expect(updater.downloadUpdate).toHaveBeenCalledTimes(1);

    const recusa = new FakeUpdater();
    const hooksRecusa = makeHooks({ confirmDownload: vi.fn(() => Promise.resolve(false)) });
    new UpdateController(recusa, hooksRecusa);
    recusa.emit("update-available", { version: "0.2.0" });
    await flush();
    expect(recusa.downloadUpdate).not.toHaveBeenCalled();
  });

  it("atualização baixada: para o backend antes de quitAndInstall", async () => {
    const updater = new FakeUpdater();
    const hooks = makeHooks();
    new UpdateController(updater, hooks);

    updater.emit("update-downloaded", { version: "0.2.0" });
    await flush();

    expect(hooks.stopBackend).toHaveBeenCalledTimes(1);
    expect(updater.quitAndInstall).toHaveBeenCalledTimes(1);
    const stopOrder = vi.mocked(hooks.stopBackend).mock.invocationCallOrder[0] ?? Infinity;
    const quitOrder = updater.quitAndInstall.mock.invocationCallOrder[0] ?? -Infinity;
    expect(stopOrder).toBeLessThan(quitOrder);
  });

  it("se o usuário recusar a reinicialização, nada para e nada instala", async () => {
    const updater = new FakeUpdater();
    const hooks = makeHooks({ confirmRestart: vi.fn(() => Promise.resolve(false)) });
    new UpdateController(updater, hooks);

    updater.emit("update-downloaded", { version: "0.2.0" });
    await flush();

    expect(hooks.stopBackend).not.toHaveBeenCalled();
    expect(updater.quitAndInstall).not.toHaveBeenCalled();
  });

  it("verifica 30 s depois do início e depois a cada 6 h", async () => {
    const updater = new FakeUpdater();
    const controller = new UpdateController(updater, makeHooks());
    controller.start();

    await vi.advanceTimersByTimeAsync(FIRST_CHECK_MS - 1);
    expect(updater.checkForUpdates).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(updater.checkForUpdates).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(CHECK_INTERVAL_MS);
    expect(updater.checkForUpdates).toHaveBeenCalledTimes(2);
    controller.stop();
  });

  it("stop cancela as verificações agendadas", async () => {
    const updater = new FakeUpdater();
    const controller = new UpdateController(updater, makeHooks());
    controller.start();
    controller.stop();

    await vi.advanceTimersByTimeAsync(FIRST_CHECK_MS + CHECK_INTERVAL_MS);
    expect(updater.checkForUpdates).not.toHaveBeenCalled();
  });

  it("falha de rede na verificação é registrada e não derruba o app", async () => {
    const updater = new FakeUpdater();
    updater.checkForUpdates.mockRejectedValueOnce(new Error("sem rede"));
    const hooks = makeHooks();
    const controller = new UpdateController(updater, hooks);
    controller.start();

    await vi.advanceTimersByTimeAsync(FIRST_CHECK_MS);
    await flush();
    expect(hooks.logError).toHaveBeenCalledWith(expect.stringContaining("sem rede"));
    controller.stop();
  });
});
