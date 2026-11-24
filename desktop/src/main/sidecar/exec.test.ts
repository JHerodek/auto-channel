import { describe, expect, it } from "vitest";
import { runTool } from "./exec";

describe("runTool", () => {
  it("roda o binário sem shell e devolve a saída", async () => {
    const out = await runTool(process.execPath, ["-e", "process.stdout.write('ok')"], {
      timeoutMs: 10000,
    });
    expect(out).toBe("ok");
  });

  it("falha quando o binário não existe", async () => {
    await expect(
      runTool("ac-binario-que-nao-existe", [], { timeoutMs: 2000 }),
    ).rejects.toBeInstanceOf(Error);
  });
});
