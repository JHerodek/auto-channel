import { describe, expect, it, vi } from "vitest";
import { parseLogPath, repairInstallation, type RepairDeps } from "./repair";

function fakes(overrides: Partial<RepairDeps> = {}) {
  const confirm = vi.fn(() => Promise.resolve(true));
  const stopBackend = vi.fn(() => Promise.resolve());
  const startBackend = vi.fn(() => Promise.resolve());
  const runRepair = vi.fn((): Promise<{ exitCode: number; stdout: string }> =>
    Promise.resolve({ exitCode: 0, stdout: "Log: C:\\dados\\logs\\repair-1.log\n" }),
  );
  const deps: RepairDeps = { confirm, stopBackend, startBackend, runRepair, ...overrides };
  return { deps, confirm, stopBackend, startBackend, runRepair };
}

describe("repairInstallation", () => {
  it.each([0, 1, 2])("código %i vira resultado com o caminho do log", async (exitCode) => {
    const { deps } = fakes({
      runRepair: () =>
        Promise.resolve({ exitCode, stdout: "Log: C:\\dados\\logs\\repair-1.log\n" }),
    });

    const outcome = await repairInstallation(deps, "C:\\dados");

    expect(outcome).toEqual({
      status: "done",
      exitCode,
      logPath: "C:\\dados\\logs\\repair-1.log",
    });
  });

  it("sempre reinicia o backend, mesmo quando o reparo falha", async () => {
    const { deps, startBackend } = fakes({
      runRepair: () => Promise.reject(new Error("não executou")),
    });

    await expect(repairInstallation(deps, "C:\\dados")).rejects.toThrow("não executou");
    expect(startBackend).toHaveBeenCalledTimes(1);
  });

  it("sem confirmação não para nem roda nada", async () => {
    const { deps, stopBackend, runRepair, startBackend } = fakes({
      confirm: () => Promise.resolve(false),
    });

    const outcome = await repairInstallation(deps, "C:\\dados");

    expect(outcome).toEqual({ status: "cancelled" });
    expect(stopBackend).not.toHaveBeenCalled();
    expect(runRepair).not.toHaveBeenCalled();
    expect(startBackend).not.toHaveBeenCalled();
  });

  it("passa --repair e --data-dir ao CLI", async () => {
    const { deps, runRepair } = fakes();

    await repairInstallation(deps, "C:\\dados");

    expect(runRepair).toHaveBeenCalledWith(["--repair", "--data-dir", "C:\\dados"]);
  });
});

describe("parseLogPath", () => {
  it("encontra a linha 'Log:' e devolve null quando não há", () => {
    expect(parseLogPath("Reparo em 2026\nLog: /x/y.log\n")).toBe("/x/y.log");
    expect(parseLogPath("sem log aqui")).toBeNull();
  });
});
