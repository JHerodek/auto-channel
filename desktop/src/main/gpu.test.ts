import { describe, expect, it } from "vitest";
import { parseNvidiaSmi } from "./gpu";

describe("parseNvidiaSmi", () => {
  it("lê uma GPU NVIDIA com nome e VRAM em MB", () => {
    expect(parseNvidiaSmi("NVIDIA GeForce RTX 3060, 12288\n")).toEqual({
      vendor: "nvidia",
      name: "NVIDIA GeForce RTX 3060",
      vramMb: 12288,
    });
  });

  it("com duas GPUs, usa a primeira", () => {
    expect(parseNvidiaSmi("NVIDIA RTX 4090, 24564\nNVIDIA RTX 3060, 12288\n")).toEqual({
      vendor: "nvidia",
      name: "NVIDIA RTX 4090",
      vramMb: 24564,
    });
  });

  it("saída vazia ou inválida vira 'unknown', sem erro", () => {
    expect(parseNvidiaSmi("")).toEqual({ vendor: "unknown" });
    expect(parseNvidiaSmi("lixo sem vírgula\n")).toEqual({ vendor: "unknown" });
  });
});
