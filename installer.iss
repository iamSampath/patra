; Inno Setup script: turns the PyInstaller folder into Patra-Setup.exe
#define AppVersion GetEnv("PATRA_VERSION")
#if AppVersion == ""
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6C1E4E2B-7B1F-4E7A-9D5E-5A7A1C0F7A11}
AppName=Patra
AppVersion={#AppVersion}
AppPublisher=Sampath Medarametla
DefaultDirName={localappdata}\Programs\Patra
DefaultGroupName=Patra
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=Patra-Setup-{#AppVersion}
SetupIconFile=assets\patra.ico
UninstallDisplayIcon={app}\Patra.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "pdfassoc"; Description: "Open PDF files with Patra"; Flags: unchecked

[Files]
Source: "dist\Patra\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Patra"; Filename: "{app}\Patra.exe"
Name: "{group}\Uninstall Patra"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Patra"; Filename: "{app}\Patra.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "Patra.pdf"; ValueData: ""; Flags: uninsdeletevalue; Tasks: pdfassoc
Root: HKCU; Subkey: "Software\Classes\Patra.pdf"; ValueType: string; ValueName: ""; ValueData: "PDF Document"; Flags: uninsdeletekey; Tasks: pdfassoc
Root: HKCU; Subkey: "Software\Classes\Patra.pdf\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Patra.exe,0"; Tasks: pdfassoc
Root: HKCU; Subkey: "Software\Classes\Patra.pdf\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Patra.exe"" ""%1"""; Tasks: pdfassoc

[Run]
Filename: "{app}\Patra.exe"; Description: "Start Patra"; Flags: nowait postinstall skipifsilent
