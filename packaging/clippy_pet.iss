; ClippyPet Inno Setup 安装脚本（每用户安装，便于 OTA 自动更新）
; 由 make_installer.py 调用：ISCC /DAppVersion=0.2.23 /DStageDir=... /DOutputDir=...
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef StageDir
  #define StageDir "..\build\installer\ClippyPet"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{8F5D2E7A-3C7B-4D1A-9F2E-5B7C9D1E3F4A}
AppName=ClippyPet
AppVersion={#AppVersion}
AppVerName=ClippyPet {#AppVersion}
AppPublisher=likanchen
AppPublisherURL=https://github.com/likanchen/clippy-pet-desktop
AppSupportURL=https://github.com/likanchen/clippy-pet-desktop/issues
AppUpdatesURL=https://github.com/likanchen/clippy-pet-desktop/releases
DefaultDirName={localappdata}\Programs\ClippyPet
DefaultGroupName=ClippyPet
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=ClippyPet-v{#AppVersion}-setup
SetupIconFile={#SourcePath}\..\clippy.ico
UninstallDisplayIcon={app}\ClippyPet-v{#AppVersion}.exe
UninstallDisplayName=ClippyPet {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName=ClippyPet
VersionInfoCompany=likanchen

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式 / Create a desktop shortcut"; GroupDescription: "附加任务 / Additional tasks:"; Flags: unchecked
Name: "startup"; Description: "开机自动启动 Clippy Pet / Start with Windows"; GroupDescription: "启动选项 / Startup:"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ClippyPet"; Filename: "{app}\ClippyPet-v{#AppVersion}.exe"
Name: "{group}\卸载 ClippyPet (Uninstall)"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ClippyPet"; Filename: "{app}\ClippyPet-v{#AppVersion}.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ClippyPet"; ValueData: """{app}\ClippyPet-v{#AppVersion}.exe"""; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\ClippyPet-v{#AppVersion}.exe"; Description: "启动 ClippyPet / Launch ClippyPet"; Flags: nowait postinstall skipifsilent
