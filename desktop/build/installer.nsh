; Auto-Channel: macros customizados do instalador NSIS (F2-T10a e F2-T13a).
; Modelo de referência: electron-builder 26.18 (templates/nsis). Dados do usuário
; (%APPDATA%\Auto-Channel) nunca são apagados aqui; a remoção só existe em T13b.

!include nsDialogs.nsh
!include LogicLib.nsh
!include FileFunc.nsh

Var AcRunning           ; "1" se o app ou o servidor estiver em execução

; Parada do app e do servidor: pede confirmação (modo interativo) e fecha os dois processos.
; Usada pelo instalador e pelo desinstalador, que compilam as funções com nomes diferentes.
!macro AcStopAppBody
  StrCpy $AcRunning "0"
  nsExec::Exec 'cmd /c tasklist /FI "IMAGENAME eq ${PRODUCT_FILENAME}.exe" /NH | find /I "${PRODUCT_FILENAME}.exe" >nul'
  Pop $0
  ${If} $0 == 0
    StrCpy $AcRunning "1"
  ${EndIf}
  nsExec::Exec 'cmd /c tasklist /FI "IMAGENAME eq autochannel-server.exe" /NH | find /I "autochannel-server.exe" >nul'
  Pop $0
  ${If} $0 == 0
    StrCpy $AcRunning "1"
  ${EndIf}

  ${If} $AcRunning == "1"
    ${IfNot} ${Silent}
      MessageBox MB_OKCANCEL|MB_ICONEXCLAMATION "O Auto-Channel está em execução. Ao continuar ele será fechado; renders ou uploads em andamento serão interrompidos." IDOK +2
      Quit
    ${EndIf}
    nsExec::Exec 'taskkill /F /T /IM "${PRODUCT_FILENAME}.exe"'
    Pop $0
    nsExec::Exec 'taskkill /F /T /IM "autochannel-server.exe"'
    Pop $0
    Sleep 1500
  ${EndIf}
!macroend

; O template apaga %APPDATA%\Auto-Channel quando recebe --delete-app-data, sem passar pelas
; nossas guardas. Recusamos o parâmetro na entrada, nos dois lados (instalador e desinstalador).
!macro AcRefuseDeleteAppDataFlag
  ${GetParameters} $R9
  ${GetOptions} $R9 "--delete-app-data" $R8
  ${IfNot} ${Errors}
    MessageBox MB_ICONSTOP|MB_OK "O parâmetro --delete-app-data não é aceito. A remoção dos dados só acontece pela escolha 'Remover tudo', com backup. Nada foi apagado." /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
  ClearErrors
!macroend

!ifndef BUILD_UNINSTALLER
;------------------------------------------------------------------------------
; Instalador
;------------------------------------------------------------------------------

!include StrContains.nsh

Var AcExisting          ; "1" se já há uma instalação do Auto-Channel
Var AcExistingDir       ; pasta da instalação existente
Var AcChoice            ; "install" | "repair"
Var AcRadioUpdate
Var AcRadioRepair
Var AcRadioUninstall

!macro customInit
  !insertmacro AcRefuseDeleteAppDataFlag
  StrCpy $AcExisting "0"
  StrCpy $AcChoice "install"
  ReadRegStr $AcExistingDir HKCU "${INSTALL_REGISTRY_KEY}" "InstallLocation"
  ${If} $AcExistingDir != ""
  ${AndIf} ${FileExists} "$AcExistingDir\${PRODUCT_FILENAME}.exe"
    StrCpy $AcExisting "1"
  ${EndIf}
  ; Parâmetros de linha de comando (F2-T10b). Sem /S, a página de manutenção aparece sozinha.
  ${GetParameters} $R9
  ${GetOptions} $R9 "/repair" $R8
  ${IfNot} ${Errors}
    StrCpy $AcChoice "repair"
  ${EndIf}
  ClearErrors
  ; /keepdata é o padrão: aceito sem efeito. Desinstalação silenciosa nunca remove dados.
  ${GetOptions} $R9 "/uninstall" $R8
  ${IfNot} ${Errors}
    ${If} $AcExisting == "1"
      ExecWait '"$AcExistingDir\${UNINSTALL_FILENAME}" /S /currentuser'
    ${EndIf}
    Quit
  ${EndIf}
  ClearErrors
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

; Substitui a checagem padrão de app em execução antes de sobrescrever arquivos.
!macro customCheckAppRunning
  Call AcStopRunningApp
!macroend

Function AcStopRunningApp
  !insertmacro AcStopAppBody
FunctionEnd

; Reparo automático em atualizações e no botão Reparar. Roda depois de copiar os
; arquivos. Nunca altera dados: o --repair escreve um log e só corrige o que é seguro.
!macro customInstall
  ; Cópia do próprio instalador para o botão "Modificar" (F2-T10b). Não copia sobre si mesma.
  ${StrContains} $R7 "setup-cache" "$EXEPATH"
  ${If} $R7 == ""
    CreateDirectory "$INSTDIR\setup-cache"
    CopyFiles /SILENT "$EXEPATH" "$INSTDIR\setup-cache\AutoChannel-Setup.exe"
  ${EndIf}
  WriteRegStr SHELL_CONTEXT "${UNINSTALL_REGISTRY_KEY}" "ModifyPath" '"$INSTDIR\setup-cache\AutoChannel-Setup.exe" /maintenance'
  WriteRegDWORD SHELL_CONTEXT "${UNINSTALL_REGISTRY_KEY}" "NoModify" 0

  ${If} $AcExisting == "1"
    nsExec::ExecToLog '"$INSTDIR\resources\backend\autochannel-server.exe" --repair'
    Pop $0
    ${If} $0 != "0"
      MessageBox MB_ICONEXCLAMATION "O reparo terminou com avisos (código $0). Abra o Auto-Channel e veja Configurações › Sobre › Diagnóstico."
    ${EndIf}
  ${EndIf}
!macroend

!else
;------------------------------------------------------------------------------
; Desinstalador (F2-T13a): para o app, consolida o WAL e pergunta o que fazer com os dados.
;------------------------------------------------------------------------------

Var AcRemoveData        ; "0" mantém (padrão) | "1" remove tudo (a remoção é a T13b)
Var AcKeepRadio
Var AcRemoveRadio

; O template chama esta macro logo no início do desinstalador: para o app antes de tudo.
!macro customCheckAppRunning
  Call un.AcStopRunningApp
!macroend

Function un.AcStopRunningApp
  !insertmacro AcStopAppBody
FunctionEnd

!macro customUnInit
  !insertmacro AcRefuseDeleteAppDataFlag
  ; Padrão seguro: só a escolha explícita na página pode mudar isto. Silencioso fica em "0".
  StrCpy $AcRemoveData "0"
!macroend

; Esta seção roda só depois da checagem de processos (app e servidor já fechados).
; 1) WAL consolidado, para os dois casos (manter ou remover).
; 2) "Remover tudo" só com escolha explícita, fora do modo silencioso, só na instalação por
;    usuário, com confirmação, backup bem-sucedido e cópia dos backups do app antes da limpeza.
;    Nenhuma remoção acontece antes disso. `Quit` encerra sem deixar a seção pela metade.
!macro customUnInstall
  IfFileExists "$APPDATA\Auto-Channel\data\autochannel.db" 0 +2
    nsExec::Exec '"$INSTDIR\resources\backend\autochannel-server.exe" checkpoint --data-dir "$APPDATA\Auto-Channel\data"'

  ${If} $AcRemoveData == "1"
  ${AndIfNot} ${Silent}
    ${If} $installMode != "CurrentUser"
      MessageBox MB_ICONSTOP|MB_OK "A remoção total só vale para a instalação por usuário. Nada foi apagado."
      Quit
    ${EndIf}

    MessageBox MB_ICONEXCLAMATION|MB_YESNO "ATENÇÃO: o backup guarda seus projetos e vídeos, mas NÃO guarda as suas chaves de API e contas conectadas: elas ficam protegidas pelo Windows e serão perdidas. Você precisará digitá-las de novo depois.$\r$\n$\r$\nApagar TODOS os dados do Auto-Channel agora?" IDYES +2
    Quit

    StrCpy $R5 "$DOCUMENTS\Auto-Channel\backups-desinstalacao"
    CreateDirectory "$R5"
    nsExec::ExecToLog '"$INSTDIR\resources\backend\autochannel-server.exe" backup --data-dir "$APPDATA\Auto-Channel\data" --out "$R5" --scope data'
    Pop $0
    ${If} $0 != "0"
      MessageBox MB_ICONSTOP|MB_OK "Não foi possível criar o backup (código $0). Nada foi apagado. Feche o Auto-Channel e tente de novo."
      Quit
    ${EndIf}

    ; Os backups criados pelo próprio app também saem antes da limpeza.
    CopyFiles /SILENT "$APPDATA\Auto-Channel\backups\*.*" "$R5"
    ClearErrors

    ${If} $APPDATA != ""
      RMDir /r "$APPDATA\Auto-Channel"
    ${EndIf}
    ${If} $LOCALAPPDATA != ""
      RMDir /r "$LOCALAPPDATA\Auto-Channel"
    ${EndIf}
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Auto-Channel"
  ${EndIf}
!macroend

!macro customUnWelcomePage
  UninstPage custom un.AcDataShow un.AcDataLeave
!macroend

Function un.AcDataShow
  ${If} ${Silent}
    Abort
  ${EndIf}
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 24u "O que fazer com os seus dados (projetos, vídeos, configurações e credenciais)?"
  Pop $0
  ${NSD_CreateRadioButton} 0 30u 100% 12u "Manter meus dados (recomendado). Posso reinstalar depois e continuar de onde parei."
  Pop $AcKeepRadio
  ${NSD_CreateRadioButton} 0 46u 100% 12u "Remover tudo (apaga projetos, vídeos e credenciais; um backup será oferecido)."
  Pop $AcRemoveRadio
  ${NSD_Check} $AcKeepRadio
  nsDialogs::Show
FunctionEnd

Function un.AcDataLeave
  StrCpy $AcRemoveData "0"
  ${NSD_GetState} $AcRemoveRadio $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $AcRemoveData "1"
  ${EndIf}
FunctionEnd

!endif
