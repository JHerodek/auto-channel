# F2, App desktop (parte 2): instalador customizado, reparo, desinstalação, componentes, assinatura, VM e manual

> Leia primeiro [README.md](README.md), o aviso de nomes e as **decisões de desenho** de [F2-1](F2-1-electron-e-backend.md). Tarefas: F2-T10a a F2-T18. Pressupõe F2-T01 a F2-T09 concluídas.
>
> **Regras desta parte:**
> - NSIS é difícil de depurar: **um macro por vez**, sempre rodando `pnpm dist` e instalando no seu PC (ou na VM, T17) para ver o resultado. Antes de escrever, **leia os modelos reais** do electron-builder instalado: `desktop/node_modules/app-builder-lib/templates/nsis/` (`installer.nsi`, `uninstaller.nsh`, `include/`) — os nomes `INSTALL_REGISTRY_KEY`, `UNINSTALL_REGISTRY_KEY`, `APP_EXECUTABLE_FILENAME`, `PRODUCT_NAME`, `UNINSTALL_FILENAME` vêm de lá. Confirme também no Context7 (`/electron-userland/electron-builder`, página NSIS). Os blocos NSIS abaixo são **esboços**; se o modelo real divergir, vale o modelo real.
> - Macros que o electron-builder aceita em `installer.nsh`: `customHeader`, `preInit`, `customInit`, `customUnInit`, `customInstall`, `customUnInstall`, `customRemoveFiles`, `customInstallMode`, `customWelcomePage`, `customUnWelcomePage`, `customUnInstallSection`. Mudanças em `customUnInstall` só valem **depois da próxima instalação** (o desinstalador usado é o da versão já instalada).
> - **Dados do usuário são sagrados:** `--repair` e o instalador de reparo **nunca** apagam nem alteram linhas do banco, assets, backups ou configurações. A única exceção é "Remover tudo" (T13b), com backup e confirmação.
> - **Ação do usuário** aparece em todo passo que precisa de VM, assinatura ou GitHub Releases. O executor **não** faz push, tag ou envio a serviços externos.
> - Peça revisão ao `security-auditor` em T11, T13b e T15 (caminhos, apagar pastas, download de binários).

---

### F2-T10a · NSIS customizado: página de manutenção (Reparar / Desinstalar)
**Branch:** `feat/f2-t10a-nsis-maintenance` · **Tempo:** ~6 h (6 passos) · **Depende de:** F2-T09
**Leia antes:** a nota de NSIS acima, ADR-011, `desktop/electron-builder.yml`, `desktop/build/installer.nsh` (novo).
**Resultado observável:** executar o instalador com o app **já instalado** mostra uma página "Auto-Channel já está instalado" com **Atualizar/Reinstalar**, **Reparar** e **Desinstalar**; num PC limpo vai direto para a instalação.

**Passo 1 — Detectar instalação existente (arquivo: `desktop/build/installer.nsh`; ~60 min)**
```nsis
!include nsDialogs.nsh
!include LogicLib.nsh
!include FileFunc.nsh

Var AcExisting          ; 1 se já instalado
Var AcExistingDir       ; pasta da instalação existente
Var AcChoice            ; "install" | "repair" | "uninstall"

!macro customInit
  StrCpy $AcExisting "0"
  StrCpy $AcChoice "install"
  ReadRegStr $AcExistingDir HKCU "${INSTALL_REGISTRY_KEY}" "InstallLocation"
  ${If} $AcExistingDir != ""
  ${AndIf} ${FileExists} "$AcExistingDir\${APP_EXECUTABLE_FILENAME}"
    StrCpy $AcExisting "1"
  ${EndIf}
!macroend
```
(Confirme no modelo se a chave `InstallLocation` é gravada em `HKCU`/`SHELL_CONTEXT` e o nome do valor.)
**Verifique:** `pnpm dist` compila o instalador sem erro de NSIS (`makensis` imprime `Total size` no log).
Se falhar: `Unknown variable/constant` → o nome da constante mudou; procure-a em `templates/nsis/`.

**Passo 2 — A página de manutenção (mesmo arquivo; ~120 min)**
Páginas customizadas entram pelo macro `customWelcomePage` (executado antes das páginas padrão do instalador):
```nsis
!macro customWelcomePage
  Page custom AcMaintenanceShow AcMaintenanceLeave
!macroend

Function AcMaintenanceShow
  ${If} $AcExisting != "1"
    Abort                                  ; PC limpo: pula a página
  ${EndIf}
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 24u "O Auto-Channel já está instalado em:$\r$\n$AcExistingDir"
  Pop $0
  ${NSD_CreateRadioButton} 0 36u 100% 12u "Atualizar ou reinstalar (mantém seus dados)"
  Pop $R1
  ${NSD_CreateRadioButton} 0 52u 100% 12u "Reparar (reinstala os arquivos do programa e verifica o banco; não apaga nada)"
  Pop $R2
  ${NSD_CreateRadioButton} 0 68u 100% 12u "Desinstalar"
  Pop $R3
  ${NSD_Check} $R1
  nsDialogs::Show
FunctionEnd

Function AcMaintenanceLeave
  ${NSD_GetState} $R2 $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $AcChoice "repair"
  ${EndIf}
  ${NSD_GetState} $R3 $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $AcChoice "uninstall"
    ExecWait '"$AcExistingDir\${UNINSTALL_FILENAME}" /currentuser'
    Quit                                    ; encerra o instalador depois de chamar o desinstalador
  ${EndIf}
FunctionEnd
```
Os `$R1..$R3` precisam sobreviver entre as funções: se o NSIS reclamar, guarde os *handles* em variáveis `Var` dedicadas. `Reparar` e `Atualizar` seguem para a instalação normal (que **sobrescreve** os arquivos do programa e **preserva** `%APPDATA%\Auto-Channel`).
**Verifique:** `pnpm dist` compila; instale uma vez, rode o instalador **de novo** → aparece a página com as 3 opções; "Desinstalar" chama o desinstalador; "Atualizar" conclui sem apagar `%APPDATA%\Auto-Channel`.

**Passo 3 — Fechar o app antes de sobrescrever (arquivo: `desktop/build/installer.nsh`; ~60 min)**
Antes de copiar arquivos, o instalador precisa parar o app **e** o backend (senão `autochannel-server.exe` bloqueia a sobrescrita). Macro `customInstall` não serve (roda depois); use `customCheckAppRunning` se existir no modelo ou `customInit` + `nsExec`:
```nsis
!macro AcStopApp
  nsExec::Exec 'taskkill /F /T /IM "${APP_EXECUTABLE_FILENAME}"'
  nsExec::Exec 'taskkill /F /T /IM "autochannel-server.exe"'
  Sleep 1500
!macroend
```
Chame `!insertmacro AcStopApp` **só** quando `$AcExisting == "1"` e depois da escolha do usuário (no `AcMaintenanceLeave`). O `taskkill /F` é o plano B; o ideal é pedir `POST /api/v1/system/shutdown` (não dá no NSIS): aceite o `taskkill` mas garanta o *checkpoint* do WAL no T13a.
**Verifique:** com o app aberto, rodar o instalador de novo e escolher "Atualizar" **não** falha com "arquivo em uso".

**Passo 4 — Reparar dispara o `--repair` (arquivo: `desktop/build/installer.nsh`; ~45 min)**
No macro `customInstall` (depois de copiar os arquivos): se `$AcChoice == "repair"` **ou** `$AcExisting == "1"`:
```nsis
!macro customInstall
  ${If} $AcExisting == "1"
    nsExec::ExecToLog '"$INSTDIR\resources\backend\autochannel-server.exe" --repair --data-dir "$APPDATA\Auto-Channel\data"'
    Pop $0
    ${If} $0 != "0"
      MessageBox MB_ICONEXCLAMATION "O reparo terminou com avisos (código $0). Abra o Auto-Channel e veja Configurações › Sobre › Diagnóstico."
    ${EndIf}
  ${EndIf}
!macroend
```
(O `--repair` real é o T11; até lá, devolve 0 com a mensagem provisória do T02.) O código de saída: 0 ok, 1 avisos, 2 precisa de atenção (T11).
**Verifique:** instalar sobre instalação existente → no log do instalador (`%TEMP%`) aparece a linha do `--repair`.

**Passo 5 — Teste automatizado do roteiro NSIS (arquivo: `desktop/build/installer.test.ts`; ~40 min)**
Teste de texto (Vitest): lê `installer.nsh` e afirma que (a) os macros `customInit`, `customWelcomePage`, `customInstall` existem, (b) **não** contém `RMDir /r "$APPDATA` fora do bloco do T13b (guarda para "nunca apagar dados"), (c) contém `taskkill` para os 2 executáveis. É só uma rede de segurança; o teste real é a VM (T17).
**Verifique:** `pnpm test -- installer` → verde.

**Passo 6 — Fechamento (~20 min)**
Gate do desktop · **Ação do usuário:** rodar a sequência instalar → rodar de novo → escolher cada opção (anote o que viu) · marcar `- [x] **F2-T10a**` · commit: `feat(installer): página de manutenção (reparar/desinstalar) e parada segura do app`.

---

### F2-T10b · "Modificar" em Aplicativos instalados + parâmetros silenciosos
**Branch:** `feat/f2-t10b-nsis-silent-modify` · **Tempo:** ~5 h (5 passos) · **Depende de:** F2-T10a
**Leia antes:** a nota de NSIS acima; documentação do NSIS (`${GetParameters}`, `${GetOptions}` de `FileFunc.nsh`); chave `Uninstall` do Windows (`ModifyPath`, `NoModify`).
**Resultado observável:** em **Configurações › Aplicativos instalados › Auto-Channel** há o botão **Modificar** que abre a página de manutenção; o instalador aceita `/S`, `/repair`, `/uninstall` e `/keepdata`.

**Passo 1 — Guardar uma cópia do instalador (arquivo: `desktop/build/installer.nsh`; ~50 min)**
No `customInstall`, copie o próprio instalador para a pasta da instalação, para a manutenção funcionar depois (o desinstalador sozinho não reinstala arquivos):
```nsis
CreateDirectory "$INSTDIR\setup-cache"
CopyFiles /SILENT "$EXEPATH" "$INSTDIR\setup-cache\AutoChannel-Setup.exe"
```
Ele ocupa ~400 MB: **peça confirmação ao usuário** antes de decidir (alternativa: não guardar e fazer "Modificar" abrir a página de baixar o instalador do GitHub). Documente a escolha no relatório.
**Verifique:** depois de instalar, `Test-Path "$env:LOCALAPPDATA\Programs\Auto-Channel\setup-cache\AutoChannel-Setup.exe"` → `True`.

**Passo 2 — Registrar o "Modificar" (arquivo: `desktop/build/installer.nsh`; ~40 min)**
```nsis
WriteRegStr   SHELL_CONTEXT "${UNINSTALL_REGISTRY_KEY}" "ModifyPath" '"$INSTDIR\setup-cache\AutoChannel-Setup.exe" /maintenance'
WriteRegDWORD SHELL_CONTEXT "${UNINSTALL_REGISTRY_KEY}" "NoModify" 0
```
`/maintenance` faz o instalador abrir direto na página do T10a (variável `$AcForceMaintenance` lida no `customInit`).
**Verifique:** em Aplicativos instalados, o menu "…" do Auto-Channel mostra **Modificar**; clicar abre a página de manutenção.

**Passo 3 — Parâmetros silenciosos (arquivo: `desktop/build/installer.nsh`; ~80 min)**
```nsis
!macro customInit
  ${GetParameters} $R0
  ${GetOptions} $R0 "/repair" $R1
  ${IfNot} ${Errors}
    StrCpy $AcChoice "repair"
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/uninstall" $R1
  ${IfNot} ${Errors}
    StrCpy $AcChoice "uninstall"
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/keepdata" $R1
  ${IfNot} ${Errors}
    StrCpy $AcKeepData "1"
  ${EndIf}
  ClearErrors
!macroend
```
Tabela de comportamento (com `/S`, o `${Silent}` do NSIS é verdadeiro e **nenhuma página aparece**):

| Comando | Efeito |
|---|---|
| `Setup.exe /S` | instala ou atualiza em silêncio; **mantém** dados |
| `Setup.exe /S /repair` | reinstala arquivos + `--repair` em silêncio |
| `Setup.exe /S /uninstall /keepdata` | desinstala mantendo dados |
| `Setup.exe /S /uninstall` | desinstala mantendo dados (**padrão seguro**; apagar tudo exige o fluxo interativo do T13b) |

Regra: **modo silencioso nunca remove dados.**
**Verifique:** `Setup.exe /S /repair` (numa instalação existente) retorna `0` e o app continua funcionando; `Setup.exe /S /uninstall /keepdata` remove o programa e deixa `%APPDATA%\Auto-Channel`.

**Passo 4 — Teste de texto e tabela (arquivo: `desktop/build/installer.test.ts`; ~30 min)**
Estenda o teste do T10a: o `.nsh` contém as 3 opções de linha de comando e o `WriteRegStr ... ModifyPath`; **não** existe caminho de código em que `${Silent}` leva a `RMDir /r` de dados (busque por `RMDir /r` e confirme que só aparece no bloco protegido por `$AcRemoveData == "1"`).
**Verifique:** `pnpm test -- installer` → verde.

**Passo 5 — Fechamento (~20 min)**
Gate do desktop · **Ação do usuário:** testar os 4 comandos da tabela e o botão Modificar · documentar os parâmetros em `docs/guias/instalacao-desktop.md` (tabela acima) · marcar `- [x] **F2-T10b**` · commit: `feat(installer): botão Modificar e parâmetros silenciosos (/S, /repair, /uninstall, /keepdata)`.

---

### F2-T11 · `--repair`: integridade, WAL, migrações, locks, caches e log
**Branch:** `feat/f2-t11-repair` · **Tempo:** ~8 h (7 passos) · **Depende de:** F2-T02, F2-T10a
**Leia antes:** `docs/ARQUITETURA.md` §3.2 (`repair/`), §8.1; `docs/plano/F2-1-electron-e-backend.md` (T02: entrypoint e dados). Documentação do SQLite: `PRAGMA integrity_check`, `PRAGMA wal_checkpoint`.
**Resultado observável:** `autochannel-server.exe --repair` roda as verificações, escreve `logs/repair-AAAAMMDD-HHMMSS.log` e sai com 0 (ok), 1 (avisos) ou 2 (precisa de atenção); **nunca** altera dados do usuário.

**Passo 1 — Modelo de passos e relatório, função pura (arquivo: `autochannel/repair/report.py`; ~50 min)**
```python
class Status(StrEnum): OK="ok"; FIXED="fixed"; WARN="warn"; ATTENTION="attention"

@dataclass
class StepResult:
    step: str
    status: Status
    message: str            # pt-BR: causa e ação

def exit_code(results: list[StepResult]) -> int:
    if any(r.status is Status.ATTENTION for r in results): return 2
    if any(r.status is Status.WARN for r in results): return 1
    return 0
```
Teste em tabela: só `OK` → 0; um `FIXED` → 0; um `WARN` → 1; `WARN` + `ATTENTION` → 2.
**Verifique:** `uv run pytest tests/unit/repair/test_report.py -q` → verde.

**Passo 2 — Integridade do banco (somente leitura) (arquivo: `autochannel/repair/database.py`; ~70 min)**
`check_integrity(db)`: abre com `file:<caminho>?mode=ro` (URI) e roda `PRAGMA integrity_check`; `ok` → `OK`. Qualquer outra resposta → `ATTENTION` com a mensagem "O banco de dados parece corrompido. Seus dados **não** foram alterados. Restaure um backup em Configurações › Backup" — **não tenta consertar, não apaga, não recria.** Banco inexistente → `OK` ("instalação nova").
Teste com um banco corrompido de fixture (gere sobrescrevendo bytes do meio do arquivo de um banco válido; o arquivo da fixture é criado no teste, não versionado): `ATTENTION`, e o **SHA-256 do arquivo antes e depois é idêntico**.
**Verifique:** `uv run pytest tests/integration/repair/test_database.py -q` → verde.

**Passo 3 — Checkpoint do WAL e migrações (arquivo: `autochannel/repair/database.py`; ~70 min)**
Só se a integridade passou: `PRAGMA wal_checkpoint(TRUNCATE)` (resultado `FIXED` se havia WAL grande) e `alembic upgrade head` (reusa o código do `serve`, T02). Falha de migração → `ATTENTION` ("a atualização do banco falhou; não abra o app; veja o log") **sem** tentar de novo em ciclo. A migração altera o **esquema**, nunca apaga dados de usuário (as migrações do projeto já seguem isso; este passo só as aplica).
Teste: banco numa revisão antiga (fixture com `alembic upgrade <rev anterior>`) → após o reparo está em `head` e **as linhas de teste continuam lá**.
**Verifique:** `uv run pytest tests/integration/repair/test_migrate.py -q` → verde.

**Passo 4 — Locks e PIDs órfãos (arquivo: `autochannel/repair/locks.py`; ~60 min)**
O app grava `data/autochannel.pid` ao iniciar (acrescente em `serve`: PID + hora; removido no desligamento). Reparo: se o arquivo existe e o processo **não existe** (`psutil.pid_exists`) ou não é um `autochannel-server` (compare o nome) → remove o arquivo (`FIXED`); se o processo **existe e é nosso** → `WARN` ("há um Auto-Channel em execução; feche-o antes de reparar") e **não** mexe em nada. Também remove arquivos `*.tmp` e `*-journal` órfãos **somente** na pasta `data/` (nunca dentro de `storage/`).
Testes: PID inexistente → arquivo removido; PID do próprio processo de teste (nome diferente) → removido; processo "nosso" simulado → `WARN` e arquivo intacto.
**Verifique:** `uv run pytest tests/integration/repair/test_locks.py -q` → verde.

**Passo 5 — Caches e pastas (arquivo: `autochannel/repair/caches.py`; ~50 min)**
Recria pastas que faltem (`storage`, `exports`, `backups`, `cache`, `logs`) e **esvazia apenas `data/cache/`** (regenerável; **nada** de `storage/`). Confere que `ffmpeg.exe`/`ffprobe.exe` apontados por `FFMPEG_PATH` existem e rodam `-version` (senão `ATTENTION`: "FFmpeg ausente; reinstale o programa pelo instalador"). Teste: cache esvaziado, `storage` intacto (contagem e SHA-256 dos arquivos iguais antes/depois).
**Verifique:** `uv run pytest tests/integration/repair/test_caches.py -q` → verde.

**Passo 6 — Orquestrador, log e CLI (arquivos: `autochannel/repair/run.py`, `autochannel/cli.py`; ~70 min)**
`run_repair(data_dir) -> int` executa na ordem: pastas → locks → integridade → (se OK) checkpoint + migrações → caches → FFmpeg; **para** em `ATTENTION` de integridade (não segue para migração). Log em `logs/repair-AAAAMMDD-HHMMSS.log` (texto, uma linha por passo: `[ok] integridade: banco íntegro`), mantendo os 20 mais recentes. Atenção/avisos também vão para a saída padrão (o instalador mostra o código). CLI: `autochannel repair [--data-dir X]` e `--repair` (alias do T02; substitui a versão provisória).
Teste ponta a ponta com uma pasta de dados de fixture: reparo de pasta saudável → código 0 e arquivo de log criado; com banco corrompido → código 2 e **SHA-256 do banco inalterado**.
**Verifique:** `uv run pytest tests/integration/repair -q` → todos verdes; `uv run autochannel --repair --data-dir <tmp>` → código 0.

**Passo 7 — Fechamento (~25 min)**
Gate do backend · **prova de que não toca dados:** o teste `test_repair_never_changes_user_data` (hash de `storage/` e do banco antes/depois nos cenários saudável, WAL grande e locks órfãos) está no CI · rebuild do `.exe` (T02) e teste do instalador reparando (T10a) · revisão do `security-auditor` · marcar `- [x] **F2-T11**` · commit: `feat(repair): --repair com integridade, WAL, migrações, locks e caches sem tocar dados`.

---

### F2-T12 · Diagnóstico e reparo no app (Configurações › Sobre) + pacote de diagnóstico
**Branch:** `feat/f2-t12-about-diagnostics` · **Tempo:** ~6 h (5 passos) · **Depende de:** F2-T11
**Leia antes:** `docs/UI-UX.md` (`/settings/about`), `docs/FRONTEND.md` §7 e §9, `audit/service.py` (`redact`, F0-T21).
**Resultado observável:** a tela **Sobre** mostra versão, licença Apache 2.0, autor, avisos de terceiros, e botões **Executar diagnóstico**, **Reparar** e **Gerar pacote de diagnóstico** (zip sem segredos).

**Passo 1 — Diagnóstico somente leitura na API (arquivo: `api/v1/system.py`; ~60 min)**
`POST /api/v1/system/diagnostics` → 202 (job `system.diagnostics`): reusa os passos de leitura do T11 (integridade, versão do esquema, FFmpeg, espaço em disco, tamanho do WAL) **sem** corrigir nada; `GET` devolve `[{step, status, message}]`.
**Verifique:** teste de API: banco saudável → todos `ok`; FFmpeg ausente → um item `attention`.

**Passo 2 — Pacote de diagnóstico sem segredos (arquivo: `autochannel/system/diagnostic_bundle.py`; ~90 min)**
Zip com: versões (app, Python, FFmpeg, SO), resultado do diagnóstico, últimas 2000 linhas de `backend.log` e `app.log`, lista de pastas com tamanhos (sem nomes de arquivos de mídia), configurações **redigidas** (`redact` do F0-T21: remove valores de chaves que casam `secret|token|password|api_?key|dek`), contagem de projetos/produções por estado. **Nunca** inclui: banco, credenciais, KEK, token, textos de roteiro/narração, caminhos com o nome do usuário (substitua o perfil por `%USERPROFILE%` com `str.replace`).
Teste "canário": com a chave `"CANARY-key-123456"` e o token `"CANARY-token-9999"` e o nome de usuário `jmarc` presentes nos logs de entrada, o zip final **não** contém nenhum dos três (varra todos os arquivos do zip).
**Verifique:** `uv run pytest tests/integration/system/test_diagnostic_bundle.py -q` → verde.

**Passo 3 — Reparar pelo app (arquivos: `desktop/src/main/repair.ts`, `desktop/src/shared/ipc.ts`; ~70 min)**
IPC `IPC.repair`: o main (1) confirma com o usuário (`dialog`), (2) `supervisor.stop()`, (3) roda `autochannel-server.exe --repair --data-dir <dados>` via `runTool` (T07), (4) devolve `{exitCode, logPath}` e (5) reinicia o supervisor. Código 2 → a SPA mostra "Reparo precisa da sua atenção" com **Abrir o log** (`shell.showItemInFolder`) e o atalho para **Restaurar backup**. Teste com `runTool` falso: 0/1/2 → mensagens certas; sempre reinicia o supervisor.
**Verifique:** `pnpm test -- repair` → verde.

**Passo 4 — Tela Sobre (arquivos: `frontend/src/features/settings/about/AboutPage.tsx`, teste; ~90 min)**
Rota `/settings/about`: versão (`window.autochannel.version()` ou `GET /api/v1/system/version`), "Licença Apache 2.0" (link para o texto empacotado em `legal/`), autor "jherodek", **Avisos de terceiros** (abre `THIRD_PARTY_NOTICES` renderizado como texto), seção **Diagnóstico e reparo** com os 3 botões e o resultado em lista (ícone **e** texto). No navegador (sem `window.autochannel`) o botão **Reparar** some e aparece a dica "disponível no aplicativo".
**Verifique:** `pnpm lint && pnpm typecheck && pnpm test` (frontend) → verde; `jest-axe` sem violações.

**Passo 5 — Fechamento (~20 min)**
Gates do backend, do frontend e do desktop · revisão do `ui-reviewer` · `# TODO(F2-T18)` manual · marcar `- [x] **F2-T12**` · commit: `feat(about): tela Sobre com diagnóstico, reparo e pacote de diagnóstico sem segredos`.

---

### F2-T13a · Desinstalar: parar processos, checkpoint e escolha "manter dados" / "remover tudo"
**Branch:** `feat/f2-t13a-uninstall` · **Tempo:** ~5 h (5 passos) · **Depende de:** F2-T10a
**Leia antes:** a nota de NSIS acima (`customUnInit`, `customUnInstall`, `customUnWelcomePage`, `customUnInstallSection`); `desktop/build/installer.nsh`.
**Resultado observável:** ao desinstalar, o app e o backend são parados, o WAL é consolidado e o usuário escolhe **Manter meus dados (padrão)** ou **Remover tudo**; nesta tarefa "Remover tudo" **ainda só marca a escolha** (a remoção é o T13b).

**Passo 1 — Comando `checkpoint` (arquivos: `autochannel/cli.py`, `autochannel/repair/database.py`; ~40 min)**
`autochannel checkpoint --data-dir X`: abre o banco, `PRAGMA wal_checkpoint(TRUNCATE)`, sai com 0 (ou 0 se não houver banco). Teste: banco com WAL grande → arquivo `-wal` zerado após o comando.
**Verifique:** `uv run pytest tests/integration/repair/test_checkpoint_cli.py -q` → verde.

**Passo 2 — Parar processos e consolidar (arquivo: `desktop/build/installer.nsh`; ~60 min)**
Macro `customUnInit` (roda ao iniciar o desinstalador):
```nsis
!macro customUnInit
  nsExec::Exec 'taskkill /F /T /IM "${APP_EXECUTABLE_FILENAME}"'
  nsExec::Exec 'taskkill /F /T /IM "autochannel-server.exe"'
  Sleep 1500
  IfFileExists "$APPDATA\Auto-Channel\data\autochannel.db" 0 +2
    nsExec::Exec '"$INSTDIR\resources\backend\autochannel-server.exe" checkpoint --data-dir "$APPDATA\Auto-Channel\data"'
!macroend
```
**Verifique:** desinstalar com o app aberto não falha por "arquivo em uso" e o arquivo `autochannel.db-wal` fica com 0 bytes antes da remoção do programa.

**Passo 3 — Página de escolha (arquivo: `desktop/build/installer.nsh`; ~90 min)**
Via `customUnWelcomePage` (página `nsDialogs` do desinstalador):
```nsis
Var AcRemoveData        ; "0" mantém (padrão) | "1" remove tudo
Var AcKeepData

!macro customUnWelcomePage
  UninstPage custom un.AcDataShow un.AcDataLeave
!macroend

Function un.AcDataShow
  ${If} ${Silent}
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateLabel} 0 0 100% 24u "O que fazer com os seus dados (projetos, vídeos, configurações e credenciais)?"
  Pop $0
  ${NSD_CreateRadioButton} 0 30u 100% 12u "Manter meus dados (recomendado). Posso reinstalar depois e continuar de onde parei."
  Pop $R1
  ${NSD_CreateRadioButton} 0 46u 100% 12u "Remover tudo (apaga projetos, vídeos e credenciais; um backup será oferecido)."
  Pop $R2
  ${NSD_Check} $R1
  nsDialogs::Show
FunctionEnd

Function un.AcDataLeave
  StrCpy $AcRemoveData "0"
  ${NSD_GetState} $R2 $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $AcRemoveData "1"
  ${EndIf}
FunctionEnd
```
**Segurança:** `$AcRemoveData` inicia em `"0"` no `customUnInit` (garanta `StrCpy $AcRemoveData "0"` ali) e **só** a escolha explícita na página o muda; modo silencioso (`${Silent}`) **nunca** chega a `"1"`.
**Verifique:** desinstalar com cada opção compila e roda; com "Manter", `%APPDATA%\Auto-Channel` continua após a desinstalação; (com "Remover tudo", por ora, também continua — o T13b implementa).

**Passo 4 — Testes de texto (arquivo: `desktop/build/installer.test.ts`; ~35 min)**
Acrescente: `AcRemoveData` é inicializado com `"0"` no `customUnInit`; o texto da página contém "Manter meus dados"; nenhum `RMDir /r` aparece antes do T13b (ainda não existe).
**Verifique:** `pnpm test -- installer` → verde.

**Passo 5 — Fechamento (~20 min)**
Gate do desktop e do backend · **Ação do usuário:** desinstalar escolhendo "Manter" e conferir que `%APPDATA%\Auto-Channel` e o banco permanecem · marcar `- [x] **F2-T13a**` · commit: `feat(installer): desinstalação com parada segura, checkpoint do WAL e escolha de manter dados`.

---

### F2-T13b · "Remover tudo": backup antes, aviso de credenciais, limpeza completa
**Branch:** `feat/f2-t13b-remove-all` · **Tempo:** ~6 h (5 passos) · **Depende de:** F2-T13a, F2-T08
**Leia antes:** T08 (`autochannel backup`/`restore`), T13a, `docs/ARQUITETURA.md` §8.1 (desinstalação). **Peça revisão ao `security-auditor`: este é o único código que apaga dados.**
**Resultado observável:** escolher "Remover tudo" faz um backup em `Documentos\Auto-Channel\backups-desinstalacao\`, avisa sobre as credenciais, confirma, e só então apaga `%APPDATA%\Auto-Channel`, chaves do registro e atalhos.

**Passo 1 — CLI de backup offline (arquivo: `autochannel/cli.py`; ~50 min)**
`autochannel backup --data-dir X --out <pasta> [--scope data|full]` cria o zip do T08 **sem subir o servidor** (reusa `create_backup`, com a pasta de saída informada — este comando é local, de linha de comando do próprio usuário, então aceita `--out`; o endpoint HTTP continua sem aceitar caminho). Devolve 0 e imprime o caminho do arquivo.
Teste: o comando cria um zip válido (manifesto confere).
**Verifique:** `uv run pytest tests/integration/backup/test_backup_cli.py -q` → verde.

**Passo 2 — Backup antes de remover (arquivo: `desktop/build/installer.nsh`; ~60 min)**
Em `customUnInstall`, **somente** se `$AcRemoveData == "1"` e **não** `${Silent}`:
```nsis
StrCpy $R5 "$DOCUMENTS\Auto-Channel\backups-desinstalacao"
CreateDirectory "$R5"
nsExec::ExecToLog '"$INSTDIR\resources\backend\autochannel-server.exe" backup --data-dir "$APPDATA\Auto-Channel\data" --out "$R5" --scope data'
Pop $0
${If} $0 != "0"
  MessageBox MB_ICONSTOP|MB_YESNO "Não foi possível criar o backup (código $0). Continuar e apagar tudo mesmo assim?" IDYES +2
  Abort
${EndIf}
```
(Se o usuário disser não, o desinstalador **aborta antes de apagar** qualquer coisa.)
**Verifique:** com "Remover tudo", a pasta de backup recebe um `.zip` válido **antes** de qualquer remoção (confira o horário do zip vs. o da remoção no log).

**Passo 3 — Aviso das credenciais e confirmação dupla (arquivo: `desktop/build/installer.nsh`; ~50 min)**
```nsis
MessageBox MB_ICONEXCLAMATION|MB_YESNO "ATENÇÃO: o backup guarda seus projetos e vídeos, mas NÃO guarda as suas chaves de API e contas conectadas: elas ficam protegidas pelo Windows e serão perdidas. Você precisará digitá-las de novo depois.$\r$\n$\r$\nApagar TODOS os dados do Auto-Channel agora?" IDYES +2
Abort
```
**Verifique:** responder "Não" encerra o desinstalador sem apagar nada.

**Passo 4 — Limpeza (arquivo: `desktop/build/installer.nsh`; ~80 min)**
Somente depois do passo 3, e protegido por `$AcRemoveData == "1"`:
```nsis
${If} $AcRemoveData == "1"
  RMDir /r "$APPDATA\Auto-Channel"                 ; dados, logs, backups internos, kek.bin
  RMDir /r "$LOCALAPPDATA\Auto-Channel"            ; caches do Electron, se existirem
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Auto-Channel"
  DeleteRegKey HKCU "Software\${APP_GUID}"         ; chave de instalação (confira o nome real no modelo)
${EndIf}
```
Atalhos e a entrada em Aplicativos instalados são removidos pelo desinstalador padrão (confirme). **Nunca** use variáveis que possam ficar vazias dentro de `RMDir /r` (um `$APPDATA` vazio apagaria a raiz): antes do `RMDir`, `StrCmp "$APPDATA" "" 0 +2` e `Abort`. **Os backups da pasta `Documentos\Auto-Channel\` ficam** (são o seguro do usuário).
**Verifique:** com "Remover tudo": `Test-Path "$env:APPDATA\Auto-Channel"` → `False`; `Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Run` não tem `Auto-Channel`; o zip em `Documentos\Auto-Channel\backups-desinstalacao` existe; com "Manter": tudo permanece.

**Passo 5 — Fechamento (~25 min)**
Teste de texto no `installer.test.ts`: **todo** `RMDir /r` de dados está dentro de um bloco `${If} $AcRemoveData == "1"` e depois de `MessageBox ... Abort` (o teste faz parse simples por linhas) · gate do desktop · revisão do `security-auditor` · **Ação do usuário:** rodar "Manter" e "Remover tudo" na VM (T17) · marcar `- [x] **F2-T13b**` · commit: `feat(installer): remover tudo com backup prévio, aviso de credenciais e limpeza completa`.

---

### F2-T14 · Reinstalar sobre dados mantidos: detectar, migrar e reconectar sem onboarding
**Branch:** `feat/f2-t14-reinstall-existing-data` · **Tempo:** ~4 h (5 passos) · **Depende de:** F2-T13a
**Leia antes:** F2-T05 (`KekUndecryptableError`), F0-T17b (o onboarding é derivado: `completed = há chave do Gemini e projeto`), `docs/MODELO-DADOS.md` (`credentials`, status).
**Resultado observável:** depois de desinstalar mantendo dados e reinstalar, o app abre direto na Esteira, com projetos e credenciais; se a KEK não puder ser lida (outro usuário/PC), as credenciais são marcadas inválidas com uma mensagem clara.

**Passo 1 — Detectar dados existentes (arquivo: `desktop/src/main/existing-data.ts`; ~40 min)**
`detectExistingData(dataDir)` → `{ hasDb, hasKek, dbSizeBytes }`. Só observa (não escreve). Teste com pasta temporária nos 4 cenários (vazia, só banco, só KEK, ambos).
**Verifique:** `pnpm test -- existing-data` → verde.

**Passo 2 — Migrar automaticamente (sem código novo; ~30 min)**
O `serve` já roda `alembic upgrade head` (T02). Acrescente o **teste de integração** do cenário: banco na revisão anterior + dados → `serve --no-listen` deixa-o em `head` com as linhas preservadas, e o onboarding derivado (`GET /api/v1/system/onboarding`) devolve `completed=true`.
**Verifique:** `uv run pytest tests/integration/test_reinstall_flow.py -q` → verde.

**Passo 3 — KEK ilegível: marcar credenciais inválidas (arquivo: `autochannel/secrets/service.py`; ~70 min)**
No *startup*, `verify_kek(session, kek)`: tenta decifrar **uma** credencial qualquer; se falhar com `SecretsError`, define o status de **todas** as credenciais como `invalid` (sem apagar nada) e registra uma linha de auditoria `credential.kek_mismatch`. `GET /api/v1/system/status` ganha `credentials_need_reconnect: bool`. Teste: gravar com a KEK A, subir com a KEK B → todas `invalid`, nenhuma removida; subir de novo com a KEK A (restaurada) **não** reativa sozinho (ação explícita: "Revalidar" na UI, endpoint `POST /api/v1/credentials/{id}/test`).
**Verifique:** `uv run pytest tests/integration/secrets/test_kek_mismatch.py -q` → verde.

**Passo 4 — Desktop: nunca gerar nova KEK por cima (arquivo: `desktop/src/main/secrets.ts`; ~40 min)**
Se `kek.bin` existe mas é ilegível (`KekUndecryptableError`): **não** sobrescreva; faça **backup do arquivo** (`kek.bin.<data>.bak`), gere uma KEK nova num **arquivo novo** (`kek.bin`) e siga com o backend, que marca as credenciais inválidas (passo 3). A SPA mostra o banner "Suas chaves e contas precisam ser conectadas de novo (os dados do computador anterior não puderam ser lidos)". Teste (FakeVault): arquivo ilegível → `.bak` criado, KEK nova criada, o original **preservado** no `.bak`.
**Verifique:** `pnpm test -- secrets` → verde.

**Passo 5 — Banner na SPA e fechamento (arquivos: `frontend/src/app/ReconnectBanner.tsx`, teste; ~50 min)**
Banner persistente na topbar quando `credentials_need_reconnect`, com o botão **Ir para Provedores** (`/settings/providers`). **Ação do usuário:** desinstalar mantendo dados, reinstalar e confirmar que abre sem onboarding. Gates do backend, do frontend e do desktop · marcar `- [x] **F2-T14**` · commit: `feat(desktop): reinstalar sobre dados mantidos sem onboarding e tratamento de KEK ilegível`.

---

### F2-T15 · Componentes no app: atalho, auto-início e vozes Piper sob demanda
**Branch:** `feat/f2-t15-system-components` · **Tempo:** ~8 h (7 passos) · **Depende de:** F2-T06, F1-T08
**Leia antes:** `docs/UI-UX.md` (`/settings/system`), F1-T08 (`PiperProvider`, `VoiceNotInstalled`), ARQUITETURA §5.2 (licença das vozes). Context7: `/electron/electron` (`shell.writeShortcutLink`). **Peça revisão ao `security-auditor` (download de binários).**
**Resultado observável:** em **Configurações › Sistema**: criar atalho na área de trabalho, ligar/desligar "Iniciar com o Windows" e **baixar vozes Piper** exibindo a licença antes e conferindo o SHA-256.

**Passo 1 — Atalho e auto-início no desktop (arquivo: `desktop/src/main/system-components.ts`; ~60 min)**
```ts
shell.writeShortcutLink(path.join(app.getPath("desktop"), "Auto-Channel.lnk"), "create", {
  target: process.execPath, description: "Auto-Channel", icon: process.execPath, iconIndex: 0,
});
```
IPC tipados `IPC.createShortcut`, `IPC.setAutoStart` (o do T06 é reaproveitado) e `IPC.getComponentsState` (`{ shortcut: boolean, autoStart: boolean }`). Só em app empacotado. Teste (mock de `shell`/`app`): chama `writeShortcutLink` com `"create"`.
**Verifique:** `pnpm test -- system-components` → verde.

**Passo 2 — Catálogo de vozes (arquivo: `autochannel/providers/tts/piper_catalog.json`; ~90 min)**
Cada entrada:
```json
{
  "id": "pt_BR-faber-medium",
  "language": "pt-BR",
  "model_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx",
  "config_url": "…/pt_BR-faber-medium.onnx.json",
  "sha256_model": "<PREENCHER após baixar e conferir>",
  "sha256_config": "<PREENCHER>",
  "size_mb": 63,
  "license_name": "<PREENCHER a partir do cartão do modelo>",
  "license_url": "<PREENCHER>",
  "commercial_use_ok": null
}
```
**Pesquisa obrigatória (agente `platform-compliance`/usuário):** para **cada** voz candidata, leia o cartão do modelo e a licença do **conjunto de dados** que a treinou (muitas vozes Piper herdam licenças **não comerciais**). Preencha `commercial_use_ok` com `true`/`false` e a fonte; **somente** `true` entra na lista exibida. **Nunca** marque `true` por suposição: na dúvida, `null` (fica oculta) e registre a pergunta para o usuário. Os `sha256` vêm de baixar o arquivo **uma vez na sua máquina** e calcular (`Get-FileHash`); não invente hashes. Teste: carregar o catálogo falha com `ValueError` se uma entrada exibível tiver `sha256_*` vazio ou `license_url` ausente.
**Verifique:** `uv run pytest tests/unit/providers/tts/test_piper_catalog.py -q` → verde.

**Passo 3 — Job de download com verificação (arquivo: `autochannel/providers/tts/piper_download.py`; ~100 min)**
`@job_handler("voice.download")` (`rate_key="huggingface:download"`): payload `{"voice_id", "accepted_license": true}`. Recusa se `accepted_license` não for `true` (`PermanentError("voice.license_not_accepted")`). Baixa com `httpx` em fluxo para `<dados>/voices/<id>.onnx.part` (**só** as URLs do catálogo; URL vinda do cliente é ignorada), calcula o SHA-256 enquanto baixa, compara com o catálogo; divergência → apaga o `.part` e `PermanentError("voice.checksum_mismatch")`. Ok → `os.replace` para o nome final. Progresso por bytes. Espaço insuficiente (`shutil.disk_usage`) → falha antes de baixar.
Testes com `httpx.MockTransport`: arquivo correto instala; hash errado → nada fica instalado; sem aceite da licença → erro; **nenhum teste usa a rede real**.
**Verifique:** `uv run pytest tests/integration/providers/test_piper_download.py -q` → verde.

**Passo 4 — API de vozes (arquivo: `api/v1/voices.py`; ~50 min)**
`GET /api/v1/voices/catalog` (só `commercial_use_ok == true`; com `installed: bool`, `license_name`, `license_url`, `size_mb`), `POST /api/v1/voices/{id}/actions/install` (`{"accepted_license": true}`) → 202, `DELETE /api/v1/voices/{id}` (remove o modelo instalado). Auditoria da aceitação (`voice.license_accepted`, com a versão da licença).
**Verifique:** teste de API: instalar sem `accepted_license` → 422/409; catálogo não lista vozes `null`/`false`.

**Passo 5 — Tela Sistema (arquivos: `frontend/src/features/settings/system/SystemPage.tsx`, teste; ~100 min)**
Rota `/settings/system`: (a) **Atalho na área de trabalho** (botão, só no app), (b) **Iniciar com o Windows** (interruptor), (c) **Vozes Piper**: lista com idioma, tamanho, **licença visível** (nome + link `rel="noopener noreferrer"`) e a caixa **"Li e aceito a licença"** obrigatória antes de **Baixar**; barra de progresso (SSE); **Remover**. Textos em `pt-BR.json`; `jest-axe`.
**Verifique:** `pnpm lint && pnpm typecheck && pnpm test` (frontend) → verde; teste: **Baixar** fica desabilitado até marcar a caixa.

**Passo 6 — Ligar o Piper às vozes instaladas (arquivo: `providers/tts/piper.py`; ~40 min)**
`PiperProvider(models_dir=<dados>/voices)`; o perfil de voz (F1-T10) só oferece vozes instaladas; escolher voz não instalada devolve `VoiceNotInstalled` com a dica "Instale em Configurações › Sistema". Teste: voz instalada passa; ausente → erro com a dica.
**Verifique:** `uv run pytest tests/unit/providers/tts -q` → verde.

**Passo 7 — Fechamento (~25 min)**
Gates do backend, do frontend e do desktop · `grep -rn "huggingface" backend/src | grep -v piper_catalog` → nenhum URL fora do catálogo · `# TODO(F2-T18)` manual · **Ação do usuário:** validar as licenças marcadas como `true` · revisão do `security-auditor` e do `ui-reviewer` · marcar `- [x] **F2-T15**` · commit: `feat(system): atalho, auto-início e vozes Piper sob demanda com licença e checksum`.

---

### F2-T16 · Assinatura de código (SignPath Foundation) e hashes publicados
**Branch:** `feat/f2-t16-code-signing` · **Tempo:** ~3 h de código + espera externa · **Depende de:** F2-T09
**Leia antes:** `.github/workflows/release.yml` (T09), documentação oficial do SignPath Foundation e da sua ação do GitHub (**confirme requisitos de elegibilidade e a configuração atual**: o programa gratuito exige projeto de código aberto, build reproduzível no CI e política de privacidade/assinatura; condições mudam).
**Resultado observável:** o instalador publicado no Release está assinado (se aprovado) e cada release traz o SHA-256 do instalador; sem aprovação, o fluxo continua funcionando **sem** assinatura, com o guia do SmartScreen.

> **Ação do usuário (passos 1 e 2):** fazer o pedido de elegibilidade ao SignPath Foundation e configurar o projeto/segredos no GitHub. O executor **não** cria contas, não envia formulários e não cadastra segredos.

**Passo 1 — Preparar o pedido (arquivo: `docs/guias/assinatura-de-codigo.md`; ~40 min)**
Texto pronto (pt-BR e inglês) com: o que é o projeto (código aberto Apache 2.0, link do repositório e da política de privacidade do site da F0-T23), por que a assinatura (evitar o aviso do SmartScreen), como o build é feito (`release.yml`, runner `windows-latest`, sem etapas manuais), contato. Lista dos requisitos do programa que o projeto **já cumpre** e dos que faltam. Marque `[PREENCHER]` o que só o usuário sabe.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 2 — Ação do usuário: pedir a elegibilidade (~20 min)**
O usuário envia o pedido pelo canal oficial do SignPath Foundation e informa a resposta. Se for negada ou demorar, **pule para o passo 4**; a assinatura vira "pendente".

**Passo 3 — Integrar a assinatura no workflow (arquivo: `.github/workflows/release.yml`; ~80 min)**
Somente após a aprovação: o instalador é gerado **sem publicar** (`--publish never`), enviado como artefato, submetido à ação oficial do SignPath (`signpath/github-action-submit-signing-request`, parâmetros conforme a documentação atual) e só depois publicado no Release. Os identificadores e o token ficam em **secrets do GitHub** (ação do usuário), nunca no repositório. O `latest.yml` do electron-updater precisa refletir o **hash do arquivo assinado** (o electron-updater confere o SHA-512): gere/atualize o `latest.yml` **depois** da assinatura (confirme o procedimento na documentação do electron-builder; se for complexo, **pare e pergunte**).
**Verifique:** `python -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml'))"` → sem erro; num release de teste (tag `v0.0.0-rc.1`, ação do usuário), `Get-AuthenticodeSignature Auto-Channel-Setup-*.exe` → `Valid`.

**Passo 4 — Hash publicado e guia do SmartScreen (arquivos: `release.yml`, `docs/guias/instalacao-desktop.md`; ~60 min)**
No workflow, depois do instalador pronto: `Get-FileHash -Algorithm SHA256 Auto-Channel-Setup-*.exe` → acrescenta ao corpo do Release "SHA-256: `<hash>`" e envia `SHA256SUMS.txt` como ativo. No guia: como conferir o hash (`Get-FileHash`), e o passo a passo do SmartScreen enquanto **não** há assinatura ("Mais informações › Executar assim mesmo"), com a **fonte oficial** do download (só a página de Releases do repositório).
**Verifique:** `python scripts/check_docs.py` → consistente; num release de teste, `SHA256SUMS.txt` existe e bate com `Get-FileHash`.

**Passo 5 — Fechamento (~15 min)**
Marcar `- [x] **F2-T16**` **somente** quando o hash estiver publicado (a assinatura pode ficar "pendente" e registrada no guia, pois é P2 e depende de terceiros) · commit: `ci(release): assinatura de código opcional e SHA-256 publicado em cada release`.

---

### F2-T17 · Teste de fumaça em VM limpa
**Branch:** `docs/f2-t17-vm-smoke` · **Tempo:** ~8 h (manual) · **Depende de:** F2-T10b, F2-T11, F2-T13b, F2-T14, F2-T15
**Leia antes:** `docs/plano/F2-2-instalador-e-reparo.md` (T10a–T15), `docs/guias/instalacao-desktop.md`, ADR-011.
> **Esta tarefa é executada pelo usuário numa VM Windows 11 limpa** (Hyper-V, VirtualBox ou Windows Sandbox **não serve** para o teste de reinstalação com dados mantidos, porque o Sandbox descarta o estado). O executor prepara o roteiro e os scripts de apoio e registra os resultados que o usuário informar. O executor **não** cria VMs.

**Passo 1 — Scripts de apoio (arquivos: `scripts/smoke/New-CorruptDb.ps1`, `scripts/smoke/Get-AppState.ps1`; ~70 min)**
`Get-AppState.ps1` imprime: existência da pasta de programa e de dados, tamanho do banco, SHA-256 de `autochannel.db` e de `kek.bin`, chaves do registro (Run, Uninstall), atalhos. `New-CorruptDb.ps1` **corrompe uma cópia** (nunca o original sem `-Force`): sobrescreve 4 KB do meio do arquivo para simular banco danificado. Ambos só **leem** o estado, exceto o de corromper (que exige `-Path` explícito).
**Verifique:** executar `Get-AppState.ps1` no seu PC (com o app instalado) imprime os campos sem erro.

**Passo 2 — Roteiro da fumaça (arquivo: `docs/guias/instalacao-desktop.md`; ~120 min)**
Seção "Teste de fumaça em VM limpa" com a tabela (cada linha: ação → resultado esperado → ☐):

| # | Cenário | Ação | Esperado |
|---|---|---|---|
| 1 | Instalar sem admin | rodar `Setup.exe` com usuário comum | sem UAC; licença; pasta; atalhos; o app abre |
| 2 | Onboarding e 1ª produção com fakes ou chaves de teste | seguir o manual | chega a `REVIEW` |
| 3 | Atualizar | instalar a versão N+1 por cima | página de manutenção → Atualizar; dados intactos |
| 4 | Reparar (arquivo apagado) | apagar `resources\ffmpeg\ffmpeg.exe`; rodar `Setup.exe` → Reparar | FFmpeg volta; app abre; dados intactos (SHA-256 do banco igual) |
| 5 | Reparar (banco travado) | deixar `autochannel.db-wal` grande e um PID órfão; Reparar | WAL consolidado, PID limpo, código 0 |
| 6 | Reparar (banco corrompido) | `New-CorruptDb.ps1` numa cópia; trocar o arquivo | `--repair` sai com 2, **não** altera o arquivo; a tela Sobre oferece restaurar backup |
| 7 | Desinstalar mantendo dados | Aplicativos › Desinstalar › Manter | programa some; `%APPDATA%\Auto-Channel` permanece |
| 8 | Reinstalar sobre dados | instalar de novo | abre **sem onboarding**, projetos e credenciais ok |
| 9 | Desinstalar removendo tudo | Remover tudo | backup criado em `Documentos`; aviso das credenciais; pasta de dados, Run e atalhos removidos |
| 10 | Modificar | Aplicativos › Modificar | abre a página de manutenção |
| 11 | Silencioso | `/S`, `/S /repair`, `/S /uninstall /keepdata` | códigos 0; dados preservados |
| 12 | Voz Piper | instalar uma voz (licença exibida) e gerar áudio | funciona; SHA-256 conferido |
| 13 | Sair | `⏻` › Sair do Auto-Channel com job rodando | pergunta antes; processos encerram (`Get-Process autochannel-server` vazio) |
| 14 | Atualização automática | publicar release de teste N+2 (ação do usuário) | o app avisa; atualiza e reinicia |

Colunas "Resultado" e "Observações" em branco para o usuário preencher; seção "Problemas encontrados" com um modelo (passo, esperado, obtido, log anexo).
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 3 — Ação do usuário: executar na VM (~4 h)**
O usuário percorre os 14 cenários e envia os resultados (e logs de `%APPDATA%\Auto-Channel\logs`). O executor **registra** os resultados no guia **como informados**, sem afirmar que testou.

**Passo 4 — Corrigir o que falhar (variável)**
Cada falha vira **uma tarefa curta** (`fix/…`) com teste de regressão (skill `/fix-issue`); após as correções, o usuário repete **só** os cenários afetados. Anote no guia a data e a versão testada.

**Passo 5 — Fechamento (~15 min)**
Marcar `- [x] **F2-T17**` **somente** quando o usuário confirmar que os 14 cenários passaram (ou que as exceções estão aceitas por escrito no guia) · commit: `docs(desktop): roteiro e resultados do teste de fumaça em VM limpa`.

---

### F2-T18 · Manual: instalação, atualização, reparo, desinstalação, backup e segurança
**Branch:** `feat/f2-t18-manual-desktop` · **Tempo:** ~4 h (4 passos) · **Depende de:** F2-T17, F0-T27
**Leia antes:** `docs/ARQUITETURA.md` §6.1 (ADR-018), os capítulos de `docs/manual/`, `docs/guias/instalacao-desktop.md` (resultado da VM) e **todos** os `# TODO(F2-T18)` deixados no código (`grep -rn "TODO(F2-T18)"`).

**Passo 1 — Capítulos (arquivos: `docs/manual/*.md`; ~150 min)**
Front matter (`id`, `title`, `route`, `order`), pt-BR, linguagem de usuário, **o que é / passo a passo / o que pode dar errado**:

| Capítulo (`id`) | `route` | Conteúdo mínimo |
|---|---|---|
| `instalacao-e-atualizacao` | `/settings/about` | baixar só do GitHub Releases, conferir o SHA-256, aviso do SmartScreen, instalar sem admin, onde ficam programa e dados, atualização automática e manual |
| `reparo-e-diagnostico` | `/settings/about` | quando reparar, **Reparar** pelo instalador e pelo app, pacote de diagnóstico (o que contém e o que **não** contém), o que significam os códigos 0/1/2 |
| `desinstalacao` | `/settings/system` | manter dados × remover tudo, o que o backup de desinstalação guarda, o aviso das credenciais, como reinstalar e continuar |
| `backup-e-restauracao` | `/settings/backup` | essencial × completo, criar, restaurar (cópia de segurança dos dados atuais), o que acontece com as credenciais em outro PC |
| `seguranca-e-login` | `/settings/security` | login opcional (desligado por padrão), código de recuperação, **`--reset-login`** passo a passo (`Auto-Channel.exe`/`autochannel-server.exe reset-login`, executado pelo próprio usuário do Windows), bloqueio por inatividade |
| `vozes-e-componentes` | `/settings/system` | atalho, iniciar com o Windows, vozes Piper e licenças |
| `computador-e-desempenho` | `/settings/render` | benchmark, perfil 720p, GPU/VRAM, quando usar encoder de hardware |

Capturas nos dois temas (padrão do manual da F1: Playwright, `...-claro.png`/`...-escuro.png`, sem dados pessoais). Remova de `MANUAL_EXEMPT` (em `scripts/check_docs.py`) as rotas que agora têm capítulo.
**Verifique:** `python scripts/check_docs.py` → `documentação consistente`.

**Passo 2 — Ajuda contextual (~40 min)**
Garanta que `?`/`F1` em `/settings/about`, `/settings/backup`, `/settings/security`, `/settings/system` e `/settings/render` abre o capítulo certo (estenda o teste do F0-T27 com essas 5 rotas). Quando duas rotas têm o mesmo capítulo possível, a regra do prefixo mais longo escolhe o de `order` menor: documente no teste.
**Verifique:** `pnpm test` (frontend) → verde.

**Passo 3 — Guia técnico (arquivo: `docs/guias/instalacao-desktop.md`; ~40 min)**
Complete o guia: requisitos, build (`scripts/build-all.ps1`), release, parâmetros silenciosos, estrutura de pastas, tabela dos códigos do `--repair`. O guia é técnico; o manual é para o usuário.
**Verifique:** `python scripts/check_docs.py` → consistente.

**Passo 4 — Fechamento (~15 min)**
`grep -rn "TODO(F2-T18)"` → **nenhum resultado** · marcar `- [x] **F2-T18**` · commit: `docs(manual): instalação, reparo, desinstalação, backup e segurança do desktop`. Critério de aceite da F2 cumprido quando o T17 estiver `- [x]`: instalador `.exe` num Windows limpo sem admin, F1 inteira no app, reparar sem perder dados, desinstalar mantendo ou removendo com backup, reinstalar sem onboarding.
