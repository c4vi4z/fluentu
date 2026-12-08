[Setup]
AppName=FluentU Bot
AppVersion=1.0
DefaultDirName={localappdata}\Programs\FluentUBot
DefaultGroupName=FluentU Bot
PrivilegesRequired=lowest
OutputDir=installer_out
OutputBaseFilename=FluentUBot-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\FluentUBot.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Snelkoppeling op het bureaublad"

[Files]
Source: "dist\FluentUBot\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\FluentU Bot"; Filename: "{app}\FluentUBot.exe"
Name: "{autodesktop}\FluentU Bot"; Filename: "{app}\FluentUBot.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FluentUBot.exe"; Parameters: "--setup"; StatusMsg: "Chrome downloaden (eenmalig, even geduld)..."; Flags: runhidden waituntilterminated
Filename: "{app}\FluentUBot.exe"; Description: "FluentU Bot starten"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\FluentUBot\chrome-win64"
Type: filesandordirs; Name: "{localappdata}\FluentUBot\chromedriver-win64"
