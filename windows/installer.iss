; Inno Setup 6. Compile with build_installer.ps1 from a clean PyInstaller build.
#ifndef AppVersion
  #error Missing AppVersion
#endif
#define RunKey "Software\Microsoft\Windows\CurrentVersion\Run"
[Setup]
AppId=MrALWClip.Windows
AppName=MrALW Clip
AppVersion={#AppVersion}
AppPublisher=MrALW Clip
AppPublisherURL=https://github.com/alwaleedalharti/MrALW-Clips-Public
VersionInfoVersion={#AppVersion}
VersionInfoCompany=MrALW Clip
VersionInfoProductName=MrALW Clip
VersionInfoDescription=MrALW Clip Setup
VersionInfoProductVersion={#AppVersion}
AppSupportURL=https://github.com/alwaleedalharti/MrALW-Clips-Public
DefaultDirName={localappdata}\Programs\MrALW Clip
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
UninstallDisplayIcon={app}\MrALWClip.exe
SetupIconFile=app.ico
OutputDir=dist
#ifdef PriorFixture
OutputBaseFilename=UpgradeFixture
#else
OutputBaseFilename=MrALWClip-Setup
#endif
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UsePreviousTasks=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
#if FileExists(AddBackslash(CompilerPath) + "Languages\Arabic.isl")
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
#endif

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked; Check: not HasShortcut
Name: startup; Description: "{cm:AutoStartProgram,MrALW Clip}"; Flags: unchecked; Check: not HasStartup

[Files]
Source: "dist\MrALWClip\MrALWClip.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\MrALWClip\Start-Diagnostic.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\MrALWClip\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs
Source: "dist\installed.sha256"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\MrALW Clip"; Filename: "{app}\MrALWClip.exe"
Name: "{userdesktop}\MrALW Clip"; Filename: "{app}\MrALWClip.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "{#RunKey}"; ValueType: string; ValueName: "MrALWClip"; ValueData: """{app}\MrALWClip.exe"" --startup"; Check: RegisterStartup

[Run]
Filename: "{app}\MrALWClip.exe"; Description: "{cm:LaunchProgram,MrALW Clip}"; Flags: nowait postinstall skipifsilent

[Code]
var
  Previous: TArrayOfString;

function HasShortcut: Boolean;
begin
  Result := FileExists(ExpandConstant('{userdesktop}\MrALW Clip.lnk'));
end;

function HasStartup: Boolean;
begin
  Result := RegValueExists(HKCU, '{#RunKey}', 'MrALWClip');
end;

function RegisterStartup: Boolean;
begin
  Result := HasStartup or WizardIsTaskSelected('startup');
end;

function Attributes(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

// Retire only unchanged dependency files in the previous installation's
// inventory. Never follow junctions, accept parent paths or delete a folder.
function OwnedPath(Rel: String): Boolean;
var
  I: Integer;
  Base: String;
begin
  Result := False;
  if (Copy(Rel, 1, 10) <> '_internal\') or (Pos('..', Rel) > 0) or
     (Pos(':', Rel) > 0) or (Pos('/', Rel) > 0) then exit;
  Base := ExpandConstant('{app}\');
  for I := 1 to Length(Rel) do
    if Rel[I] = '\' then
      if (Attributes(Base + Copy(Rel, 1, I - 1)) and $400) <> 0 then exit;
  Result := (Attributes(Base + Rel) and $400) = 0;
end;

procedure RetireFiles;
var
  Current: TArrayOfString;
  Names: TStringList;
  I: Integer;
  Rel, Path: String;
begin
  if GetArrayLength(Previous) = 0 then exit;
  if not LoadStringsFromFile(ExpandConstant('{app}\installed.sha256'), Current) then exit;
  Names := TStringList.Create;
  try
    for I := 0 to GetArrayLength(Current) - 1 do
      Names.Add(Copy(Current[I], 67, 65535));
    Names.Sorted := True;
    for I := 0 to GetArrayLength(Previous) - 1 do begin
      Rel := Copy(Previous[I], 67, 65535);
      if (Names.IndexOf(Rel) < 0) and OwnedPath(Rel) then begin
        Path := ExpandConstant('{app}\') + Rel;
        if FileExists(Path) and (GetSHA256OfFile(Path) = Copy(Previous[I], 1, 64)) then
          if not DeleteFile(Path) then Log('Obsolete dependency still in use');
      end;
    end;
  finally
    Names.Free;
  end;
end;

procedure CurStepChanged(Step: TSetupStep);
begin
  if Step = ssInstall then
    LoadStringsFromFile(ExpandConstant('{app}\installed.sha256'), Previous);
  if Step = ssPostInstall then begin
    try
      RetireFiles;
    except
      Log('Skipped cleanup of obsolete dependencies');
    end;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Command: String;
begin
  if (Step = usUninstall) and
     RegQueryStringValue(HKCU, '{#RunKey}', 'MrALWClip', Command) and
     (CompareText(Command, ExpandConstant('"{app}\MrALWClip.exe" --startup')) = 0) then
    RegDeleteValue(HKCU, '{#RunKey}', 'MrALWClip');
end;
