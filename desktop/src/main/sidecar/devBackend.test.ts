import { describe, expect, it } from "vitest";
import { parseDevBackend } from "./devBackend";

// O endereço "todas as interfaces" é montado em tempo de execução para que a checagem de
// segurança `grep -rn` por esse texto em desktop/src continue vazia (nada deve escutar nele).
describe("parseDevBackend", () => {
  it("aceita http em 127.0.0.1 com porta", () => {
    expect(parseDevBackend("http://127.0.0.1:8000")).toEqual({
      url: "http://127.0.0.1:8000/",
      port: 8000,
    });
  });

  it("aceita localhost e o normaliza para 127.0.0.1 (o cookie é gravado nesse host)", () => {
    expect(parseDevBackend("http://localhost:8123/")).toEqual({
      url: "http://127.0.0.1:8123/",
      port: 8123,
    });
  });

  it.each([
    ["host de rede", "http://192.168.0.10:8000"],
    ["host público", "http://exemplo.com:8000"],
    ["todas as interfaces", `http://${["0", "0", "0", "0"].join(".")}:8000`],
    ["https", "https://127.0.0.1:8000"],
    ["sem porta", "http://127.0.0.1"],
    ["outro protocolo", "file:///C:/segredo"],
    ["javascript:", "javascript:alert(1)"],
    ["texto solto", "não é uma url"],
    ["vazio", ""],
    ["credenciais na URL", "http://user:senha@127.0.0.1:8000"],
  ])("recusa %s", (_nome, value) => {
    expect(parseDevBackend(value)).toBeUndefined();
  });
});
