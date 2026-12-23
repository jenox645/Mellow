; MellowDLP's additions to Tauri's installer (tauri.bundle.conf.json's bundle.windows.nsis.installerHooks);
; the template itself is installer.nsi.

!macro NSIS_HOOK_PREINSTALL
  ; An update copies the new files over the old ones and leaves what the new version no longer has: two
  ; yt_dlp-<version>.dist-info folders, and the app took the older one's version for its own yt-dlp's.
  ; The previous version's libraries go first, as the classic installer does ([InstallDelete]).
  ; Tauri asks to close a running app only after this hook: ask here, so an update cancelled at that
  ; question has deleted nothing (Tauri's own check then finds nothing running)
  !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
  RMDir /r "$INSTDIR\backend\_internal"
!macroend
