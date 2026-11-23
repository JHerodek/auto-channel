import fs from "node:fs";
import path from "node:path";

const MAX_BYTES = 5 * 1024 * 1024;
const KEEP = 5;
// Se a rotação falha (arquivo aberto em outro programa, antivírus), só tenta de novo depois de
// o arquivo crescer isto: o log continua sendo gravado e não se refaz o rename a cada linha.
const ROTATE_RETRY_BYTES = 256 * 1024;

/**
 * Formas em que um segredo pode aparecer num log: literal, codificado em URL (`+/=` viram `%2B…`)
 * e escapado em JSON (`\/`, `\"`). Chaves em base64 têm esses caracteres.
 */
function secretForms(secret: string): string[] {
  if (secret === "") {
    return [];
  }
  const forms = [
    secret,
    encodeURIComponent(secret),
    JSON.stringify(secret).slice(1, -1),
    secret.replaceAll("/", "\\/"),
  ];
  return [...new Set(forms)].filter((form) => form !== "");
}

/**
 * Tira dos textos de log o que dá acesso à API local: os segredos conhecidos (o token da
 * instância), qualquer `Bearer …` e o valor do cookie `ac_token`.
 */
export function redact(line: string, secrets: readonly string[] = []): string {
  let out = line;
  for (const secret of secrets) {
    for (const form of secretForms(secret)) {
      out = out.split(form).join("***");
    }
  }
  return out
    .replace(/Bearer\s+[A-Za-z0-9._~+/=-]+/gi, "Bearer ***")
    .replace(/ac_token=[^;\s]+/g, "ac_token=***");
}

/** Troca caracteres de controle por espaço: a saída do filho não forja linhas nem mexe no terminal. */
export function sanitize(text: string): string {
  let out = "";
  for (const char of text) {
    const code = char.charCodeAt(0);
    out += code < 32 || code === 127 ? " " : char;
  }
  return out;
}

export interface RotatingLogOptions {
  maxBytes?: number;
  /** Quantos arquivos antigos (`.1` a `.N`) guardar. */
  keep?: number;
}

/**
 * Arquivo de log que gira ao passar de `maxBytes`: `app.log` → `.1` → … → `.N` (o mais antigo sai).
 * Mantém o arquivo aberto (uma abertura só, não uma por linha) e nunca para de gravar se a rotação
 * falhar: o `app.log` apenas passa do limite até a próxima tentativa.
 */
export class RotatingLog {
  private size: number;
  private fd: number | undefined;
  private retryRotateAt = 0;
  private readonly maxBytes: number;
  private readonly keep: number;

  constructor(
    private readonly file: string,
    options: RotatingLogOptions = {},
  ) {
    this.maxBytes = options.maxBytes ?? MAX_BYTES;
    this.keep = options.keep ?? KEEP;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    this.size = fs.existsSync(file) ? fs.statSync(file).size : 0;
  }

  write(line: string): void {
    const data = `${line}\n`;
    const bytes = Buffer.byteLength(data);
    if (this.size > 0 && this.size + bytes > this.maxBytes && this.size >= this.retryRotateAt) {
      this.tryRotate();
    }
    fs.writeSync(this.openFd(), data);
    this.size += bytes;
  }

  /** Fecha o arquivo (o próximo `write` reabre). Os testes usam para liberar a pasta. */
  close(): void {
    if (this.fd !== undefined) {
      fs.closeSync(this.fd);
      this.fd = undefined;
    }
  }

  private openFd(): number {
    this.fd ??= fs.openSync(this.file, "a");
    return this.fd;
  }

  private tryRotate(): void {
    this.close();
    try {
      this.rotate();
      this.retryRotateAt = 0;
    } catch {
      this.retryRotateAt = this.size + ROTATE_RETRY_BYTES;
    }
  }

  private rotate(): void {
    const oldest = `${this.file}.${String(this.keep)}`;
    if (fs.existsSync(oldest)) {
      fs.unlinkSync(oldest);
    }
    for (let i = this.keep - 1; i >= 1; i -= 1) {
      const from = `${this.file}.${String(i)}`;
      if (fs.existsSync(from)) {
        fs.renameSync(from, `${this.file}.${String(i + 1)}`);
      }
    }
    fs.renameSync(this.file, `${this.file}.1`);
    this.size = 0;
  }
}

export interface LogsOptions extends RotatingLogOptions {
  now?: () => Date;
}

/** Os dois logs do app: `app.log` (processo principal) e `backend.log` (saída do backend). */
export class Logs {
  private readonly app: RotatingLog;
  private readonly backendLog: RotatingLog;
  private readonly secrets: string[] = [];
  private readonly now: () => Date;

  constructor(dir: string, options: LogsOptions = {}) {
    this.app = new RotatingLog(path.join(dir, "app.log"), options);
    this.backendLog = new RotatingLog(path.join(dir, "backend.log"), options);
    this.now = options.now ?? ((): Date => new Date());
  }

  close(): void {
    this.app.close();
    this.backendLog.close();
  }

  /** Registra um segredo (o token) que nunca pode aparecer nos arquivos. */
  addSecret(secret: string): void {
    if (secret !== "") {
      this.secrets.push(secret);
    }
  }

  info(message: string): void {
    this.safely(this.app, `INFO ${message}`);
  }

  error(message: string): void {
    this.safely(this.app, `ERROR ${message}`);
  }

  backend(stream: "stdout" | "stderr", line: string): void {
    this.safely(this.backendLog, `${stream} ${line}`);
  }

  /** Log é auxiliar: disco cheio ou pasta apagada nunca podem derrubar o app. */
  private safely(target: RotatingLog, text: string): void {
    try {
      target.write(this.format(text));
    } catch {
      // Sem como registrar a falha do próprio log.
    }
  }

  private format(text: string): string {
    return redact(sanitize(`${this.now().toISOString()} ${text}`), this.secrets);
  }
}
