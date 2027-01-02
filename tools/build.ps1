# Builds the two files of a release, in %LOCALAPPDATA%\poe2-overlay-blood\dist or the folder after -Out:
#
#     Blood-Exile-2.zip     the program; runs without installing anything
#     app.zip               the same for the update inside the program
#
#     powershell -ExecutionPolicy Bypass -File tools\build.ps1 [-Repository owner/name] [-Out FOLDER]
#
# -Repository is where the built program looks for newer versions; without it, it never asks.
#
#     powershell -ExecutionPolicy Bypass -File tools\build.ps1 -Here
#
# builds only the program, into %LOCALAPPDATA%\poe2-overlay-blood\program. Start.cmd in this folder starts it from there
# (build.cmd does this with a double-click). The number in the file VERSION is the program's version.
#
# It needs Blood and clang (tools\get_blood.ps1) and the Visual Studio Build Tools.
param([string]$Repository = "", [string]$Out = "", [switch]$Here, [string]$Workspace = "", [string]$Entry = "app.main")
$ErrorActionPreference = "Stop"
$source = Split-Path -Parent $PSScriptRoot
$store = Join-Path $env:LOCALAPPDATA "poe2-overlay-blood"
$programs = Join-Path $env:LOCALAPPDATA "Programs"
$name = "Blood Exile 2"
if (-not $Out) { $Out = Join-Path $store "dist" }
if (-not $Workspace) { $Workspace = Join-Path $source "blood" }
if ($Repository -and $Repository -notmatch '^[\w-]+/[\w-][\w.-]*$') { throw "-Repository has to be owner/name" }
$plain = New-Object Text.UTF8Encoding $false

# ---- the program

$version = [IO.File]::ReadAllText("$source\VERSION").Trim()
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw "VERSION has to be a number such as 1.7.0" }
# Windows shows it in the program's properties, and Blood takes it from here
$package = "$source\blood\app\package.blood"
$text = [IO.File]::ReadAllText($package)
$right = [regex]::Replace($text, '(?m)^(    version: ")[\d.]+(")', "`${1}$version`${2}")
if ($right -notmatch ('(?m)^    version: "' + [regex]::Escape($version) + '"')) { throw "blood/app/package.blood has no line with the version" }
if ($right -ne $text) {
    [IO.File]::WriteAllText($package, $right, $plain)
    Write-Host "blood/app/package.blood now says $version; commit it with VERSION"
}

if (-not (Test-Path "$programs\Blood\bin\blood.exe") -or -not (Test-Path "$programs\llvm-23.1.7\bin\clang.exe")) {
    throw "Blood is not there yet: powershell -ExecutionPolicy Bypass -File tools\get_blood.ps1"
}
# the same as blood/env.sh
$env:PATH = "$programs\Blood\bin;$programs\llvm-23.1.7\bin;$env:PATH"
$env:BLOOD_CC = "$programs\llvm-23.1.7\bin\clang.exe"
$env:BLOOD_GIT = "$programs\Blood\git_for_blood.exe"

# not in this folder: it may be one that OneDrive keeps
$temp = Join-Path ([IO.Path]::GetTempPath()) ("build_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $temp | Out-Null
try {
    $exe = "$temp\$name.exe"
    Push-Location $Workspace
    try { & blood build $Entry -o $exe } finally { Pop-Location }
    if ($LASTEXITCODE -or -not (Test-Path $exe)) { throw "the program could not be built" }

    # a player's PC has neither the Visual C++ package nor a wish for a console window
    $bytes = [IO.File]::ReadAllBytes($exe)
    $head = [BitConverter]::ToInt32($bytes, 0x3C)
    if ([BitConverter]::ToUInt16($bytes, $head + 24 + 68) -ne 2) { throw "the program would open a console window" }
    if ([Text.Encoding]::ASCII.GetString($bytes) -match '(?i)\b(vcruntime|msvcp|ucrtbased?|libclang|LLVM-C)[\w-]*\.dll') { throw "the program needs $($Matches[0])" }

    # it reads all its data and ends; no window opens
    function Test-Program($file, $arguments) {
        $run = Start-Process $file -ArgumentList $arguments -WorkingDirectory (Split-Path $file) -PassThru -Wait
        if ($run.ExitCode) { throw "the built program cannot read its data" }
    }

    if ($Here) {
        Test-Program $exe "--check `"$source\data`""
        $home_ = Join-Path $store "program"
        New-Item -ItemType Directory $home_ -Force | Out-Null
        $goal = "$home_\$name.exe"
        # one that runs cannot be written over, but it can get another name; it goes at the next build
        Get-ChildItem $home_ -Filter "old-*.exe" | Remove-Item -Force -ErrorAction SilentlyContinue
        if (Test-Path $goal) { Rename-Item $goal ("old-" + [Guid]::NewGuid().ToString("N") + ".exe") }
        Move-Item $exe $goal
        Get-ChildItem $home_ -Filter "old-*.exe" | Remove-Item -Force -ErrorAction SilentlyContinue
        Write-Host "built $version. Start it with Start.cmd; quit one that runs first."
        return
    }

    # ---- the folder a player gets

    $app = "$temp\app"
    New-Item -ItemType Directory $app, "$app\licences" | Out-Null
    Move-Item $exe $app
    foreach ($part in "data", "temple") { Copy-Item -Recurse "$source\$part" "$app\$part" }
    foreach ($part in "temple_bridge.js", "temple_skin.css", "VERSION", "tools\package\README.txt") { Copy-Item "$source\$part" $app }
    # the program holds parts of Blood's own library; the temple planner has its licence in its folder
    Copy-Item "$programs\Blood\LICENSE" "$app\licences\Blood.txt"
    Copy-Item "$programs\Blood\THIRD-PARTY-NOTICES.md" "$app\licences\Blood third parties.md"
    Copy-Item "$programs\Blood\UNICODE-LICENSE.txt" "$app\licences\Unicode.txt"
    if ($Repository) { [IO.File]::WriteAllText("$app\UPDATE_FROM", $Repository, $plain) }
    Test-Program "$app\$name.exe" "--check"

    Add-Type -AssemblyName System.IO.Compression
    function New-Zip($to, $inside, $extra) {
        $stream = [IO.File]::Create($to)
        $zip = New-Object IO.Compression.ZipArchive $stream, ([IO.Compression.ZipArchiveMode]::Create)
        try {
            $all = @{}
            foreach ($f in Get-ChildItem $app -Recurse -File) { $all[$f.FullName.Substring($app.Length + 1).Replace("\", "/")] = [IO.File]::ReadAllBytes($f.FullName) }
            foreach ($n in $extra.Keys) { $all[$n] = $plain.GetBytes($extra[$n].Replace("`r`n", "`n")) }
            $names = [string[]]$all.Keys
            [Array]::Sort($names, [StringComparer]::Ordinal)
            foreach ($n in $names) {
                $entry = $zip.CreateEntry($inside + $n, [IO.Compression.CompressionLevel]::Optimal)
                # a fixed date: the zip says nothing about when or where it was made
                $entry.LastWriteTime = New-Object DateTimeOffset 2026, 1, 1, 0, 0, 0, ([TimeSpan]::Zero)
                $into = $entry.Open()
                try { $into.Write($all[$n], 0, $all[$n].Length) } finally { $into.Dispose() }
            }
        } finally { $zip.Dispose(); $stream.Dispose() }
        Write-Host ("{0}  {1:n1} MB" -f $to, ((Get-Item $to).Length / 1e6))
    }

    # ---- for the versions up to 1.6.0
    # They were a Python program. Their update takes an app.zip only if it holds overlay.py and the very list of libraries they
    # came with, and then starts overlay.py. So these lines hand over to the new program, once: the next start goes straight
    # to it, and it clears the old files away. If it does not run here, the error brings the old version back.
    $handover = @'
import subprocess
from pathlib import Path

APP = Path(__file__).resolve().parent
PROGRAM = APP / "Blood Exile 2.exe"
if subprocess.run([str(PROGRAM), "--check"], cwd=APP, timeout=120).returncode:
    raise RuntimeError("the new version does not run on this PC")


def main():
    lines = ["@echo off", "rem Starts the overlay. Its icon sits by the clock.", 'start "" /d "%~dp0app" "%~dp0app\\Blood Exile 2.exe"', ""]
    try:
        (APP.parent / "Start.cmd").write_bytes("\r\n".join(lines).encode("ascii"))
    except OSError:
        pass
    subprocess.Popen([str(PROGRAM)], cwd=APP)
    return 0
'@
    $libraries = @'
# The package is built with Python 3.14.4
PySide6-Essentials==6.12.0
PySide6-Addons==6.12.0
PySide6-WebEngine==6.12.0.140
shiboken6==6.12.0
numpy==2.4.2
pillow==11.3.0
requests==2.32.5
certifi==2026.1.4
charset-normalizer==3.4.4
idna==3.18
urllib3==2.6.3
winrt-runtime==4.2.1
winrt-Windows.Foundation==4!10.0.28000.3231
winrt-Windows.Foundation.Collections==4!10.0.28000.3231
winrt-Windows.Globalization==4!10.0.28000.3231
winrt-Windows.Graphics.Imaging==4!10.0.28000.3231
winrt-Windows.Media.Ocr==4!10.0.28000.3231
winrt-Windows.Storage.Streams==4!10.0.28000.3231
typing_extensions==4.16.0

'@
    $sum = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($plain.GetBytes($libraries.Replace("`r`n", "`n")))).Replace("-", "")
    if ($sum -ne "A9460145F38B8320B73E18CDFEC68A02C71F525F65866C5064B62F175E7D6B38") { throw "the list of libraries is not the one the old versions have" }

    New-Item -ItemType Directory $Out -Force | Out-Null
    $Out = (Resolve-Path $Out).Path
    New-Zip "$Out\Blood-Exile-2.zip" "Blood-Exile-2/" @{}
    New-Zip "$Out\app.zip" "" @{ "overlay.py" = "$handover`n"; "requirements.txt" = $libraries }
} finally {
    Remove-Item -Recurse -Force $temp -ErrorAction SilentlyContinue
}
