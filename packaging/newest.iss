; Is there a newer one? The installer asks the website before it begins, and then the person decides. All programs of the clan have a copy of this file.
; It asks for a list of names and versions and sends nothing. Without internet, without anybody in front of it (/SILENT, /VERYSILENT) and with /NEWEST=no it just goes on.
; Before this file: #define NewestOf "the name in the list of the website". In InitializeSetup: Result := MayGoOn('{#Version}');

#ifndef NewestAt
  #define NewestAt "https://xkillerclan.com"
#endif

[CustomMessages]
NewestHead=This version is out of date
NewestText=You have %1. Version %2 is out.
NewestGet=Get the new one
NewestStay=Continue with this one

[Code]
// What the website has, or nothing when it does not say.
function Newest(Which: String): String;
var
  Web: Variant;
  Said: String;
  At: Integer;
begin
  Result := '';
  try
    Web := CreateOleObject('WinHttp.WinHttpRequest.5.1');
    Web.SetTimeouts(3000, 3000, 3000, 3000);
    Web.Open('GET', '{#NewestAt}/api/apps/newest', False);
    Web.Send('');
    if Web.Status = 200 then
      Said := #10 + Web.ResponseText + #10;
  except
    Log('The website does not say which version is the newest: ' + GetExceptionMessage);
  end;
  At := Pos(#10 + Which + '=', Said);
  if At = 0 then
    Exit;
  Delete(Said, 1, At + Length(Which) + 1);
  Result := Trim(Copy(Said, 1, Pos(#10, Said) - 1));
end;

function MayGoOn(Own: String): Boolean;
var
  Found: String;
  Here, There: Int64;
  Code: Integer;
begin
  Result := True;
  if WizardSilent or (Lowercase(ExpandConstant('{param:NEWEST|}')) = 'no') then
    Exit;
  Found := Newest('{#NewestOf}');
  // Only a version, never any other words of a website.
  if not StrToVersion(Found, There) or not StrToVersion(Own, Here) or (ComparePackedVersion(Here, There) >= 0) then
    Exit;
  Result := TaskDialogMsgBox(CustomMessage('NewestHead'), FmtMessage(CustomMessage('NewestText'), [Own, Found]), mbInformation, MB_YESNO, [CustomMessage('NewestGet'), CustomMessage('NewestStay')], 0) = IDNO;
  if not Result then
    ShellExecAsOriginalUser('open', '{#NewestAt}/#/p/hub/apps', '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;
