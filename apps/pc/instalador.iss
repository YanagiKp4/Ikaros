; Instala solo para la persona, sin pedir permiso de administrador.
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6E0B6C55-6F0B-4C0B-9C1E-1B7A5D2F4A31}
AppName=Ikaros
AppVersion={#Version}
AppPublisher=Ikaros
DefaultDirName={localappdata}\Programs\Ikaros
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=dist
OutputBaseFilename=Instalar-Ikaros
SetupIconFile=build\ikaros.ico
UninstallDisplayIcon={app}\Ikaros.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Ikaros\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "build\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView

[Icons]
Name: "{userprograms}\Ikaros"; Filename: "{app}\Ikaros.exe"
Name: "{userdesktop}\Ikaros"; Filename: "{app}\Ikaros.exe"

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando un componente de Microsoft..."; Check: NeedsWebView
Filename: "{app}\Ikaros.exe"; Description: "Abrir Ikaros"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/im Ikaros.exe /f"; Flags: runhidden; RunOnceId: "cerrar"

; Al desinstalar no queda nada: ni ajustes, ni modelos, ni la sesión.
[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Ikaros"

[Code]
const
  WebViewKey = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function NeedsWebView: Boolean;
var
  Version: String;
begin
  Result := not (
    RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\' + WebViewKey, 'pv', Version) or
    RegQueryStringValue(HKCU, 'Software\' + WebViewKey, 'pv', Version))
    or (Version = '') or (Version = '0.0.0.0');
end;

// La X solo esconde a Ikaros: para reemplazarlo hay que terminarlo.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/im Ikaros.exe /f', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1000);
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Ikaros');
end;
