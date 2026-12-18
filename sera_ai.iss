; Installer of SERA AI for Inno Setup 6 or 7. build_installer.ps1 prepares the folder build\stage and runs this file.
#define AppName "SERA AI"
#define AppVersion "1.0.0"

[Setup]
AppId={{7C0F2C5E-5E0B-4C0B-9B4E-5E7A41D3A9F1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=SERA AI
DefaultDirName={localappdata}\Programs\SERA AI
DisableProgramGroupPage=yes
DisableDirPage=auto
; For the current user only. No administrator rights, and SERA may write her settings into her own folder.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; Setup and Uninstall ask to close SERA first when she is running.
AppMutex=SERA_AI_DESKTOP
OutputDir=build\installer
OutputBaseFilename=SERA_AI_Setup_{#AppVersion}
SetupIconFile=sera_icon.ico
UninstallDisplayIcon={app}\sera_icon.ico
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"
Name: "autostart"; Description: "Start SERA AI when Windows starts"; Flags: unchecked

[Files]
Source: "build\stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\sera_desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\sera_icon.ico"; HotKey: "ctrl+alt+s"; AppUserModelID: "SERA.AI.Desktop"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\sera_desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\sera_icon.ico"; AppUserModelID: "SERA.AI.Desktop"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\runtime\pythonw.exe"" ""{app}\sera_desktop.py"" --background"; Tasks: autostart
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#AppName}"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: """{app}\sera_desktop.py"""; WorkingDir: "{app}"; Description: "Start SERA AI now"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\.desktop_data"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\sera_gmail\__pycache__"
Type: filesandordirs; Name: "{app}\sera_whatsapp_desktop\__pycache__"
Type: files; Name: "{app}\*.log"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DirExists(ExpandConstant('{app}')) then
    if MsgBox('Delete your personal SERA files too?' + #13#10 + 'These are the Groq key, the Google sign-in, the WhatsApp Web login, contacts, settings and conversations.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{app}'), True, True, True);
end;
