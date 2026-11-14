; Inno Setup script for FM24 Companion (scripts/build_release.py fills @VER@, @SRC@, @OUT@ and compiles it).
; Per-user install (no admin rights), Start-menu entries, optional desktop icon, uninstaller.
; Your data (snapshots, config) lives in the install folder's data\ and is kept on update and uninstall (the code folder
; fmcompanion\ is removed with its caches).
#define Name "FM24 Companion"
#define Ver "@VER@"

[Setup]
AppId={{6C1F7B0E-3E0B-4C61-9F4C-2B9E4D1A7C24}
AppName={#Name}
AppVersion={#Ver}
AppPublisher=FM24 Companion contributors
DefaultDirName={localappdata}\Programs\FM24 Companion
DefaultGroupName={#Name}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=@OUT@
OutputBaseFilename=FM24Companion-{#Ver}-Setup
SetupIconFile=@SRC@\fmcompanion\web\app.ico
UninstallDisplayIcon={app}\fmcompanion\web\app.ico
LicenseFile=@SRC@\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "@SRC@\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion; Excludes: "start.bat,Install (Start menu).bat,Uninstall (Start menu).bat"

[Icons]
Name: "{group}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s -m fmcompanion.app"; WorkingDir: "{app}"; IconFilename: "{app}\fmcompanion\web\app.ico"
Name: "{group}\{#Name} - stop"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s -m fmcompanion.app --stop"; WorkingDir: "{app}"; IconFilename: "{app}\fmcompanion\web\app.ico"
Name: "{group}\Uninstall {#Name}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s -m fmcompanion.app"; WorkingDir: "{app}"; IconFilename: "{app}\fmcompanion\web\app.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-s -m fmcompanion.app"; WorkingDir: "{app}"; Description: "Start {#Name} now"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\python\pythonw.exe"; Parameters: "-s -m fmcompanion.app --stop"; WorkingDir: "{app}"; Flags: runhidden; RunOnceId: "StopServer"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\fmcompanion"
