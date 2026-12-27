; The installer for Windows. tools/build_app.py runs it with Inno Setup and fills in Version, Source, Out, OutName, Machine.
; It asks if the app is for you or for everybody on the computer. Only the second one needs an administrator.

#define Name "xKiller Palworld Server Manager"
#define Program Name + ".exe"
#define Home "https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager"
#define Identity "xKillerClan.PalworldServerManager"

[Setup]
; Never change this: it is how Windows knows that a newer version belongs to the one that is installed.
AppId={{6F0B1B52-5E0F-4C55-9C2B-6B7D1C1C7A41}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=xKiller Clan
AppPublisherURL={#Home}
AppSupportURL={#Home}/issues
AppUpdatesURL={#Home}/releases
VersionInfoVersion={#Version}
AppMutex={#Identity}
DefaultDirName={autopf}\{#Name}
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
UsedUserAreasWarning=no
MinVersion=10.0.17763
#if Machine == "arm64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
LicenseFile={#Source}\app\LICENSE
OutputDir={#Out}
OutputBaseFilename={#OutName}
SetupIconFile={#Source}\app\src\xkpal\assets\images\app.ico
UninstallDisplayIcon={app}\{#Program}
UninstallDisplayName={#Name}
WizardStyle=modern dynamic
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: desktop; Description: "Put a shortcut on the desktop"; Flags: unchecked

[InstallDelete]
; The files of an older version go first, so that nothing of it is left between the new ones.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\licenses"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Program}"; AppUserModelID: "{#Identity}"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Program}"; AppUserModelID: "{#Identity}"; Tasks: desktop

[Run]
Filename: "{app}\{#Program}"; Description: "Open it now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"

[Registry]
; The app itself writes this when it is asked to open together with Windows. It must not stay behind.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "{#Name}"; ValueType: none; Flags: uninsdeletevalue dontcreatekey

[Messages]
FinishedLabel=The app is installed. Your settings and backups are kept among your own files, and stay when you uninstall it.
