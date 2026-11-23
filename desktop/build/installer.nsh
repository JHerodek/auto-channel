; Instalador NSIS do Auto-Channel (F2-T10a). Só o customInit funciona de forma confiável:
; os demais macros do template não são expandidos com o include atual.
; Este arquivo precisa ficar em UTF-8 COM BOM, senão o NSIS lê os acentos como ANSI.

!include LogicLib.nsh

Var AcExisting          ; "1" se já há uma instalação do Auto-Channel
Var AcExistingDir       ; pasta da instalação existente

!macro customInit
  StrCpy $AcExisting "0"
  ; O electron-builder grava InstallLocation em SHELL_CONTEXT (HKCU na instalação por usuário).
  ReadRegStr $AcExistingDir HKCU "${INSTALL_REGISTRY_KEY}" "InstallLocation"
  ${If} $AcExistingDir != ""
  ${AndIf} ${FileExists} "$AcExistingDir\${APP_EXECUTABLE_FILENAME}"
    StrCpy $AcExisting "1"
    ; Modo silencioso (/S, usado pela atualização automática): nunca pergunta, sempre atualiza.
    ${IfNot} ${Silent}
      ; Sim = atualizar/reparar (segue a instalação); Não = desinstalar; Cancelar = sair.
      MessageBox MB_YESNOCANCEL|MB_ICONQUESTION "O Auto-Channel já está instalado em:$\r$\n$AcExistingDir$\r$\n$\r$\nSim: atualizar ou reparar (mantém seus dados)$\r$\nNão: desinstalar$\r$\nCancelar: sair" /SD IDYES IDYES acContinue IDNO acUninstall
      Quit
      acUninstall:
        ${If} ${FileExists} "$AcExistingDir\${UNINSTALL_FILENAME}"
          ExecWait '"$AcExistingDir\${UNINSTALL_FILENAME}" /currentuser'
        ${Else}
          MessageBox MB_OK|MB_ICONEXCLAMATION "Não encontrei o desinstalador em:$\r$\n$AcExistingDir"
        ${EndIf}
        Quit
      acContinue:
    ${EndIf}
  ${EndIf}
!macroend
