/**
 * Executa uma ferramenta do sistema SEM shell, com timeout. É o único lugar do processo
 * principal que usa `child_process` fora do sidecar do backend (F2-T07).
 */
import { execFile } from "node:child_process";

export interface RunToolOptions {
  timeoutMs: number;
}

export function runTool(
  file: string,
  args: readonly string[],
  options: RunToolOptions,
): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(
      file,
      [...args],
      { timeout: options.timeoutMs, windowsHide: true, maxBuffer: 1024 * 1024 },
      (error, stdout) => {
        if (error) {
          reject(
            error instanceof Error
              ? error
              : new Error("A ferramenta não executou.", { cause: error }),
          );
          return;
        }
        resolve(stdout);
      },
    );
  });
}
