; Inno Setup script for Realtime Subtitles. Built by packaging\build.ps1,
; which passes /DAppVersion=... and expects the PyInstaller output in
; build\dist\RealtimeSubtitles.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8D4C5B1E-3F6A-4E7B-9C2D-5A1F0E6B7C34}
AppName=Realtime Subtitles
AppVersion={#AppVersion}
AppVerName=Realtime Subtitles {#AppVersion}
AppPublisher=Preygle
AppPublisherURL=https://github.com/Preygle/realtime-subtitles
AppSupportURL=https://github.com/Preygle/realtime-subtitles/issues
DefaultDirName={autopf}\Realtime Subtitles
DefaultGroupName=Realtime Subtitles
DisableProgramGroupPage=yes
; Per-user install by default: no administrator prompt.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build\installer
OutputBaseFilename=RealtimeSubtitles-{#AppVersion}-Setup
SetupIconFile=..\src\rtsubs\ui\icon.ico
UninstallDisplayIcon={app}\RealtimeSubtitles.exe
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\build\dist\RealtimeSubtitles\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Realtime Subtitles"; Filename: "{app}\RealtimeSubtitles.exe"
Name: "{autodesktop}\Realtime Subtitles"; Filename: "{app}\RealtimeSubtitles.exe"; Tasks: desktopicon

[Registry]
; Written by the app when the user turns on "Start with Windows".
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "RealtimeSubtitles"; Flags: uninsdeletevalue dontcreatekey

[Run]
; Lets the browser extension start the app (Chrome, Edge; current user).
Filename: "{app}\RealtimeSubtitles.exe"; Parameters: "--register-native-host"; StatusMsg: "Connecting the browser extension..."; Flags: runhidden waituntilterminated
Filename: "{app}\RealtimeSubtitles.exe"; Description: "{cm:LaunchProgram,Realtime Subtitles}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\RealtimeSubtitles.exe"; Parameters: "--unregister-native-host"; Flags: runhidden waituntilterminated; RunOnceId: "UnregisterNativeHost"

[Messages]
; Models live in %LOCALAPPDATA%\RealtimeSubtitles and survive an uninstall,
; so a reinstall doesn't mean downloading ~5 GB again.
ConfirmUninstall=Remove Realtime Subtitles?%n%nDownloaded models and settings in %LOCALAPPDATA%\RealtimeSubtitles are kept. Delete that folder yourself to free the space.
