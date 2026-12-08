; Instalador do BLL Compras (Inno Setup 6).
; Compile com gerar_instalador.bat ou:
;   "C:\Users\<voce>\AppData\Local\Programs\Inno Setup 6\ISCC.exe" instalador.iss

#define MeuApp "BLL Compras"
#define MeuAppVersao "2.7.1"
#define MeuAppExe "BLL Compras.exe"
#define PastaBuild "dist\BLL Compras"

[Setup]
AppId={{7C4E2B1A-9F3D-4A6E-8B2C-5D1E0F3A9B47}
AppName={#MeuApp}
AppVersion={#MeuAppVersao}
AppVerName={#MeuApp} {#MeuAppVersao}
AppPublisher={#MeuApp}
VersionInfoVersion={#MeuAppVersao}.0
DefaultDirName={localappdata}\Programs\{#MeuApp}
DefaultGroupName={#MeuApp}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist
OutputBaseFilename=Instalador {#MeuApp} {#MeuAppVersao}
SetupIconFile=recursos\bll.ico
UninstallDisplayIcon={app}\{#MeuAppExe}
UninstallDisplayName={#MeuApp}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
MinVersion=10.0

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#PastaBuild}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Remove todo o conteúdo da instalação anterior antes de copiar a nova, para
; não sobrar nenhum arquivo de versões antigas. As planilhas e documentos do
; usuário ficam em Documentos\BLL Compras e não são tocados.
Type: filesandordirs; Name: "{app}\*"

[Icons]
Name: "{group}\{#MeuApp}"; Filename: "{app}\{#MeuAppExe}"
Name: "{group}\Desinstalar {#MeuApp}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MeuApp}"; Filename: "{app}\{#MeuAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MeuAppExe}"; Description: "Abrir o {#MeuApp} agora"; Flags: nowait postinstall skipifsilent
