import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Rede de segurança textual do instalador e do desinstalador: o teste real é a VM (F2-T17).
const script = readFileSync(resolve(__dirname, "installer.nsh"), "utf8");

describe("installer.nsh", () => {
  it("define os macros lidos pelo electron-builder", () => {
    expect(script).toMatch(/!macro customInit/);
    expect(script).toMatch(/!macro customWelcomePage/);
    expect(script).toMatch(/!macro customInstall/);
    expect(script).toMatch(/!macro customCheckAppRunning/);
  });

  it("nunca apaga a pasta de dados do usuário", () => {
    expect(script).not.toMatch(/RMDir\s+\/r\s+"?\$APPDATA/);
  });

  it("fecha o app e o servidor antes de sobrescrever", () => {
    expect(script).toMatch(/taskkill[^\n]*autochannel-server\.exe/);
    expect(script).toMatch(/taskkill[^\n]*\$\{PRODUCT_FILENAME\}\.exe/);
  });

  it("chama o reparo sem argumentos que o CLI não aceita", () => {
    expect(script).toMatch(/autochannel-server\.exe" --repair/);
    expect(script).not.toMatch(/autochannel-server\.exe" --repair[^\n]*--data-dir/);
  });
});

describe("desinstalador (F2-T13a)", () => {
  // Trecho compilado só no desinstalador (depois do `!else` do BUILD_UNINSTALLER).
  const uninstaller = script.slice(script.indexOf("!else"));

  it("compila os macros de desinstalação só no ramo do desinstalador", () => {
    expect(uninstaller).toMatch(/!macro customUnInit/);
    expect(uninstaller).toMatch(/!macro customUnWelcomePage/);
    expect(uninstaller).toMatch(/Call un\.AcStopRunningApp/);
  });

  it("começa com 'manter dados' e a página oferece as duas escolhas", () => {
    expect(uninstaller).toMatch(/StrCpy \$AcRemoveData "0"/);
    expect(uninstaller).toContain("Manter meus dados");
    expect(uninstaller).toContain("Remover tudo");
  });

  it("só a escolha explícita na página muda para 'remover'", () => {
    const setsRemove = uninstaller.match(/StrCpy \$AcRemoveData "1"/g) ?? [];
    expect(setsRemove).toHaveLength(1);
    const leave = uninstaller.slice(uninstaller.indexOf("Function un.AcDataLeave"));
    expect(leave).toMatch(/StrCpy \$AcRemoveData "1"/);
  });

  it("o modo silencioso nunca mostra a página de escolha", () => {
    const show = uninstaller.slice(
      uninstaller.indexOf("Function un.AcDataShow"),
      uninstaller.indexOf("Function un.AcDataLeave"),
    );
    expect(show).toMatch(/\$\{If\} \$\{Silent\}\s+Abort/);
  });

  it("consolida o WAL com o comando checkpoint antes de remover qualquer coisa", () => {
    expect(uninstaller).toMatch(
      /autochannel-server\.exe" checkpoint --data-dir "\$APPDATA\\Auto-Channel\\data"/,
    );
  });
});
