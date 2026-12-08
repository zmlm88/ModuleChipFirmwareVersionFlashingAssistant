# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · tools/install-stm32.ps1
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE).
# ---------------------------------------------------------------------------
# ZMLM88 firmware flashing assistant - automatic STM32CubeProgrammer install
# What : carves the IzPack installer out of sdk\SetupSTM32CubeProgrammer_*_win-x86_64\*.exe
#        and runs it elevated with -options-system + INSTALL_PATH, installing into
#        sdk\stm32cubeprog.
# Why  : the outer exe is a 7z self-extractor carrying a bundled JRE and an inner
#        IzPack installer. A plain "-i silent" hangs on some machines (no window,
#        no error), and the inner installer writes to the registry, so it needs
#        administrator rights or it rolls back after unpacking.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File tools\install-stm32.ps1
#        optional: -Root <project root> -Target <install dir> -NoInstall (unpack only)

param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [string]$Target = "",
    [switch]$NoInstall
)

$ErrorActionPreference = "Stop"

if (-not $Target) { $Target = Join-Path $Root "sdk\stm32cubeprog" }
$Target = [IO.Path]::GetFullPath($Target)
$cli = Join-Path $Target "bin\STM32_Programmer_CLI.exe"

function Info($m) { Write-Host "[st] $m" }

if (Test-Path $cli) {
    Info "already installed: $cli"
    exit 0
}

# ---------- administrator rights are required: registry writes + protected folder ----------
function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not $NoInstall -and -not (Test-Admin)) {
    Info "administrator rights required - requesting elevation (click Yes on the UAC prompt) ..."
    $args = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"",
        "-Root", "`"$Root`"", "-Target", "`"$Target`"")
    # Wait for the elevated child to really finish: this used to exit 0 right away, so the
    # parent thought it succeeded and install.bat opened the graphical installer next to it.
    # Both wrote to the same folder, the JRE was copied halfway (glass.dll missing, GUI
    # flashes and quits).
    try {
        $child = Start-Process -FilePath "powershell.exe" -Verb RunAs -ArgumentList $args -PassThru -Wait
    } catch {
        Info "elevation cancelled (UAC declined) - STM32 install skipped"
        exit 5
    }
    if ($child) { exit $child.ExitCode }
    exit 5
}

# ---------- 1. locate the extracted jre + the inner installer ----------
function Find-Staging {
    Get-ChildItem -LiteralPath $env:TEMP -Directory -Filter "7zS*" -ErrorAction SilentlyContinue |
        Where-Object { Test-Path (Join-Path $_.FullName "jre\bin\java.exe") } |
        Sort-Object LastWriteTime -Descending |
        ForEach-Object {
            $inner = Get-ChildItem -LiteralPath $_.FullName -Filter "SetupSTM32CubeProgrammer*.exe" -File -ErrorAction SilentlyContinue |
                Where-Object { $_.Length -gt 50MB } | Select-Object -First 1
            if ($inner) { [pscustomobject]@{ Dir = $_.FullName; Inner = $inner.FullName } }
        } | Select-Object -First 1
}

$stage = Find-Staging
if (-not $stage) {
    $zipDir = Get-ChildItem -LiteralPath (Join-Path $Root "sdk") -Directory -Filter "SetupSTM32CubeProgrammer_*" -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $zipDir) { Info "no sdk\SetupSTM32CubeProgrammer_* folder - extract sdk-all.zip first"; exit 2 }
    $exe = Get-ChildItem -LiteralPath $zipDir.FullName -Filter "*.exe" -File | Select-Object -First 1
    if (-not $exe) { Info "no .exe inside $($zipDir.FullName)"; exit 2 }

    Info "first run of the outer installer - letting it unpack the bundled JRE to %TEMP%\7zS* ..."
    $proc = Start-Process -FilePath $exe.FullName -ArgumentList "-i", "silent", "-DUSER_INSTALL_DIR=`"$Target`"" -PassThru -WindowStyle Hidden
    for ($i = 0; $i -lt 48; $i++) {
        Start-Sleep 5
        $stage = Find-Staging
        if ($stage) { break }
        if (Test-Path $cli) { Info "official silent install already finished"; exit 0 }
        if ($proc.HasExited -and -not $stage) { break }
    }
    # The inner installer usually hangs at this point; kill it and use a controlled java command line
    Get-Process -Name "SetupSTM32CubeProgrammer*" -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-Process -Name "javaw", "java" -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep 2
    if (-not $stage) { $stage = Find-Staging }
    if (-not $stage) { Info "could not extract the bundled JRE - run the installer under sdk\ manually"; exit 3 }
}

Info "bundled JRE     : $($stage.Dir)"
Info "inner installer : $($stage.Inner)"

# ---------- 2. carve the IzPack jar out of the inner exe (PE header + zip tail) ----------
$work = Join-Path $Root "sdk\.stwork"
New-Item -ItemType Directory -Force -Path $work | Out-Null
$jar = Join-Path $work "st_setup.jar"

if (-not (Test-Path $jar)) {
    $fs = [IO.File]::OpenRead($stage.Inner)
    try {
        $len = $fs.Length
        $tailLen = [Math]::Min(65536, $len)
        $buf = New-Object byte[] $tailLen
        $fs.Position = $len - $tailLen
        [void]$fs.Read($buf, 0, $tailLen)
        # find the last EOCD (PK\x05\x06)
        $eocd = -1
        for ($i = $tailLen - 22; $i -ge 0; $i--) {
            if ($buf[$i] -eq 0x50 -and $buf[$i + 1] -eq 0x4b -and $buf[$i + 2] -eq 0x05 -and $buf[$i + 3] -eq 0x06) { $eocd = $i; break }
        }
        if ($eocd -lt 0) { Info "no zip structure found inside the inner exe"; exit 4 }
        # Offsets in the EOCD are relative to the start of the zip, so derive the zip length
        # from "central directory offset + directory size"
        $cdSize = [BitConverter]::ToUInt32($buf, $eocd + 12)
        $cdOffset = [BitConverter]::ToUInt32($buf, $eocd + 16)
        $commentLen = [BitConverter]::ToUInt16($buf, $eocd + 20)
        $zipSize = [int64]$cdOffset + [int64]$cdSize + 22 + $commentLen
        $zipStart = $len - $zipSize
        Info ("carving jar: offset {0}, size {1} MB" -f $zipStart, [math]::Round($zipSize / 1MB, 0))
        $fs.Position = $zipStart
        $out = [IO.File]::Create($jar)
        try {
            $copy = New-Object byte[] 1048576
            while (($n = $fs.Read($copy, 0, $copy.Length)) -gt 0) { $out.Write($copy, 0, $n) }
        } finally { $out.Close() }
    } finally { $fs.Close() }
}

if ($NoInstall) {
    Info "unpack done (-NoInstall): $jar"
    exit 0
}

# ---------- 3. run the IzPack console installer with the bundled JRE, fixed target path ----------
$java = Join-Path $stage.Dir "jre\bin\java.exe"
$lock = Join-Path $env:TEMP "iz-STM32CubeProgrammer.tmp"
if (Test-Path $lock) { Remove-Item -LiteralPath $lock -Force -ErrorAction SilentlyContinue }

$log = Join-Path $work "install.log"
Info "installing into: $Target"
$p = Start-Process -FilePath $java `
    -ArgumentList "-Dfile.encoding=UTF-8", "-DINSTALL_PATH=`"$Target`"", "-jar", "`"$jar`"", "-console", "-options-system" `
    -WorkingDirectory $stage.Dir -RedirectStandardOutput $log -RedirectStandardError "$log.err" `
    -PassThru -WindowStyle Hidden

for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep 5
    if (Test-Path $cli) { break }
    if ($p.HasExited) { break }
}

if (Test-Path $cli) {
    $v = (& $cli --version 2>&1 | Select-String "version" | Select-Object -First 1)
    Info "install finished: $v"
    exit 0
}

Info "install failed - log: $log"
Get-Content -LiteralPath $log -ErrorAction SilentlyContinue | Select-Object -Last 15 | Write-Host
exit 5