# ---------------------------------------------------------------------------
# ModuleChipFirmwareVersionFlashingAssistant · tools/install-stm32.ps1
# Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
# Licensed under the ZMLM88 Software License (see LICENSE).
# ---------------------------------------------------------------------------
﻿# ZMLM88 固件烧录助手 · STM32CubeProgrammer 自动安装
# 用途：把 sdk\SetupSTM32CubeProgrammer_*_win-x86_64\*.exe 里的 IzPack 安装器拆出来，
#       以管理员身份用 -options-system 指定 INSTALL_PATH 装到 sdk\stm32cubeprog。
# 背景：外层 exe 是 7z 自解压 + 内嵌 JRE + 内层 IzPack 安装器。
#       直接 `-i silent` 在部分机器上会卡死（不出窗口、不报错），
#       而内层安装器写注册表必须有管理员权限，否则解包完成后回滚。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File tools\install-stm32.ps1
#       可选 -Root <项目根> -Target <安装目录> -NoInstall（只拆包不安装，用于自测）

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
    Info "已存在：$cli"
    exit 0
}

# ---------- 需要管理员：写注册表 + 装到受保护目录 ----------
function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not $NoInstall -and -not (Test-Admin)) {
    Info "需要管理员权限，正在请求提权（请在 UAC 弹窗点『是』）…"
    $args = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"",
        "-Root", "`"$Root`"", "-Target", "`"$Target`"")
    # 等提权子进程真跑完：以前这里直接 exit 0，父脚本以为成功，install.bat 紧接着
    # 再开一个图形安装器，两个安装器抢同一个目录，JRE 被拷一半（glass.dll 缺失、
    # GUI 一闪即退）。
    try {
        $child = Start-Process -FilePath "powershell.exe" -Verb RunAs -ArgumentList $args -PassThru -Wait
    } catch {
        Info "提权被取消（UAC 未通过），STM32 安装已跳过"
        exit 5
    }
    if ($child) { exit $child.ExitCode }
    exit 5
}

# ---------- 1. 找到自解压出来的 jre + 内层安装器 ----------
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
    if (-not $zipDir) { Info "没找到 sdk\SetupSTM32CubeProgrammer_* 目录，先解压 sdk-all.zip"; exit 2 }
    $exe = Get-ChildItem -LiteralPath $zipDir.FullName -Filter "*.exe" -File | Select-Object -First 1
    if (-not $exe) { Info "$($zipDir.FullName) 里没有 .exe"; exit 2 }

    Info "首次运行外层安装器，让它把内嵌 JRE 解压到 %TEMP%\7zS* …"
    $proc = Start-Process -FilePath $exe.FullName -ArgumentList "-i", "silent", "-DUSER_INSTALL_DIR=`"$Target`"" -PassThru -WindowStyle Hidden
    for ($i = 0; $i -lt 48; $i++) {
        Start-Sleep 5
        $stage = Find-Staging
        if ($stage) { break }
        if (Test-Path $cli) { Info "官方静默安装已完成"; exit 0 }
        if ($proc.HasExited -and -not $stage) { break }
    }
    # 内层安装器常常卡死在这里，结束掉，改用可控的 java 命令行
    Get-Process -Name "SetupSTM32CubeProgrammer*" -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-Process -Name "javaw", "java" -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep 2
    if (-not $stage) { $stage = Find-Staging }
    if (-not $stage) { Info "没能取到内嵌 JRE，请手动双击 sdk 下的安装器"; exit 3 }
}

Info "内嵌 JRE：$($stage.Dir)"
Info "内层安装器：$($stage.Inner)"

# ---------- 2. 从内层 exe 里切出 IzPack jar（PE 头 + zip 尾） ----------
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
        # 找最后一个 EOCD (PK\x05\x06)
        $eocd = -1
        for ($i = $tailLen - 22; $i -ge 0; $i--) {
            if ($buf[$i] -eq 0x50 -and $buf[$i + 1] -eq 0x4b -and $buf[$i + 2] -eq 0x05 -and $buf[$i + 3] -eq 0x06) { $eocd = $i; break }
        }
        if ($eocd -lt 0) { Info "内层 exe 里找不到 zip 结构"; exit 4 }
        # EOCD 里的偏移是相对 zip 起点的，用「中心目录偏移 + 目录大小」反推 zip 长度
        $cdSize = [BitConverter]::ToUInt32($buf, $eocd + 12)
        $cdOffset = [BitConverter]::ToUInt32($buf, $eocd + 16)
        $commentLen = [BitConverter]::ToUInt16($buf, $eocd + 20)
        $zipSize = [int64]$cdOffset + [int64]$cdSize + 22 + $commentLen
        $zipStart = $len - $zipSize
        Info ("切出 jar：起点 {0}，长度 {1} MB" -f $zipStart, [math]::Round($zipSize / 1MB, 0))
        $fs.Position = $zipStart
        $out = [IO.File]::Create($jar)
        try {
            $copy = New-Object byte[] 1048576
            while (($n = $fs.Read($copy, 0, $copy.Length)) -gt 0) { $out.Write($copy, 0, $n) }
        } finally { $out.Close() }
    } finally { $fs.Close() }
}

if ($NoInstall) {
    Info "已完成拆包（-NoInstall）：$jar"
    exit 0
}

# ---------- 3. 用内嵌 JRE 跑 IzPack console 安装，指定安装路径 ----------
$java = Join-Path $stage.Dir "jre\bin\java.exe"
$lock = Join-Path $env:TEMP "iz-STM32CubeProgrammer.tmp"
if (Test-Path $lock) { Remove-Item -LiteralPath $lock -Force -ErrorAction SilentlyContinue }

$log = Join-Path $work "install.log"
Info "开始安装到：$Target"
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
    Info "安装完成：$v"
    exit 0
}

Info "安装未成功，日志：$log"
Get-Content -LiteralPath $log -ErrorAction SilentlyContinue | Select-Object -Last 15 | Write-Host
exit 5