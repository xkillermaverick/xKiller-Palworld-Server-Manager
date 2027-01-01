; The installer for Windows. tools/build_app.py runs it with Inno Setup and fills in Version, Source, Out, OutName, Machine,
; and Agreement and AgreementVersion: the words of the user agreement and its number.
; It asks if the app is for you or for everybody on the computer. Only the second one needs an administrator.
; Without anybody in front of it:   ...-setup.exe /VERYSILENT /ALLUSERS /AGREE=yes /TASKS=desktop /DEFAULTS="interface.theme=dark;piece_update.python=own"
; AGREE=yes accepts the agreement for everybody who uses the computer. The installer with every program of the clan showed the same words already and says their number instead. More in src\xkpal\core\installed.py

#define Name "xKiller Outpost"
; The name until version 3.6.
#define Before "xKiller Palworld Server Manager"
#define Program Name + ".exe"
#define Home "https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager"
#define Identity "xKillerClan.PalworldServerManager"
; What newest.iss asks the website about.
#define NewestOf "outpost"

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
; The same folder as the other programs of the clan. A copy that is installed already is renewed where it is.
DefaultDirName={autopf}\xKiller Clan\{#Name}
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
LicenseFile={#Agreement}
OutputDir={#Out}
OutputBaseFilename={#OutName}
SetupIconFile={#Source}\app\src\xkpal\assets\images\app.ico
UninstallDisplayIcon={app}\{#Program}
UninstallDisplayName={#Name}
WizardStyle=modern dynamic
WizardSmallImageFile=setup.png
WizardImageFile=side.png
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
; The shortcuts with the name from before. The same ones with the new name come instead.
Type: files; Name: "{autoprograms}\{#Before}.lnk"
Type: files; Name: "{autodesktop}\{#Before}.lnk"; Tasks: desktop

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; A service, the taskbar and the start together with Windows can still point at the program under its name from before.
Source: "{#Source}\{#Program}"; DestDir: "{app}"; DestName: "{#Before}.exe"; Check: HadName; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Program}"; AppUserModelID: "{#Identity}"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Program}"; AppUserModelID: "{#Identity}"; Tasks: desktop

[Run]
Filename: "{app}\{#Program}"; Description: "Open it now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\agreed.txt"
Type: files; Name: "{app}\defaults.txt"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"

[Registry]
; The app itself writes this when it is asked to open together with Windows. It must not stay behind.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "{#Name}"; ValueType: none; Flags: uninsdeletevalue dontcreatekey
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "{#Before}"; ValueType: none; Flags: uninsdeletevalue dontcreatekey
; What the preloader has to know before the app is there: whether it is wanted, and its colors.
Root: HKCU; Subkey: "Software\xKiller Clan\{#Name}"; ValueType: none; Flags: uninsdeletekey dontcreatekey
Root: HKCU; Subkey: "Software\xKiller Clan\{#Before}"; ValueType: none; Flags: deletekey uninsdeletekey dontcreatekey
Root: HKCU; Subkey: "Software\xKiller Clan"; ValueType: none; Flags: uninsdeletekeyifempty dontcreatekey

[Messages]
FinishedLabel=The app is installed. Your settings and backups are kept among your own files, and stay when you uninstall it.

#include "newest.iss"

[Code]
const
  ServicesKey = 'SYSTEM\CurrentControlSet\Services';
  ServiceStart = 'xkiller-palworld';

var
  Paused: TArrayOfString;

// Says so first when this version is out of date. Then the user decides.
function InitializeSetup(): Boolean;
begin
  Result := MayGoOn('{#Version}');
end;

// Was the app here before it got its new name?
function HadName(): Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\{#Before}.exe'));
end;

// The services that run the app from the folder of this installation.
function OwnServices(): TArrayOfString;
var
  Names, Found: TArrayOfString;
  Command: String;
  At: Integer;
begin
  SetArrayLength(Found, 0);
  if RegGetSubkeyNames(HKLM, ServicesKey, Names) then
    for At := 0 to GetArrayLength(Names) - 1 do
      if (Pos(ServiceStart, Lowercase(Names[At])) = 1)
        and RegQueryStringValue(HKLM, ServicesKey + '\' + Names[At], 'ImagePath', Command)
        and (Pos(Lowercase(ExpandConstant('{app}')) + '\', Lowercase(Command)) > 0) then
      begin
        SetArrayLength(Found, GetArrayLength(Found) + 1);
        Found[GetArrayLength(Found) - 1] := Names[At];
      end;
  Result := Found;
end;

// Gives the code of Windows' own program for services. The user who set a service up may start and stop it.
function AskServices(Words: String): Integer;
var
  Code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\sc.exe'), Words, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := -1;
  Result := Code;
end;

// Stops a service and waits for its end. The Palworld server itself goes on all the time.
function StopService(Name: String): Boolean;
var
  Tries, Code: Integer;
begin
  Code := AskServices('stop ' + Name);
  // 1061: it is ending. 1062: it does not run, which every further "stop" says as soon as it has ended.
  for Tries := 1 to 120 do
  begin
    if (Code <> 0) and (Code <> 1061) then
      Break;
    Sleep(500);
    Code := AskServices('stop ' + Name);
  end;
  Result := Code = 1062;
end;

// Files that a service uses cannot be replaced.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  At: Integer;
begin
  Result := '';
  Paused := OwnServices();
  for At := 0 to GetArrayLength(Paused) - 1 do
    if not StopService(Paused[At]) then
      Result := 'The service ' + Paused[At] + ' does not stop. Turn it off in the settings of the app, then try again.';
end;

// Was the agreement accepted before, with /AGREE? A number is the one that somebody accepted in the installer with every program.
function AgreedBefore(): Boolean;
var
  Said: String;
begin
  Said := Lowercase(ExpandConstant('{param:AGREE|}'));
  Result := (Said = 'yes') or (StrToIntDef(Said, 0) >= {#AgreementVersion});
end;

function ShouldSkipPage(Page: Integer): Boolean;
begin
  Result := (Page = wpLicense) and AgreedBefore();
end;

procedure InitializeWizard();
begin
  if AgreedBefore() then
    WizardForm.LicenseAcceptedRadio.Checked := True;
end;

// Tells the app that this user accepted the agreement here, so it does not ask again. Without the page, and without /AGREE, nobody was asked.
// An update keeps what was said at the first installation.
procedure CurStepChanged(Step: TSetupStep);
var
  Who: String;
  Wanted: TArrayOfString;
begin
  if Step <> ssPostInstall then
    Exit;
  Who := GetUserNameString();
  if Lowercase(ExpandConstant('{param:AGREE|}')) = 'yes' then
    Who := '*';
  if AgreedBefore() or not WizardSilent then
    SaveStringToFile(ExpandConstant('{app}\agreed.txt'), '{#AgreementVersion} ' + Who, False);
  SetArrayLength(Wanted, 1);
  Wanted[0] := ExpandConstant('{param:DEFAULTS|}');
  if Wanted[0] <> '' then
    SaveStringsToUTF8File(ExpandConstant('{app}\defaults.txt'), Wanted, False);
end;

// Also after a setup that was stopped halfway, so that a server is never left alone.
procedure DeinitializeSetup();
var
  At: Integer;
begin
  for At := 0 to GetArrayLength(Paused) - 1 do
    AskServices('start ' + Paused[At]);
end;

// A service belongs to the app, so it goes with it. The app saves the world and closes the server first.
procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Left: TArrayOfString;
  At, Code: Integer;
begin
  if (Step <> usUninstall) or (GetArrayLength(OwnServices()) = 0) then
    Exit;
  Exec(ExpandConstant('{app}\{#Program}'), '--at-boot forget', '', SW_HIDE, ewWaitUntilTerminated, Code);
  // Those of somebody else on this computer, whose settings this user does not have.
  Left := OwnServices();
  for At := 0 to GetArrayLength(Left) - 1 do
    if StopService(Left[At]) then
      AskServices('delete ' + Left[At]);
end;
