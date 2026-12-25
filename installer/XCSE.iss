; Inno Setup 6 script for XCSE - Xbox Cloud Save Editor 24.0.2
; Compile after building dist\XCSE\XCSE.exe:
;   ISCC.exe installer\XCSE.iss
; Output: Output\XCSE_v24.0.2_Setup.exe

#define MyAppName "XCSE - Xbox Cloud Save Editor"
#define MyAppVersion "24.0.2"
#define MyAppPublisher "Dagger Development Team"
#define MyAppCopyright "© 2026 Dagger Development Team"
#define MyAppExeName "XCSE.exe"

[Setup]
AppId={{9D83D1D6-3B9A-4C25-AF15-5FCE8B90C5E1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright={#MyAppCopyright}
VersionInfoVersion=24.0.2.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} Setup
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCopyright={#MyAppCopyright}
DefaultDirName={autopf}\XCSE
DefaultGroupName=XCSE
DisableProgramGroupPage=yes
OutputDir=..\Output
OutputBaseFilename=XCSE_v24.0.2_Setup
SetupIconFile=..\assets\xcse.ico
UninstallDisplayIcon={app}\XCSE.exe
UninstallDisplayName={#MyAppName}
LicenseFile=..\xbox_save_editor\nms_cloud\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=10.0
PrivilegesRequired=admin
CloseApplications=yes
SetupLogging=yes
; PyInstaller packages Python, Tcl/Tk and all required modules with the app.
; Windows 10/11 x64, the Xbox app and a signed-in Xbox account remain prerequisites
; for Xbox cloud features. The app never needs a separate Python install.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\XCSE\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\TESTING_REPORT.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\xbox_save_editor\nms_cloud\LICENSE"; DestDir: "{app}\docs"; DestName: "LICENSE-GPL-3.0.txt"; Flags: ignoreversion
Source: "..\xbox_save_editor\data\NOTICE.txt"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\xbox_save_editor\data\LICENSE-LGPL-3.0.txt"; DestDir: "{app}\docs"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\XCSE\XCSE - Xbox Cloud Save Editor"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autoprograms}\XCSE\User Guide"; Filename: "{app}\docs\README.md"
Name: "{autoprograms}\XCSE\Uninstall XCSE"; Filename: "{uninstallexe}"
Name: "{autodesktop}\XCSE - Xbox Cloud Save Editor"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch XCSE"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\docs"
