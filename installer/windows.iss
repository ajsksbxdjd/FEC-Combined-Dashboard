; Windows installer for the FEC Combined desktop app (Inno Setup 6.3+).
; Built by .github/workflows/desktop.yml after tools/build_desktop.py:
;     iscc installer\windows.iss
; Installs for the current user only (no administrator needed), adds Start
; menu and desktop shortcuts, and offers to open the app at the end.
; One x64 build: Windows on ARM laptops run it through Windows' built-in x64
; emulation. The user's batches are kept in %LOCALAPPDATA%\FEC Combined and
; are NOT removed on uninstall.

#define AppName "FEC Combined"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6F2B8E61-3C55-4E0B-9A0B-FEC0C0B1E2D3}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=FEC Combined team
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\backend\dist
OutputBaseFilename=FEC-Combined-Setup-Windows
SetupIconFile=..\backend\assets\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\backend\dist\FEC Combined\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Open {#AppName} now"; Flags: nowait postinstall skipifsilent
