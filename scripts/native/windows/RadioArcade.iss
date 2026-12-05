#define AppName "Radio Arcade"
#ifndef AppVersion
#define AppVersion "0.4.0"
#endif
[Setup]
AppId=AG7SU.RadioArcade.Standalone
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Radio Arcade
DefaultGroupName=Radio Arcade
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\..\dist
OutputBaseFilename=radio-arcade-standalone-windows-x64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Radio Arcade.exe
[Files]
Source: "..\..\..\dist\standalone\Radio Arcade\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Radio Arcade"; Filename: "{app}\Radio Arcade.exe"
Name: "{autodesktop}\Radio Arcade"; Filename: "{app}\Radio Arcade.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Run]
Filename: "{app}\Radio Arcade.exe"; Description: "Launch Radio Arcade"; Flags: nowait postinstall skipifsilent
