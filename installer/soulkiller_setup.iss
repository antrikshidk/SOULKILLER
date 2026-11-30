; Inno Setup 6 Script for SOULKILLER
; Compile with: iscc installer\soulkiller_setup.iss

#define MyAppName "SOULKILLER"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "antrikshidk"
#define MyAppURL "https://github.com/antrikshidk/SOULKILLER"
#define MyAppExeName "Start_SOULKILLER.bat"

[Setup]
AppId={{8F9E4A11-3C7E-4D62-9A25-5B1D2E9F0107}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=SOULKILLER_Setup
SetupIconFile=..\assets\soulkiller_relic.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\assets\soulkiller_relic.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: ".git\*,.venv\*,.env,config.json,data\*,logs\*,node_modules\*,installer\Output\*,*.db,*.sqlite*,*.log"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\soulkiller_relic.ico"; WorkingDir: "{app}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\soulkiller_relic.ico"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File ""{app}\installer\setup_wizard.ps1"" -SourceRoot ""{app}"""; Description: "Configure Music Library & Python runtime"; Flags: nowait postinstall skipifsilent

[Code]
var
  MusicDirPage: TInputDirWizardPage;

procedure InitializeWizard;
begin
  MusicDirPage := CreateInputDirPage(
    wpSelectDir,
    'Select Music Library Folder',
    'Where should SOULKILLER scan and store your local lossless audio?',
    'Select a folder for DOWNLOAD_DIR, then click Next.',
    False,
    ''
  );
  MusicDirPage.Add('');
  MusicDirPage.Values[0] := ExpandConstant('{userdocs}\..\Music');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  EnvText, ConfigText, MusicPath, JsonMusicPath: String;
begin
  if CurStep = ssPostInstall then
  begin
    MusicPath := MusicDirPage.Values[0];
    JsonMusicPath := MusicPath;
    StringChangeEx(JsonMusicPath, '\', '\\', True);

    if not FileExists(ExpandConstant('{app}\.env')) then
    begin
      EnvText :=
        'DOWNLOAD_DIR="' + MusicPath + '"' + #13#10 +
        'DATABASE_DIR="./data"' + #13#10 +
        'WEB_GUI_LOCATION="./frontend/dist"' + #13#10 +
        'HOST="127.0.0.1"' + #13#10 +
        'DOWNTIFY_PORT="80"' + #13#10 +
        'SLSKD_URL="http://127.0.0.1:5030"' + #13#10 +
        'SLSKD_API_KEY=""' + #13#10;
      SaveStringToFile(ExpandConstant('{app}\.env'), EnvText, False);
    end;

    if not FileExists(ExpandConstant('{app}\config.json')) then
    begin
      ConfigText :=
        '{' + #13#10 +
        '  "download_dir": "' + JsonMusicPath + '",' + #13#10 +
        '  "database_dir": "./data",' + #13#10 +
        '  "host": "127.0.0.1",' + #13#10 +
        '  "port": 80,' + #13#10 +
        '  "hud_glass_opacity": 50' + #13#10 +
        '}' + #13#10;
      SaveStringToFile(ExpandConstant('{app}\config.json'), ConfigText, False);
    end;
  end;
end;
