<#
.SYNOPSIS
    Build the Windows app: PyInstaller bundle, Inno Setup installer, portable zip.

.DESCRIPTION
    Outputs, all under build\:
        dist\RealtimeSubtitles\                      the app folder
        installer\RealtimeSubtitles-<ver>-Setup.exe  the installer
        RealtimeSubtitles-<ver>-portable.zip         the app folder, zipped
        RealtimeSubtitles-<ver>-extension.zip        the browser extension

    Needs: pip install pyinstaller, and Inno Setup 6 (winget install JRSoftware.InnoSetup).
    Models are not bundled; the app downloads them on first run.
#>
[CmdletBinding()]
param([switch]$SkipInstaller)

$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root
$version = (python -c "import sys; sys.path.insert(0, 'src'); import rtsubs; print(rtsubs.__version__)").Trim()
Write-Host "Building Realtime Subtitles $version" -ForegroundColor Green

# Heavy packages that are installed for development or the benchmarks but that
# the app never imports at runtime. Leaving them out keeps the download small.
$exclude = @(
    "torch", "torchvision", "torchaudio", "transformers", "ctranslate2", "tensorflow",
    "scipy", "matplotlib", "pandas", "sympy", "numba", "IPython", "jupyter", "notebook",
    "PIL", "pytest", "sacrebleu", "rapidfuzz", "pykakasi", "edge_tts", "yt_dlp", "tkinter"
)
$pyiArgs = @(
    "--noconfirm", "--clean", "--windowed",
    "--name", "RealtimeSubtitles",
    # Absolute paths: with --specpath, relative ones resolve against build\.
    "--icon", "$root\src\rtsubs\ui\icon.ico",
    "--paths", "$root\src",
    "--add-data", "$root\src\rtsubs\ui\icon.ico;rtsubs\ui",
    # soundcard reads its C header files at runtime.
    "--collect-data", "soundcard",
    # The browser extension's service; parts are imported lazily.
    "--collect-submodules", "websockets",
    "--distpath", "build\dist", "--workpath", "build\work", "--specpath", "build"
)
foreach ($module in $exclude) { $pyiArgs += @("--exclude-module", $module) }
python -m PyInstaller @pyiArgs packaging\launcher.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$app = "build\dist\RealtimeSubtitles"
$sizeMb = [math]::Round(((Get-ChildItem $app -Recurse | Measure-Object Length -Sum).Sum / 1MB), 0)
Write-Host "App folder: $app ($sizeMb MB)" -ForegroundColor Cyan

# The browser extension ships inside the app folder (Load unpacked from there)
# and as its own zip for the release page.
Copy-Item -Recurse -Force extension "$app\extension"
$extZip = "build\RealtimeSubtitles-$version-extension.zip"
if (Test-Path $extZip) { Remove-Item $extZip }
Compress-Archive -Path "extension\*" -DestinationPath $extZip -CompressionLevel Optimal
Write-Host "Extension zip: $extZip" -ForegroundColor Cyan

$zip = "build\RealtimeSubtitles-$version-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip -CompressionLevel Optimal
Write-Host "Portable zip: $zip" -ForegroundColor Cyan

if (-not $SkipInstaller) {
    $iscc = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup 6 not found: winget install JRSoftware.InnoSetup" }
    & $iscc /Qp "/DAppVersion=$version" packaging\installer.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Write-Host "Installer: build\installer\RealtimeSubtitles-$version-Setup.exe" -ForegroundColor Cyan
}
