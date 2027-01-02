# Fetches what it takes to build and test this program: the language Blood 0.0.28 and clang 23.1.7, both from their own
# releases on GitHub, into %LOCALAPPDATA%\Programs, where blood/env.sh and tools/build.ps1 look for them. Nothing else
# is changed: no administrator rights, no PATH. What is there already stays. Each download must be exactly the file named
# here (SHA-256). -Downloads names a folder that may hold the two files already.
#
#     powershell -ExecutionPolicy Bypass -File tools\get_blood.ps1
#
# It needs Node.js 22.15 or newer, to unpack clang. To link programs Windows also needs the Visual Studio Build Tools with
# "Desktop development with C++": https://visualstudio.microsoft.com/visual-cpp-build-tools/
param([string]$Downloads = "")
$ErrorActionPreference = "Stop"
$programs = Join-Path $env:LOCALAPPDATA "Programs"
$blood = Join-Path $programs "Blood"
$llvm = Join-Path $programs "llvm-23.1.7"
$tar = Join-Path $env:SystemRoot "System32\tar.exe"

$bloodFile = "blood.zip"
$bloodFrom = "https://github.com/anomalyco/blood/releases/download/v0.0.28/blood-0.0.28-windows-x86_64.zip"
$bloodSum = "096ab95093b94792736121437f43f5eed7a240d14030196c126db79dd1f6aa0b"
$llvmFile = "llvm.tar.zst"
$llvmFrom = "https://github.com/llvm/llvm-project/releases/download/llvmorg-23.1.7/clang%2Bllvm-23.1.7-x86_64-pc-windows-msvc.tar.zst"
$llvmSum = "525654af41500b4ead89a02f1657d23fc1351ffb3950a936155fd19bf77c5322"

function Get-Pinned($name, $from, $sum) {
    $file = if ($Downloads) { Join-Path $Downloads $name } else { "" }
    if (-not ($file -and (Test-Path $file))) {
        $file = Join-Path $temp $name
        Write-Host "fetching $from"
        & "$env:SystemRoot\System32\curl.exe" -sSfL --retry 3 -o $file $from
        if ($LASTEXITCODE) { throw "the download failed: $from" }
    }
    $got = (Get-FileHash $file -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($got -ne $sum) { throw "$name is not the expected file: its SHA-256 is $got" }
    $file
}

# beside the goal, so that the last step is only a new name: an interrupted run leaves no half toolchain
$temp = Join-Path $programs ("get_blood_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $temp -Force | Out-Null
try {
    if (-not (Test-Path "$blood\bin\blood.exe")) {
        $file = Get-Pinned $bloodFile $bloodFrom $bloodSum
        New-Item -ItemType Directory "$temp\blood" | Out-Null
        & $tar -xf $file -C "$temp\blood"
        if ($LASTEXITCODE -or -not (Test-Path "$temp\blood\bin\blood.exe")) { throw "Blood could not be unpacked" }
        Move-Item "$temp\blood" $blood
    }
    if (-not (Test-Path "$llvm\bin\clang.exe")) {
        $file = Get-Pinned $llvmFile $llvmFrom $llvmSum
        New-Item -ItemType Directory "$temp\llvm" | Out-Null
        # packed with a larger window than Windows' own tar allows, so Node.js undoes that part
        [IO.File]::WriteAllText("$temp\unpack.js", @"
const z = require('zlib'), from = require('fs').createReadStream(process.argv[2])
require('stream').pipeline(from, z.createZstdDecompress({ params: { [z.constants.ZSTD_d_windowLogMax]: 31 } }), process.stdout,
    e => { if (e) { console.error(e.message); process.exit(1) } })
"@)
        # of its 2 GB a few programs and clang's own headers are needed
        $wanted = "*/bin/clang.exe */bin/lld-link.exe */bin/llvm-rc.exe */bin/llvm-lib.exe */bin/LLVM-C.dll */lib/clang/23/include"
        cmd /c "node `"$temp\unpack.js`" `"$file`" | `"$tar`" -xf - -C `"$temp\llvm`" --strip-components 1 $wanted"
        $failed = $LASTEXITCODE
        foreach ($part in "bin\clang.exe", "bin\lld-link.exe", "lib\clang\23\include\stddef.h") {
            if ($failed -or -not (Test-Path "$temp\llvm\$part")) { throw "clang could not be unpacked (is Node.js 22.15 or newer there?)" }
        }
        Move-Item "$temp\llvm" $llvm
    }
    # a small go-between for git, see the file itself
    if (-not (Test-Path "$blood\git_for_blood.exe")) {
        & "$llvm\bin\clang.exe" -O1 (Join-Path $PSScriptRoot "..\blood\tools\git_for_blood.c") -o "$blood\git_for_blood.exe"
        if ($LASTEXITCODE) { throw "clang finds no Windows SDK: install the Visual Studio Build Tools" }
    }
} finally {
    Remove-Item -Recurse -Force $temp -ErrorAction SilentlyContinue
}
& "$blood\bin\blood.exe" --version
& "$llvm\bin\clang.exe" --version | Select-Object -First 1
