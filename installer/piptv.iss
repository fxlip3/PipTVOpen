; The PipTV installer (Inno Setup). Compiled by tools/build_installer.py, which makes the folder dist\PipTV
; first and passes the version in the environment. Not meant to be compiled by hand.
;
; Rules it keeps:
;   - installs for the current user only, without administrator rights;
;   - nothing starts with Windows: no startup entry, no service, no scheduled task;
;   - uninstalling never touches the library (the user's videos) and keeps the settings unless the user says
;     otherwise.

#define AppVersion GetEnv("PIPTV_VERSION")
#define AppVersionNumbers GetEnv("PIPTV_VERSION_NUMBERS")
#if AppVersion == "" || AppVersionNumbers == ""
  #error Run "python tools/build_installer.py": it sets the version and builds dist\PipTV first.
#endif
#define Program AddBackslash(SourcePath) + "..\dist\PipTV"
#if !FileExists(Program + "\PipTV.exe") || !FileExists(Program + "\ffmpeg\ffmpeg.exe") || !FileExists(Program + "\roku-app\manifest")
  #error dist\PipTV is not complete. Run "python tools/build_installer.py".
#endif

[Setup]
; Never change AppId: it is how a new version finds the one already installed.
AppId={{2EC8955B-2388-4157-9FED-260E95F2E22B}
AppName=PipTV
AppVersion={#AppVersion}
AppVerName=PipTV {#AppVersion}
AppPublisher=PipTV (open source)
VersionInfoVersion={#AppVersionNumbers}
VersionInfoDescription=PipTV Setup
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\PipTV
DefaultGroupName=PipTV
DisableProgramGroupPage=yes
AllowNoIcons=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
SetupIconFile=..\assets\piptv.ico
UninstallDisplayIcon={app}\PipTV.exe
UninstallDisplayName=PipTV
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=PipTV-Setup-{#AppVersion}
; ffmpeg.exe and ffprobe.exe are 110 MB each and nearly the same inside: a dictionary larger than one of them
; lets the second cost almost nothing (the download is about 70 MB smaller). Installing then needs about
; 256 MB of memory for a moment.
Compression=lzma2/ultra64
SolidCompression=yes
LZMADictionarySize=262144
LZMANumBlockThreads=1
; The program holds this name while it runs (installer/launcher.py): Setup and the uninstaller ask the user to
; close PipTV first.
AppMutex=PipTV.Running
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[CustomMessages]
en.RemoveSettings=Also remove PipTV's settings and watch progress from this computer?%n%n%1%n%nYour videos are never removed. Choose No if you may install PipTV again.
ptbr.RemoveSettings=Remover também os ajustes do PipTV e o progresso do que foi assistido?%n%n%1%n%nSeus vídeos nunca são removidos. Escolha Não se pretende instalar o PipTV de novo.
en.WebViewMissing=PipTV's window needs Microsoft Edge WebView2, which was not found on this computer. It is a free part of Windows, made by Microsoft.%n%nOpen Microsoft's download page now?
ptbr.WebViewMissing=A janela do PipTV precisa do Microsoft Edge WebView2, que não foi encontrado neste computador. É uma parte gratuita do Windows, feita pela Microsoft.%n%nAbrir agora a página de download da Microsoft?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Program}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; One entry in the Start Menu (no folder). /NOICONS on the command line skips it.
Name: "{autoprograms}\PipTV"; Filename: "{app}\PipTV.exe"; WorkingDir: "{app}"; Check: WantStartMenu
Name: "{autodesktop}\PipTV"; Filename: "{app}\PipTV.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
; Offered at the end, only when a person is installing (never in a silent install).
Filename: "{app}\PipTV.exe"; Description: "{cm:LaunchProgram,PipTV}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebViewKey = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebViewPage = 'https://developer.microsoft.com/microsoft-edge/webview2/';

function WantStartMenu: Boolean;
begin
  Result := not WizardNoIcons;
end;

function HasVersion(const Root: Integer; const Key: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

{ The window is drawn by Microsoft Edge WebView2. Windows 11 has it; nearly every Windows 10 got it from
  Microsoft's updates, but not all. }
function WebViewInstalled: Boolean;
begin
  Result := HasVersion(HKLM32, 'SOFTWARE\' + WebViewKey) or HasVersion(HKLM64, 'SOFTWARE\' + WebViewKey)
    or HasVersion(HKCU, 'Software\' + WebViewKey);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and not WebViewInstalled then
    if SuppressibleMsgBox(CustomMessage('WebViewMissing'), mbConfirmation, MB_YESNO, IDNO) = IDYES then
      ShellExec('open', WebViewPage, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

{ What PipTV itself writes in its settings folder, by name. Anything else a person may have put there stays,
  and then the folder stays too. }
procedure RemoveSettings(const Folder: String);
begin
  DeleteFile(Folder + '\config.json');
  DeleteFile(Folder + '\progress.json');
  DeleteFile(Folder + '\server.json');
  DeleteFile(Folder + '\queue.json');
  DeleteFile(Folder + '\tv_screenshot.png');
  DelTree(Folder + '\cache', True, True, True);
  DelTree(Folder + '\logs', True, True, True);
  RemoveDir(Folder);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Folder: String;
begin
  { A silent uninstall has nobody to ask: the settings stay. }
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent then
    exit;
  Folder := ExpandConstant('{userappdata}\PipTV');
  { Asked with "No" as the answer of the Enter key. }
  if DirExists(Folder) then
    if SuppressibleMsgBox(FmtMessage(CustomMessage('RemoveSettings'), [Folder]), mbConfirmation,
                          MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      RemoveSettings(Folder);
end;
