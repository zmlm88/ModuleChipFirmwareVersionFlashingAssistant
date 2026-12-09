# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · tools/fix-st-jre.ps1
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE).
# ---------------------------------------------------------------------------
# fix-st-jre.ps1 - repair the JRE bundled with STM32CubeProgrammer 2.24.0
#
# Why this exists:
#   STM32CubeProgrammer.exe is a launch4j wrapper around a JavaFX application, so it always
#   loads <install>\bin\jre\bin\glass.dll at startup.  If the ST installer gets killed or
#   interrupted while copying its runtime, bin\jre\bin loses one contiguous alphabetical
#   block - 60 files: 42 api-ms-win-*.dll shims plus awt / fontmanager / freetype /
#   glass / decora_sse / fxplugins / glib-lite / dt_* / j2* / jaas_nt / hprof /
#   instrument / concrt140 / jabswitch.exe / java-rmi.exe.
#   The GUI then dies with
#     java.lang.UnsatisfiedLinkError: Can't load library: ...\bin\jre\bin\glass.dll
#   while STM32_Programmer_CLI.exe and STM32TrustedPackageCreator.exe keep working -
#   which is why install.bat used to report "already installed" and never repair it.
#
# Sources, tried in order:
#   1) sdk\stm32cubeprog-jre-2.24.0.zip   (~2.4 MB, the 60 files; its own Release asset - it is
#      NOT inside sdk-all.zip, `install.bat --fetch` downloads it alongside)
#   2) sdk\SetupSTM32CubeProgrammer_*\SetupSTM32CubeProgrammer*_win64.exe
#      its 7z payload carries a complete jre\ of the same build (1.8.0_472); needs py7zr
#
# Exit codes: 0 = JRE complete, 2 = still missing files.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\fix-st-jre.ps1
#   powershell ... -File tools\fix-st-jre.ps1 -Root D:\path\to\project
#   powershell ... -File tools\fix-st-jre.ps1 -Check      (report only, exit 2 if broken)

param(
    [string]$Root,
    [switch]$Check
)

$ErrorActionPreference = 'Stop'

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).Path

$stDir   = Join-Path $Root 'sdk\stm32cubeprog'
$cliExe  = Join-Path $stDir 'bin\STM32_Programmer_CLI.exe'
$jreBin  = Join-Path $stDir 'bin\jre\bin'
$jfxrt   = Join-Path $stDir 'bin\jre\lib\ext\jfxrt.jar'
$patchZip = Join-Path $Root 'sdk\stm32cubeprog-jre-2.24.0.zip'

# the non api-ms-win half of the block; the api-ms-win shims are counted, not listed
$core = @(
    'glass.dll', 'awt.dll', 'fontmanager.dll', 'freetype.dll', 'decora_sse.dll',
    'fxplugins.dll', 'glib-lite.dll', 'dt_shmem.dll', 'dt_socket.dll', 'j2gss.dll',
    'j2pcsc.dll', 'j2pkcs11.dll', 'jaas_nt.dll', 'hprof.dll', 'instrument.dll',
    'concrt140.dll', 'jabswitch.exe', 'java-rmi.exe'
)

function Get-MissingJre {
    if (-not (Test-Path -LiteralPath $jreBin)) { return @('bin\jre\bin (whole folder)') }
    $miss = @()
    foreach ($n in $core) {
        if (-not (Test-Path -LiteralPath (Join-Path $jreBin $n))) { $miss += $n }
    }
    $api = @(Get-ChildItem -LiteralPath $jreBin -Filter 'api-ms-win-*.dll' -ErrorAction SilentlyContinue)
    if ($api.Count -lt 42) { $miss += ('api-ms-win-*.dll (have {0}/42)' -f $api.Count) }
    if (-not (Test-Path -LiteralPath $jfxrt)) { $miss += 'lib\ext\jfxrt.jar' }
    return $miss
}

if (-not (Test-Path -LiteralPath $cliExe)) {
    Write-Host '[STM32 JRE] STM32CubeProgrammer not installed - nothing to repair'
    exit 0
}

$miss = @(Get-MissingJre)
if ($miss.Count -eq 0) {
    Write-Host '[STM32 JRE] complete - GUI prerequisites present'
    exit 0
}
if ($Check) {
    Write-Host ('[STM32 JRE] missing {0} item(s): {1}' -f $miss.Count, ($miss -join ', '))
    exit 2
}
Write-Host ('[STM32 JRE] incomplete, {0} item(s) missing: {1}' -f $miss.Count, ($miss -join ', '))
Write-Host '[STM32 JRE] note: CLI and TrustedPackageCreator still work; only the GUI needs this.'

# ---------- source 1: patch zip shipped with the release ----------
if (Test-Path -LiteralPath $patchZip) {
    Write-Host '[STM32 JRE] restoring from sdk\stm32cubeprog-jre-2.24.0.zip ...'
    $tmp = Join-Path $env:TEMP ('stjre_' + [guid]::NewGuid().ToString('N'))
    try {
        Expand-Archive -LiteralPath $patchZip -DestinationPath $tmp -Force
        if (-not (Test-Path -LiteralPath $jreBin)) { New-Item -ItemType Directory -Path $jreBin -Force | Out-Null }
        $n = 0
        foreach ($src in (Get-ChildItem -LiteralPath $tmp -Recurse -File)) {
            Copy-Item -LiteralPath $src.FullName -Destination (Join-Path $jreBin $src.Name) -Force
            $n++
        }
        Write-Host ('[STM32 JRE] copied {0} file(s)' -f $n)
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

# ---------- source 2: the original ST installer (needs py7zr) ----------
if (@(Get-MissingJre).Count -gt 0) {
    $setup = $null
    Get-ChildItem -LiteralPath (Join-Path $Root 'sdk') -Directory -Filter 'SetupSTM32CubeProgrammer_*' -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | ForEach-Object {
            if (-not $setup) {
                $c = Get-ChildItem -LiteralPath $_.FullName -File -Filter 'SetupSTM32CubeProgrammer*_win64.exe' -ErrorAction SilentlyContinue |
                     Sort-Object Length -Descending | Select-Object -First 1
                if ($c) { $setup = $c.FullName }
            }
        }

    if (-not $setup) {
        Write-Host '[STM32 JRE] no patch zip and no sdk\SetupSTM32CubeProgrammer_* installer - cannot repair offline'
        Write-Host '           Fix by hand: download stm32cubeprog-jre-2.24.0.zip from the latest Release'
        Write-Host '           (it is a separate asset, not inside sdk-all.zip), put it in sdk\, rerun.'
        exit 2
    }

    $py = $null
    foreach ($cand in @((Join-Path $Root '.venv\Scripts\python.exe'), 'python')) {
        if ($cand -eq 'python') {
            $cmd = Get-Command python -ErrorAction SilentlyContinue
            if ($cmd) { $py = $cmd.Source }
        } elseif (Test-Path -LiteralPath $cand) { $py = $cand }
        if ($py) { break }
    }
    if (-not $py) {
        Write-Host '[STM32 JRE] python not found - cannot unpack the ST installer'
        exit 2
    }

    & $py -c "import py7zr" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[STM32 JRE] py7zr missing, installing it into the venv ...'
        & $py -m pip install py7zr --quiet 2>&1 | Out-Null
        & $py -c "import py7zr" 2>$null
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[STM32 JRE] py7zr unavailable (offline?) - repair skipped'
            exit 2
        }
    }

    $pyFile = Join-Path $env:TEMP ('stjre_unpack_' + [guid]::NewGuid().ToString('N') + '.py')
    $code = @'
import io, os, shutil, sys, tempfile, py7zr
exe, dst = sys.argv[1], sys.argv[2]
sig = b"7z\xbc\xaf\x27\x1c"
with open(exe, "rb") as f:
    buf = f.read()
off = buf.find(sig)
if off < 0:
    sys.exit("no 7z payload inside " + exe)
blob = buf[off:]
with py7zr.SevenZipFile(io.BytesIO(blob)) as z:
    names = [i.filename for i in z.list()
             if i.filename.startswith("jre/bin/") and i.filename.count("/") == 2 and i.uncompressed]
need = [n.split("/")[-1] for n in names if not os.path.exists(os.path.join(dst, n.split("/")[-1]))]
if not need:
    print("nothing missing")
    sys.exit(0)
tmp = tempfile.mkdtemp()
try:
    with py7zr.SevenZipFile(io.BytesIO(blob)) as z:
        z.extract(path=tmp, targets=["jre/bin/" + n for n in need])
    os.makedirs(dst, exist_ok=True)
    for n in need:
        shutil.copy2(os.path.join(tmp, "jre", "bin", n), os.path.join(dst, n))
    print("restored %d file(s) from the ST installer" % len(need))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
'@
    [IO.File]::WriteAllText($pyFile, $code, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host '[STM32 JRE] restoring from the original ST installer payload ...'
    & $py $pyFile $setup $jreBin
    $rc = $LASTEXITCODE
    Remove-Item -LiteralPath $pyFile -Force -ErrorAction SilentlyContinue
    if ($rc -ne 0) { Write-Host ('[STM32 JRE] unpack failed (exit {0})' -f $rc) }
}

# ---------- verdict ----------
$miss = @(Get-MissingJre)
if ($miss.Count -eq 0) {
    Write-Host '[STM32 JRE] repaired - STM32CubeProgrammer GUI can start now'
    exit 0
}
Write-Host ('[STM32 JRE] still missing {0} item(s): {1}' -f $miss.Count, ($miss -join ', '))
Write-Host '           Reinstall ST into sdk\stm32cubeprog with the graphical installer to fix.'
exit 2