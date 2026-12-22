; Inno Setup: erzeugt packaging\Output\openautoscore-setup.exe aus dist\openautoscore (PyInstaller).
; Bauen: ISCC packaging\openautoscore.iss   (build_windows.ps1 macht das)
; Installiert pro Benutzer (ohne Administrator-Abfrage). Referenzbilder, Config und Datenbank liegen unter
; %LOCALAPPDATA%\openautoscore und bleiben bei einer Deinstallation erhalten. Bei Installation und Update werden die
; Referenzbilder (frames\empty) geloescht: nach neuer Version, Kameraposition oder Licht muessen sie neu aufgenommen werden.
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6E1F7C52-3B0A-4F5D-9C0B-0A07A5C0DE01}
AppName=openautoscore
AppVersion={#AppVersion}
DefaultDirName={autopf}\openautoscore
DefaultGroupName=openautoscore
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=openautoscore-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\logos\installer\setup.ico
WizardImageFile=..\logos\installer\inno\wizard-164x314.bmp,..\logos\installer\inno\wizard-410x797.bmp
WizardSmallImageFile=..\logos\installer\inno\wizard-small-55x58.bmp,..\logos\installer\inno\wizard-small-138x140.bmp
UninstallDisplayIcon={app}\openautoscore.exe
UninstallDisplayName=openautoscore
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Symbol auf dem Desktop anlegen"; GroupDescription: "Zusaetzliche Symbole:"

[InstallDelete]
Type: files; Name: "{localappdata}\openautoscore\frames\empty\*.jpg"

[Files]
Source: "..\dist\openautoscore\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\openautoscore"; Filename: "{app}\openautoscore.exe"
Name: "{group}\openautoscore (im Netzwerk)"; Filename: "{app}\openautoscore.exe"; Parameters: "--lan"
Name: "{group}\openautoscore Demo (ohne Kameras)"; Filename: "{app}\openautoscore.exe"; Parameters: "--demo"
Name: "{autodesktop}\openautoscore"; Filename: "{app}\openautoscore.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\openautoscore.exe"; Description: "openautoscore jetzt starten"; Flags: nowait postinstall skipifsilent
