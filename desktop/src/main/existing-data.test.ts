import { afterEach, beforeEach, describe, expect, it } from "vitest";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { detectExistingData } from "./existing-data";

describe("detectExistingData", () => {
  let root: string;
  let dataDir: string;

  beforeEach(async () => {
    root = await fs.mkdtemp(path.join(os.tmpdir(), "ac-existing-"));
    dataDir = path.join(root, "data");
    await fs.mkdir(dataDir);
  });

  afterEach(async () => {
    await fs.rm(root, { recursive: true, force: true });
  });

  it("pasta vazia: nada existe", () => {
    expect(detectExistingData(dataDir)).toEqual({ hasDb: false, hasKek: false, dbSizeBytes: 0 });
  });

  it("só o banco", async () => {
    await fs.writeFile(path.join(dataDir, "autochannel.db"), Buffer.alloc(1234));
    expect(detectExistingData(dataDir)).toEqual({ hasDb: true, hasKek: false, dbSizeBytes: 1234 });
  });

  it("só a KEK (um nível acima de data/)", async () => {
    await fs.writeFile(path.join(root, "kek.bin"), "blob");
    expect(detectExistingData(dataDir)).toEqual({ hasDb: false, hasKek: true, dbSizeBytes: 0 });
  });

  it("banco e KEK", async () => {
    await fs.writeFile(path.join(dataDir, "autochannel.db"), Buffer.alloc(10));
    await fs.writeFile(path.join(root, "kek.bin"), "blob");
    expect(detectExistingData(dataDir)).toEqual({ hasDb: true, hasKek: true, dbSizeBytes: 10 });
  });

  it("não cria nem altera arquivos", async () => {
    detectExistingData(dataDir);
    expect(await fs.readdir(dataDir)).toEqual([]);
    expect(await fs.readdir(root)).toEqual(["data"]);
  });
});
