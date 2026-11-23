import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Logs, redact, RotatingLog } from "./logging";

let dir: string;
const opened: { close(): void }[] = [];

// Arquivo aberto impede o Windows de apagar a pasta: tudo que o teste cria é fechado no fim.
function makeLog(...args: ConstructorParameters<typeof RotatingLog>): RotatingLog {
  const log = new RotatingLog(...args);
  opened.push(log);
  return log;
}

function makeLogs(...args: ConstructorParameters<typeof Logs>): Logs {
  const logs = new Logs(...args);
  opened.push(logs);
  return logs;
}

beforeEach(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), "ac-logs-"));
});

afterEach(() => {
  vi.restoreAllMocks();
  for (const item of opened.splice(0)) {
    item.close();
  }
  fs.rmSync(dir, { recursive: true, force: true });
});

describe("redact", () => {
  it("troca o valor do token por ***", () => {
    expect(redact("cabeçalho com tok-secreto-abc no meio", ["tok-secreto-abc"])).toBe(
      "cabeçalho com *** no meio",
    );
  });

  it("troca todas as ocorrências e vários segredos", () => {
    expect(redact("a1 b2 a1", ["a1", "b2"])).toBe("*** *** ***");
  });

  it("troca Bearer … por Bearer *** mesmo sem conhecer o token", () => {
    expect(redact("Authorization: Bearer abc.DEF-123_xyz== fim")).toBe(
      "Authorization: Bearer *** fim",
    );
  });

  it("troca o valor do cookie ac_token", () => {
    expect(redact("Cookie: ac_token=valorsecreto; outro=1")).toBe("Cookie: ac_token=***; outro=1");
  });

  it("ignora segredo vazio (senão apagaria a linha inteira)", () => {
    expect(redact("linha normal", [""])).toBe("linha normal");
  });

  it("não mexe numa linha sem segredo", () => {
    expect(redact("INFO backend pronto na porta 51234")).toBe("INFO backend pronto na porta 51234");
  });
});

describe("RotatingLog", () => {
  it("anexa linhas ao arquivo", () => {
    const log = makeLog(path.join(dir, "app.log"));

    log.write("primeira");
    log.write("segunda");

    expect(fs.readFileSync(path.join(dir, "app.log"), "utf8")).toBe("primeira\nsegunda\n");
  });

  it("cria a pasta de logs se ela não existe", () => {
    const file = path.join(dir, "fundo", "logs", "app.log");

    makeLog(file).write("oi");

    expect(fs.existsSync(file)).toBe(true);
  });

  it("passando de 5 MB, gira para app.log.1 e começa um arquivo novo", () => {
    const log = makeLog(path.join(dir, "app.log"));
    const line = "x".repeat(1024 * 1024 - 1); // 1 MB com a quebra de linha

    for (let i = 0; i < 6; i += 1) {
      log.write(line); // poucas escritas grandes: a de 6144 linhas estourava o tempo no Windows
    }

    expect(fs.existsSync(path.join(dir, "app.log"))).toBe(true);
    expect(fs.existsSync(path.join(dir, "app.log.1"))).toBe(true);
    expect(fs.statSync(path.join(dir, "app.log")).size).toBeLessThan(5 * 1024 * 1024);
  });

  it("se a rotação falha (arquivo preso no Windows), continua gravando em vez de calar o log", () => {
    const file = path.join(dir, "app.log");
    const log = makeLog(file, { maxBytes: 100, keep: 2 });
    vi.spyOn(fs, "renameSync").mockImplementation(() => {
      throw Object.assign(new Error("EBUSY"), { code: "EBUSY" });
    });

    for (let i = 0; i < 10; i += 1) {
      log.write("z".repeat(49)); // 50 bytes: passa de 100 depois de 2 linhas
    }

    const lines = fs.readFileSync(file, "utf8").trim().split("\n");
    expect(lines).toHaveLength(10); // nada se perdeu
    expect(fs.existsSync(`${file}.1`)).toBe(false);
  });

  it("depois que a rotação volta a funcionar, gira normalmente", () => {
    const file = path.join(dir, "app.log");
    const log = makeLog(file, { maxBytes: 100, keep: 2 });
    const spy = vi.spyOn(fs, "renameSync").mockImplementationOnce(() => {
      throw Object.assign(new Error("EBUSY"), { code: "EBUSY" });
    });
    for (let i = 0; i < 4; i += 1) {
      log.write("a".repeat(49));
    }
    spy.mockRestore();

    log.write("b".repeat(300 * 1024)); // passa do limite de nova tentativa
    log.write("c");

    expect(fs.existsSync(`${file}.1`)).toBe(true);
  });

  it("guarda no máximo 5 arquivos antigos e apaga o mais antigo", () => {
    const log = makeLog(path.join(dir, "app.log"), { maxBytes: 100, keep: 5 });

    for (let i = 0; i < 40; i += 1) {
      log.write(`${String(i).padStart(2, "0")}${"y".repeat(48)}`); // 50 bytes: 2 linhas por arquivo
    }

    const files = fs.readdirSync(dir).sort();
    expect(files).toEqual([
      "app.log",
      "app.log.1",
      "app.log.2",
      "app.log.3",
      "app.log.4",
      "app.log.5",
    ]);
    // O mais recente fica em app.log; o .5 é o mais antigo que sobrou.
    expect(fs.readFileSync(path.join(dir, "app.log"), "utf8")).toContain("39");
    expect(fs.readFileSync(path.join(dir, "app.log.5"), "utf8")).not.toContain("00y");
  });

  it("retoma o tamanho de um arquivo que já existia (reinício do app)", () => {
    const file = path.join(dir, "app.log");
    fs.writeFileSync(file, "z".repeat(90));
    const log = makeLog(file, { maxBytes: 100, keep: 2 });

    log.write("w".repeat(30));

    expect(fs.existsSync(`${file}.1`)).toBe(true);
    expect(fs.readFileSync(file, "utf8")).toBe(`${"w".repeat(30)}\n`);
  });
});

describe("Logs", () => {
  const fixed = (): Date => new Date("2026-11-19T12:00:00.000Z");

  it("grava app.log e backend.log em arquivos separados", () => {
    const logs = makeLogs(dir, { now: fixed });

    logs.info("app iniciado");
    logs.backend("stdout", "uvicorn no ar");

    expect(fs.readFileSync(path.join(dir, "app.log"), "utf8")).toBe(
      "2026-11-19T12:00:00.000Z INFO app iniciado\n",
    );
    expect(fs.readFileSync(path.join(dir, "backend.log"), "utf8")).toBe(
      "2026-11-19T12:00:00.000Z stdout uvicorn no ar\n",
    );
  });

  it("a linha com o token sai redigida nos dois logs", () => {
    const logs = makeLogs(dir, { now: fixed });
    logs.addSecret("tok-123-secreto");

    logs.info("iniciando com tok-123-secreto");
    logs.backend("stderr", "GET / Authorization: Bearer tok-123-secreto");

    const all =
      fs.readFileSync(path.join(dir, "app.log"), "utf8") +
      fs.readFileSync(path.join(dir, "backend.log"), "utf8");
    expect(all).not.toContain("tok-123-secreto");
    expect(all).toContain("***");
  });

  it("troca caracteres de controle por espaço: a saída do filho não forja linhas de log", () => {
    const logs = makeLogs(dir, { now: fixed });

    logs.backend("stdout", "linha\rINFO falsa\u001b[2Jcom\u0000controle");

    const written = fs.readFileSync(path.join(dir, "backend.log"), "utf8");
    expect(written.split("\n").filter((l) => l !== "")).toHaveLength(1);
    const body = written.slice(0, -1); // sem a quebra de linha que termina o registro
    const hasControl = Array.from(body).some((char) => {
      const code = char.charCodeAt(0);
      return code < 32 || code === 127;
    });
    expect(hasControl).toBe(false);
  });

  it("nunca lança, mesmo com a pasta de logs indisponível (B6)", () => {
    const logs = makeLogs(dir, { now: fixed });
    fs.rmSync(dir, { recursive: true, force: true });

    expect(() => {
      logs.info("depois que o disco sumiu");
      logs.backend("stderr", "idem");
    }).not.toThrow();
  });

  it("registra erros com o nível ERROR", () => {
    const logs = makeLogs(dir, { now: fixed });

    logs.error("backend_start_timeout");

    expect(fs.readFileSync(path.join(dir, "app.log"), "utf8")).toContain(
      "ERROR backend_start_timeout",
    );
  });
});
