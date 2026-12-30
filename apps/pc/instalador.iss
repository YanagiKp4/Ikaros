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
SetupIconFile=dist\Ikaros\ikaros.ico
UninstallDisplayIcon={app}\ikaros.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\Ikaros.exe"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\ikaros_pc"

[Files]
Source: "dist\Ikaros\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "build\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView

[Icons]
Name: "{userprograms}\Ikaros"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ikaros.py"""; IconFilename: "{app}\ikaros.ico"; AppUserModelID: "Ikaros"
Name: "{userdesktop}\Ikaros"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ikaros.py"""; IconFilename: "{app}\ikaros.ico"; AppUserModelID: "Ikaros"

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando un componente de Microsoft..."; Check: NeedsWebView
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ikaros.py"""; Description: "Abrir Ikaros"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\ikaros.py"" --salir"; RunOnceId: "cerrar"

; Al desinstalar no queda nada: ni ajustes, ni modelos, ni la sesión.
[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Ikaros"
Type: filesandordirs; Name: "{app}"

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

// La X solo esconde a Ikaros: para reemplazarlo hay que pedirle que termine.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Python: String;
begin
  Python := ExpandConstant('{app}\python\pythonw.exe');
  if FileExists(Python) then
    Exec(Python, ExpandConstant('"{app}\ikaros.py" --salir'), '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code);
  Result := '';
  if CheckForMutexes('IkarosPC') then
    Result := 'Ikaros está abierto. Haz clic derecho en su icono, junto al reloj, elige Salir y vuelve a abrir este instalador.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Ikaros');
end;
