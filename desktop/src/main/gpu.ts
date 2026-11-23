/**
 * GPU e VRAM para a tela "Seu computador" (F2-T07). Só NVIDIA por enquanto (o ComfyUI da F3
 * exige). Nunca lança erro: sem `nvidia-smi` a resposta é `{ vendor: "unknown" }`.
 */
import { runTool } from "./sidecar/exec";

export type GpuInfo = { vendor: "nvidia"; name: string; vramMb: number } | { vendor: "unknown" };

const NVIDIA_SMI_ARGS = ["--query-gpu=name,memory.total", "--format=csv,noheader,nounits"] as const;
const TIMEOUT_MS = 5000;

/** Parseia a saída de `nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits`. */
export function parseNvidiaSmi(stdout: string): GpuInfo {
  const firstLine = stdout
    .split(/\r?\n/)
    .map((line) => line.trim())
    .find((line) => line.length > 0);
  if (firstLine === undefined) {
    return { vendor: "unknown" };
  }
  const [name, memory] = firstLine.split(",").map((part) => part.trim());
  const vramMb = Number.parseInt(memory ?? "", 10);
  if (!name || Number.isNaN(vramMb)) {
    return { vendor: "unknown" };
  }
  return { vendor: "nvidia", name, vramMb };
}

export async function detectGpu(): Promise<GpuInfo> {
  try {
    return parseNvidiaSmi(await runTool("nvidia-smi", NVIDIA_SMI_ARGS, { timeoutMs: TIMEOUT_MS }));
  } catch {
    return { vendor: "unknown" };
  }
}
