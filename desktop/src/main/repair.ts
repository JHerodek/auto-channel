/**
 * Reparo pelo app (F2-T12, passo 3): confirma, para o backend, roda `--repair` e reinicia o
 * backend, mesmo se o reparo falhar. Dependências injetadas para testar sem Electron.
 */
import type { RepairOutcome } from "../shared/ipc";
import type { ToolResult } from "./sidecar/exec";

export interface RepairDeps {
  confirm(): Promise<boolean>;
  stopBackend(): Promise<void>;
  startBackend(): Promise<void>;
  runRepair(args: readonly string[]): Promise<ToolResult>;
}

/** O CLI imprime `Log: <caminho>` no fim do reparo. */
export function parseLogPath(stdout: string): string | null {
  const match = /^Log: (.+)$/m.exec(stdout);
  return match?.[1]?.trim() ?? null;
}

export async function repairInstallation(
  deps: RepairDeps,
  dataDir: string,
): Promise<RepairOutcome> {
  if (!(await deps.confirm())) {
    return { status: "cancelled" };
  }
  await deps.stopBackend();
  try {
    const { exitCode, stdout } = await deps.runRepair(["--repair", "--data-dir", dataDir]);
    return { status: "done", exitCode, logPath: parseLogPath(stdout) };
  } finally {
    await deps.startBackend();
  }
}
