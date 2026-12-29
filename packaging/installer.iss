; AppVersion is normally injected by build_setup.py via /DAppVersion=x.y.z
#ifndef AppVersion
  #define AppVersion "2.17.0"
#endif

[Setup]
; Paths below are relative to the repository root (this file is in packaging/)
SourceDir=..
AppName=MellowDLP
AppVersion={#AppVersion}
DefaultDirName={autopf}\MellowDLP
SetupIconFile=assets\mellow.ico
WizardImageFile=assets\wizard_large.bmp
WizardSmallImageFile=assets\wizard_small.bmp
OutputDir=dist
OutputBaseFilename=MellowDLP_Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
DisableDirPage=no
DisableProgramGroupPage=yes
DisableWelcomePage=no
UninstallDisplayIcon={app}\MellowDLP.exe
; Signed when build_setup.py says how (/DSign and /Smellow=…, docs/WINDOWS_SIGNING.md): the setup and the
; uninstaller it writes. The files inside are signed before
#ifdef Sign
SignTool=mellow
SignedUninstaller=yes
#endif

[Tasks]
Name: desktopicon; Description: "Create desktop shortcut"

[InstallDelete]
; The previous version's libraries: the new ones replace them as a whole
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; The one-folder build: nothing to unpack at each start (the portable exe has to)
Source: "dist\MellowDLP-app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\MellowDLP"; Filename: "{app}\MellowDLP.exe"; IconFilename: "{app}\MellowDLP.exe"
Name: "{autodesktop}\MellowDLP"; Filename: "{app}\MellowDLP.exe"; Tasks: desktopicon; IconFilename: "{app}\MellowDLP.exe"

[Run]
Filename: "{app}\MellowDLP.exe"; Description: "Launch MellowDLP"; Flags: nowait postinstall skipifsilent
