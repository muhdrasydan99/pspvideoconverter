# Build a portable PSP Video Converter (no Python or ffmpeg needed).
#
#   .\build_exe.ps1              -> dist\PSPVideoConverter\ + portable .zip
#   .\build_exe.ps1 -OneFile     -> a single dist\PSPVideoConverter.exe
#
# The ffmpeg binaries from ..\ffmpeg\bin are embedded in the build.

param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$ffmpegDir = Join-Path $root "ffmpeg\bin"
$exeName = "PSPVideoConverter"
$version = "1.0.0"

foreach ($tool in @("ffmpeg.exe", "ffprobe.exe")) {
    if (-not (Test-Path (Join-Path $ffmpegDir $tool))) {
        throw "Missing $tool in $ffmpegDir - put ffmpeg there before building."
    }
}
if (-not (Test-Path (Join-Path $here "assets\psp.ico"))) {
    throw "Missing assets\psp.ico - run: py assets\make_icon.py"
}

& py -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed. Run: py -m pip install pyinstaller"
}

Push-Location $here
try {
    $pyArgs = @(
        "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--name", $exeName,
        "--icon", "assets\psp.ico",
        "--version-file", "assets\version.txt",
        "--add-binary", "$ffmpegDir\ffmpeg.exe;ffmpeg\bin",
        "--add-binary", "$ffmpegDir\ffprobe.exe;ffmpeg\bin",
        "--exclude-module", "tkinter",
        "--exclude-module", "unittest"
    )
    if ($OneFile) {
        $pyArgs += "--onefile"
    }
    $pyArgs += "main.py"

    Write-Host "`nBuilding $exeName..." -ForegroundColor Cyan
    & py @pyArgs
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }

    if ($OneFile) {
        $exe = Join-Path $here "dist\$exeName.exe"
    } else {
        $exe = Join-Path $here "dist\$exeName\$exeName.exe"
        Copy-Item (Join-Path $here "README.md") (Join-Path $here "dist\$exeName\README.md") -Force
    }

    Write-Host "`nVerifying the packaged build (runs a real encode)..." -ForegroundColor Cyan
    $report = Join-Path $here "dist\selftest.txt"
    Remove-Item $report -ErrorAction SilentlyContinue
    $proc = Start-Process -FilePath $exe -ArgumentList "--selftest", "`"$report`"" -Wait -PassThru
    if (Test-Path $report) {
        Get-Content $report | ForEach-Object { Write-Host "  $_" }
    }
    if ($proc.ExitCode -ne 0) {
        throw "Packaged build self-test failed (exit $($proc.ExitCode))."
    }

    if ($OneFile) {
        Write-Host "`nDone: $exe" -ForegroundColor Green
        Write-Host "Single-file build extracts itself to %TEMP% on each launch (slower start)." -ForegroundColor DarkGray
    } else {
        $zip = Join-Path $here "dist\$exeName-$version-portable.zip"
        Remove-Item $zip -ErrorAction SilentlyContinue
        Write-Host "`nZipping portable folder..." -ForegroundColor Cyan
        Compress-Archive -Path (Join-Path $here "dist\$exeName\*") -DestinationPath $zip -CompressionLevel Optimal
        $sizeMb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
        Write-Host "`nDone:" -ForegroundColor Green
        Write-Host "  folder: dist\$exeName\"
        Write-Host "  zip:    dist\$exeName-$version-portable.zip  ($sizeMb MB)"
    }
} finally {
    Pop-Location
}

exit 0
