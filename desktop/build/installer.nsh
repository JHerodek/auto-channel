; Auto-Channel: macros customizados do instalador NSIS (F2-T10a).
; Modelo de referência: electron-builder 26.18 (templates/nsis). Dados do usuário
; (%APPDATA%\Auto-Channel) nunca são apagados aqui; a remoção só existe em T13b.
; Tudo fica dentro de !ifndef BUILD_UNINSTALLER: o desinstalador usa os padrões do
; electron-builder (a macro de app em execução só existe na compilação do instalador).

!ifndef BUILD_UNINSTALLER

!include nsDialogs.nsh
!include LogicLib.nsh
!include FileFunc.nsh
!include StrContains.nsh

Var AcExisting          ; "1" se já há uma instalação do Auto-Channel
Var AcExistingDir       ; pasta da instalação existente
Var AcChoice            ; "install" | "repair"
Var AcRadioUpdate
Var AcRadioRepair
Var AcRadioUninstall
Var AcRunning           ; "1" se o app ou o servidor estiver em execução
Var AcTasks

!macro customInit
  StrCpy $AcExisting "0"
  StrCpy $AcChoice "install"
  ReadRegStr $AcExistingDir HKCU "${INSTALL_REGISTRY_KEY}" "InstallLocation"
  ${If} $AcExistingDir != ""
  ${AndIf} ${FileExists} "$AcExistingDir\${APP_EXECUTABLE_FILENAME}"
    StrCpy $AcExisting "1"
  ${EndIf}
!macroend

; Página de manutenção: aparece só quando já há instalação (PC limpo pula).
!macro customWelcomePage
  Page custom AcMaintenanceShow AcMaintenanceLeave
!macroend

Function AcMaintenanceShow
  ${If} $AcExisting != "1"
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 24u "O Auto-Channel já está instalado em:$\r$\n$AcExistingDir"
  Pop $0
  ${NSD_CreateRadioButton} 0 36u 100% 12u "Atualizar ou reinstalar (mantém seus dados)"
  Pop $AcRadioUpdate
  ${NSD_CreateRadioButton} 0 52u 100% 12u "Reparar (reinstala os arquivos do programa e verifica o banco; não apaga nada)"
  Pop $AcRadioRepair
  ${NSD_CreateRadioButton} 0 68u 100% 12u "Desinstalar"
  Pop $AcRadioUninstall
  ${NSD_Check} $AcRadioUpdate
  nsDialogs::Show
FunctionEnd

Function AcMaintenanceLeave
  ${NSD_GetState} $AcRadioRepair $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $AcChoice "repair"
  ${EndIf}
  ${NSD_GetState} $AcRadioUninstall $0
  ${If} $0 == ${BST_CHECKED}
    ; O desinstalador mantém os dados por padrão (T13a/T13b tratam a remoção total).
    ExecWait '"$AcExistingDir\${UNINSTALL_FILENAME}" /currentuser'
    Quit
  ${EndIf}
FunctionEnd

; Substitui a checagem padrão de app em execução. Fecha o app e o servidor
; (autochannel-server.exe) antes de sobrescrever arquivos. Em modo interativo
; pede confirmação antes.
!macro customCheckAppRunning
  Call AcStopRunningApp
!macroend

Function AcStopRunningApp
  StrCpy $AcRunning "0"
  nsExec::ExecToStack 'tasklist /FI "IMAGENAME eq ${APP_EXECUTABLE_FILENAME}" /NH'
  Pop $0
  Pop $AcTasks
  ${StrContains} $0 "${APP_EXECUTABLE_FILENAME}" $AcTasks
  ${If} $0 != ""
    StrCpy $AcRunning "1"
  ${EndIf}
  nsExec::ExecToStack 'tasklist /FI "IMAGENAME eq autochannel-server.exe" /NH'
  Pop $0
  Pop $AcTasks
  ${StrContains} $0 "autochannel-server.exe" $AcTasks
  ${If} $0 != ""
    StrCpy $AcRunning "1"
  ${EndIf}

  ${If} $AcRunning == "1"
    ${IfNot} ${Silent}
      MessageBox MB_OKCANCEL|MB_ICONEXCLAMATION "O Auto-Channel está em execução. Ao continuar ele será fechado; renders ou uploads em andamento serão interrompidos." IDOK +2
      Quit
    ${EndIf}
    nsExec::Exec 'taskkill /F /T /IM "${APP_EXECUTABLE_FILENAME}"'
    Pop $0
    nsExec::Exec 'taskkill /F /T /IM "autochannel-server.exe"'
    Pop $0
    Sleep 1500
  ${EndIf}
FunctionEnd

; Reparo automático em atualizações e no botão Reparar. Roda depois de copiar os
; arquivos. Nunca altera dados: o --repair real é a F2-T11; até lá devolve 0.
!macro customInstall
  ${If} $AcExisting == "1"
    nsExec::ExecToLog '"$INSTDIR\resources\backend\autochannel-server.exe" --repair'
    Pop $0
    ${If} $0 != "0"
      MessageBox MB_ICONEXCLAMATION "O reparo terminou com avisos (código $0). Abra o Auto-Channel e veja Configurações › Sobre › Diagnóstico."
    ${EndIf}
  ${EndIf}
!macroend

!endif
