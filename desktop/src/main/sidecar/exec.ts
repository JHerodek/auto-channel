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

export interface ToolResult {
  exitCode: number;
  stdout: string;
}

/**
 * Como `runTool`, mas um código de saída diferente de zero é um resultado, não um erro (o reparo
 * usa 0, 1 e 2). Só falha quando a ferramenta não chega a executar.
 */
export function runToolWithCode(
  file: string,
  args: readonly string[],
  options: RunToolOptions,
): Promise<ToolResult> {
  return new Promise((resolve, reject) => {
    execFile(
      file,
      [...args],
      { timeout: options.timeoutMs, windowsHide: true, maxBuffer: 4 * 1024 * 1024 },
      (error, stdout) => {
        if (!error) {
          resolve({ exitCode: 0, stdout });
          return;
        }
        if (typeof error.code === "number") {
          resolve({ exitCode: error.code, stdout });
          return;
        }
        reject(
          error instanceof Error
            ? error
            : new Error("A ferramenta não executou.", { cause: error }),
        );
      },
    );
  });
}
