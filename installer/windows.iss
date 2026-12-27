; Windows installer for the KatoScan desktop app (Inno Setup 6.3+).
; Built by .github/workflows/desktop.yml after tools/build_desktop.py:
;     iscc installer\windows.iss
; Installs for the current user only (no administrator needed), adds Start
; menu and desktop shortcuts, and offers to open the app at the end.
; One x64 build: Windows on ARM laptops run it through Windows' built-in x64
; emulation. The user's batches are kept in %LOCALAPPDATA%\KatoScan and
; uninstalling asks whether to delete them too (the app's own "Uninstall" button
; runs this uninstaller silently after deleting them itself).

#define AppName "KatoScan"
; The app was called "FEC Combined" before: same AppId, so this installer
; updates that install (its Settings > Apps entry becomes KatoScan), and the
; old folder and shortcuts are removed below. The app moves the old data
; folder to the new name itself the first time it opens (desktop.py).
#define OldAppName "FEC Combined"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6F2B8E61-3C55-4E0B-9A0B-FEC0C0B1E2D3}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=KatoScan team
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UsePreviousAppDir=no
UsePreviousGroup=no
; reinstalling after an uninstall: just use the folder, don't ask about it
DirExistsWarning=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\backend\dist
OutputBaseFilename=KatoScan-Setup-Windows
SetupIconFile=..\backend\assets\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
Type: filesandordirs; Name: "{autopf}\{#OldAppName}"
Type: files; Name: "{autoprograms}\{#OldAppName}.lnk"
Type: files; Name: "{autodesktop}\{#OldAppName}.lnk"

[Files]
Source: "..\backend\dist\KatoScan\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Open {#AppName} now"; Flags: nowait postinstall skipifsilent

[Code]
// Uninstalling from Windows Settings: ask whether the saved batches go too.
// Silent uninstalls (the app's own Uninstall button) skip the question: the app
// has already deleted them by then.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\{#AppName}');
    if not DirExists(DataDir) then
      DataDir := ExpandConstant('{localappdata}\{#OldAppName}');  // never opened since the rename
    if DirExists(DataDir) and (not UninstallSilent) then
      if MsgBox('Also delete your saved batches and results?' + #13#10#13#10 +
                'They are in ' + DataDir + '.' + #13#10 +
                'Choose No to keep them for when you install the app again.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
