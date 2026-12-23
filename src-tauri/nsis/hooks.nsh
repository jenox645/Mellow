; MellowDLP's additions to Tauri's installer (tauri.bundle.conf.json's bundle.windows.nsis.installerHooks);
; the template itself is installer.nsi.

; Closes a running MellowDLP as Tauri does (it asks first, unless silent or passive), then waits until its
; backend is gone, 10 s at most: Tauri waits for the window only, Windows ends the backend just after it
; (the shell's job object), and until then its files are locked. A running exe can't be deleted
!macro CloseMellowDLP
  !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
  StrCpy $0 0
  ${DoWhile} $0 < 40
    Delete "$INSTDIR\backend\mellowdlp-backend.exe"
    ${IfNotThen} ${FileExists} "$INSTDIR\backend\mellowdlp-backend.exe" ${|} ${ExitDo} ${|}
    Sleep 250
    IntOp $0 $0 + 1
  ${Loop}
!macroend

!macro NSIS_HOOK_PREINSTALL
  ; An update copies the new files over the old ones and leaves what the new version no longer has: two
  ; yt_dlp-<version>.dist-info folders, and the app took the older one's version for its own yt-dlp's.
  ; The previous version's libraries go first, as the classic installer does ([InstallDelete]).
  ; Tauri asks to close a running app only after this hook: ask here, so an update cancelled at that
  ; question has deleted nothing (Tauri's own check then finds nothing running)
  !insertmacro CloseMellowDLP
  RMDir /r "$INSTDIR\backend\_internal"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro CloseMellowDLP
!macroend
