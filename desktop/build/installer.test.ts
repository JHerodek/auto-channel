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

  it("o instalador nunca apaga dados do usuário", () => {
    const installerPart = script.slice(0, script.indexOf("!else"));
    expect(installerPart).not.toMatch(/RMDir\s+\/r/);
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

describe("remover tudo (F2-T13b)", () => {
  const uninstaller = script.slice(script.indexOf("!else"));
  const macro = uninstaller.slice(
    uninstaller.indexOf("!macro customUnInstall"),
    uninstaller.indexOf("!macroend", uninstaller.indexOf("!macro customUnInstall")),
  );

  it("o macro de remoção existe só no desinstalador", () => {
    expect(macro).toMatch(/!macro customUnInstall/);
  });

  it("nunca apaga sem a escolha explícita e fora do modo silencioso", () => {
    expect(macro).toMatch(/\$\{If\} \$AcRemoveData == "1"/);
    expect(macro).toMatch(/\$\{AndIfNot\} \$\{Silent\}/);
  });

  it("todo RMDir /r de dados vem depois da confirmação, do backup e do 'Quit' de recusa", () => {
    const confirm = macro.indexOf("IDYES +2");
    const backup = macro.indexOf('autochannel-server.exe" backup');
    expect(confirm).toBeGreaterThan(0);
    expect(backup).toBeGreaterThan(confirm);
    const rmdirs = [...macro.matchAll(/RMDir\s+\/r/g)].map((m) => m.index ?? -1);
    expect(rmdirs.length).toBeGreaterThanOrEqual(2);
    for (const at of rmdirs) {
      expect(at).toBeGreaterThan(backup);
    }
  });

  it("o backup vai para Documentos e falha interrompe antes da limpeza", () => {
    expect(macro).toContain("$DOCUMENTS\\Auto-Channel\\backups-desinstalacao");
    const failure = macro.indexOf("Não foi possível criar o backup");
    const firstRmdir = macro.search(/RMDir\s+\/r/);
    expect(failure).toBeGreaterThan(0);
    expect(firstRmdir).toBeGreaterThan(failure);
  });

  it("avisa sobre as credenciais antes de apagar", () => {
    expect(macro).toContain("NÃO guarda as suas chaves de API");
  });

  it("nunca usa RMDir /r com variável que pode estar vazia", () => {
    expect(macro).toMatch(/\$\{If\} \$APPDATA != ""/);
    expect(macro).toMatch(/\$\{If\} \$LOCALAPPDATA != ""/);
  });
});

describe("revisão de segurança do desinstalador (F2-T13b)", () => {
  const uninstaller = script.slice(script.indexOf("!else"));
  const macro = uninstaller.slice(
    uninstaller.indexOf("!macro customUnInstall"),
    uninstaller.indexOf("!macroend", uninstaller.indexOf("!macro customUnInstall")),
  );

  it("nunca oferece apagar sem backup", () => {
    expect(macro).not.toContain("Continuar e apagar");
    expect(script).not.toContain("Continuar e apagar");
  });

  it("recusa --delete-app-data na entrada do instalador e do desinstalador", () => {
    expect(script).toMatch(/!macro AcRefuseDeleteAppDataFlag/);
    expect(script).toMatch(/!macro customInit\s+!insertmacro AcRefuseDeleteAppDataFlag/);
    expect(uninstaller).toMatch(/!macro customUnInit\s+!insertmacro AcRefuseDeleteAppDataFlag/);
    expect(script).toMatch(/SetErrorLevel 2/);
  });

  it("só apaga na instalação por usuário", () => {
    expect(macro).toMatch(/\$installMode != "CurrentUser"/);
  });

  it("copia os backups do próprio app antes da limpeza", () => {
    const copy = macro.indexOf("Auto-Channel\\backups\\*.*");
    const firstRmdir = macro.search(/RMDir\s+\/r/);
    expect(copy).toBeGreaterThan(0);
    expect(copy).toBeLessThan(firstRmdir);
  });

  it("o WAL é consolidado antes da escolha, na seção (app já fechado)", () => {
    const checkpoint = macro.indexOf("checkpoint --data-dir");
    const choice = macro.indexOf('$AcRemoveData == "1"');
    expect(checkpoint).toBeGreaterThan(0);
    expect(checkpoint).toBeLessThan(choice);
  });
});

describe("Modificar e parâmetros silenciosos (F2-T10b)", () => {
  const installerPart = script.slice(0, script.indexOf("!else"));
  const initMacro = installerPart.slice(
    installerPart.indexOf("!macro customInit"),
    installerPart.indexOf("!macroend", installerPart.indexOf("!macro customInit")),
  );
  const installMacro = installerPart.slice(
    installerPart.indexOf("!macro customInstall"),
    installerPart.indexOf("!macroend", installerPart.indexOf("!macro customInstall")),
  );

  it("registra 'Modificar' apontando para a cópia do instalador em /maintenance", () => {
    expect(installMacro).toMatch(
      /"ModifyPath" '"\$INSTDIR\\setup-cache\\AutoChannel-Setup\.exe" \/maintenance'/,
    );
    expect(installMacro).toMatch(/"NoModify" 0/);
  });

  it("não copia o instalador sobre a própria cópia", () => {
    expect(installMacro).toMatch(/\$\{StrContains\} \$R7 "setup-cache" "\$EXEPATH"/);
    expect(installMacro).toMatch(/CopyFiles \/SILENT "\$EXEPATH"/);
  });

  it("aceita /repair, /uninstall e /keepdata na entrada", () => {
    expect(initMacro).toContain('"/repair"');
    expect(initMacro).toContain('"/uninstall"');
    // /keepdata é o padrão: aceito sem efeito (documentado no próprio macro).
    expect(initMacro).toContain("/keepdata");
  });

  it("/uninstall roda o desinstalador em silêncio, mantendo os dados, e encerra", () => {
    const uninstall = initMacro.slice(initMacro.indexOf('"/uninstall"'));
    expect(uninstall).toMatch(
      /ExecWait '"\$AcExistingDir\\\$\{UNINSTALL_FILENAME\}" \/S \/currentuser'/,
    );
    expect(uninstall).toMatch(/Quit/);
    expect(initMacro).not.toMatch(/RMDir/);
  });
});
