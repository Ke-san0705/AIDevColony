[Setup]
AppId=Ke-san0705.AIDevColony
AppName=AI Dev Colony
AppVersion=0.13.2
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\AIDevColony
DisableDirPage=yes
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\AIDevColony.exe
OutputDir=..\dist
OutputBaseFilename=AIDevColony-Setup
WizardStyle=modern
RestartApplications=no

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Files]
Source: "..\dist\AIDevColony.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\AI Dev Colony"; Filename: "{app}\AIDevColony.exe"
Name: "{userdesktop}\AI Dev Colony"; Filename: "{app}\AIDevColony.exe"

[Run]
Filename: "{app}\AIDevColony.exe"; Description: "AI Dev Colony を開く"; Flags: nowait postinstall skipifsilent
