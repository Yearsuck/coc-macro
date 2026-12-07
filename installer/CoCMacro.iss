; Installer for CoC Macro (Inno Setup 6). Built by scripts\build_installer.ps1, which passes the version.
; Per user, no administrator rights. It installs the same one-file CoCMacro.exe that is published on its own, so the
; in-app updater keeps working (it replaces that exe in place). Settings and recordings live in data\ next to it and
; are never touched, also not on uninstall.
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{7C1F2B0A-5E3D-4B7E-9C41-2A8D6F90B3C5}
AppName=CoC Macro
AppVersion={#Version}
AppPublisher=CoC Macro
DefaultDirName={localappdata}\Programs\CoCMacro
DisableProgramGroupPage=yes
DisableDirPage=no
DirExistsWarning=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\cocmacro\webui\icon.ico
UninstallDisplayIcon={app}\CoCMacro.exe
OutputDir=..\dist
OutputBaseFilename=CoCMacro-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\CoCMacro.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\CoC Macro"; Filename: "{app}\CoCMacro.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\CoC Macro"; Filename: "{app}\CoCMacro.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[UninstallDelete]
; what the in-app updater leaves behind (the previous build); data\ is not listed on purpose
Type: files; Name: "{app}\CoCMacro.old.exe"
Type: files; Name: "{app}\CoCMacro.new.exe"

[Run]
Filename: "{app}\CoCMacro.exe"; Description: "{cm:LaunchProgram,CoC Macro}"; Flags: nowait postinstall skipifsilent
