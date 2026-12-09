@echo off
rem ---------------------------------------------------------------------------
rem ModuleChipFirmwareVersionFlashingAssistant - install.bat
rem Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
rem Licensed under the ZMLM88 Software License (see LICENSE):
rem   Free for personal and non-commercial use. Commercial use or redistribution
rem   requires written permission. Do not remove the copyright notice or build fingerprint.
rem ---------------------------------------------------------------------------
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "ROOT=%CD%"

rem ============================================================
rem  ZMLM88 single-PC install (Windows, no nginx, no admin needed)
rem
rem    install.bat            create .venv, install deps, prepare dirs
rem    install.bat --fetch    also download sdk\sdk-all.zip from the GitHub Release
rem    install.bat --skip-st  skip STM32CubeProgrammer
rem
rem  Steps: .venv -> pip install -r requirements.txt -> .env -> data/logs
rem  A self-check report is printed by "python -m app.check".
rem ============================================================

echo.
echo === ZMLM88 single-PC install ===
echo Project: %ROOT%
echo.

if not exist "%ROOT%\app\main.py" (
  echo [ERROR] app\main.py not found. Run this inside the project folder.
  pause & exit /b 1
)

rem ---------- 0. helper tools (full paths, so a trimmed PATH cannot break us) ----------
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=powershell"
set "TAR=%SystemRoot%\System32\tar.exe"
if not exist "%TAR%" set "TAR="
rem  Where the vendor bundle comes from when sdk\sdk-all.zip is missing. "latest" always points at
rem  the newest Release, so this line never needs editing after a new release.
set "SDK_URL=https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant/releases/latest/download/sdk-all.zip"
set "SDK_SHA=E15FC6ADC0D19646D443D6322DA6BC00F14A0DAA6EF89A42A87EF6E85A86EC6B"
rem  The ST JRE patch rides in its own Release asset, NOT inside sdk-all.zip (checked: 4172 entries,
rem  no jre in it). It is only 2.4 MB, so --fetch always pulls it too - without it a damaged ST
rem  install can only be repaired from the 170 MB ST installer folder, which gets deleted afterwards.
set "SDK_JRE_URL=https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant/releases/latest/download/stm32cubeprog-jre-2.24.0.zip"
set "SDK_JRE_SHA=2D3C6CE8489D6BF160A61292E97A677CBBF795DB59AAD81F6B7BD6DDF691131C"

rem ---------- 1. find Python 3.11+ (install the bundled one when missing) ----------
rem  Order: system python (py -3 / python / python3) -> sdk\python313 (portable copy
rem  unpacked from sdk\sdk-all.zip, nothing installed) -> the bundled 30 MB installer
rem  run silently as the last resort.
set "PYCMD="
py -3 -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
if not errorlevel 1 set "PYCMD=py -3"
if not defined PYCMD (
  python -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYCMD=python"
)
if not defined PYCMD (
  python3 -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYCMD=python3"
)
if not defined PYCMD call :py_local
if not defined PYCMD call :install_python
if not defined PYCMD (
  echo [ERROR] Python 3.11+ not found and sdk\python313 could not be restored.
  echo         sdk\sdk-all.zip ships python313\ - check that the file is intact,
  echo         or install Python 3.12/3.13 from python.org and rerun install.bat.
  pause & exit /b 1
)
for /f "delims=" %%V in ('%PYCMD% -V 2^>^&1') do echo Using: %%V  (command: %PYCMD%)

rem ---------- 1.5 prepare sdk (all paths are relative to %ROOT%) ----------
rem  sdk\ holds third-party burn tools; too big for git, so they are shipped as
rem  sdk\sdk-all.zip and unpacked here. Zip contains:
rem    BurnTool_26.03.3\                 Huawei HiSilicon BurnTool (renamed to BurnTool after extract)
rem    flash_download_tool\              Espressif Flash Download Tool (flash_download_tool_3.9.11.exe
rem                                      renamed to flash_download_tool.exe after extract)
rem    hterm088-windows\                 serial tool (web button "Serial tool")
rem    SetupSTM32CubeProgrammer_2.24.0_win-x86_64\   ST official installer
rem  Version numbers are stripped from the paths the web app types: sdk\BurnTool_26.03.3 -> sdk\BurnTool
rem  and flash_download_tool_3.9.11.exe -> flash_download_tool.exe, both right after extract.
set "NEED_SDK="
rem  flash tool / serial tool count as present when their exe is there (either name for the flash tool).
if exist "%ROOT%\sdk\flash_download_tool\flash_download_tool.exe" goto :sdk_have_esp
if exist "%ROOT%\sdk\flash_download_tool\flash_download_tool_3.9.11.exe" goto :sdk_have_esp
set "NEED_SDK=1"
:sdk_have_esp
if not exist "%ROOT%\sdk\hterm088-windows" set "NEED_SDK=1"
rem  The ST installer folder is deleted once STM32CubeProgrammer is in place (170 MB of dead
rem  weight). So: no ST install + no installer folder -> re-extract. Skipped with --skip-st.
if /i "%~1"=="--skip-st" goto :sdk_have_st
if exist "%ROOT%\sdk\stm32cubeprog\bin\STM32_Programmer_CLI.exe" goto :sdk_have_st
if exist "%ROOT%\sdk\SetupSTM32CubeProgrammer_*" goto :sdk_have_st
set "NEED_SDK=1"
:sdk_have_st
rem  BurnTool counts as present under either name: sdk\BurnTool (renamed) or the zip's original folder.
if exist "%ROOT%\sdk\BurnTool\BurnTool.exe" goto :sdk_have_burntool
if exist "%ROOT%\sdk\BurnTool_26.03.3\BurnTool.exe" goto :sdk_have_burntool
set "NEED_SDK=1"
:sdk_have_burntool
if not defined NEED_SDK goto :sdk_done
:sdk_extract
if not exist "%ROOT%\sdk\sdk-all.zip" goto :sdk_nozip
echo [1.5] extracting sdk\sdk-all.zip ^(about 330 MB, be patient^) ...
"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%ROOT%\sdk\sdk-all.zip' -DestinationPath '%ROOT%\sdk' -Force"
call :sdk_has_tool
if not errorlevel 1 goto :sdk_ok
if not defined TAR goto :sdk_fail
echo     powershell extract failed, retrying with tar ...
"%TAR%" -xf "%ROOT%\sdk\sdk-all.zip" -C "%ROOT%\sdk"
call :sdk_has_tool
if not errorlevel 1 goto :sdk_ok
:sdk_fail
echo     [WARN] extract failed. Unzip sdk\sdk-all.zip into sdk\ manually, then rerun install.bat.
goto :sdk_done
:sdk_ok
call :sdk_rename
echo     sdk ready: BurnTool / flash_download_tool / hterm088-windows
goto :sdk_done
:sdk_nozip
rem  Create sdk\ even on the path that downloads nothing. Every document says "drop the file into
rem  sdk\", and someone who has just cloned the repo has no such folder - they would have to make it
rem  by hand before they could follow their own instructions.
if not exist "%ROOT%\sdk" mkdir "%ROOT%\sdk" >nul 2>&1
echo [1.5] sdk\sdk-all.zip not found - it ships as a Release asset, not inside git.
echo       %SDK_URL%
echo       %SDK_JRE_URL%
set "ARGS=%*"
rem  %* empty leaves ARGS undefined, and an undefined %ARGS% is not expanded at all, which
rem  would hand cmd a literal "%ARGS:--fetch=%" and make it fail. Check defined first.
if not defined ARGS goto :sdk_nofetch
if /i not "%ARGS:--fetch=%"=="%ARGS%" goto :sdk_do_fetch
:sdk_nofetch
echo [WARN] sdk\sdk-all.zip is missing, so the vendor tools cannot be unpacked.
echo        Either rerun "install.bat --fetch" to download it (339 MB) plus the 2.4 MB ST JRE
echo        patch, or download both from the Release above and drop them into sdk\ by hand.
echo        sdk-all.zip should contain BurnTool, flash_download_tool, hterm088-windows, ST installer.
goto :sdk_done
:sdk_do_fetch
call :fetch_sdk
if exist "%ROOT%\sdk\sdk-all.zip" goto :sdk_extract
goto :sdk_nofetch
:sdk_done
call :sdk_rename

rem ---------- 1.6 STM32CubeProgrammer: install into sdk\stm32cubeprog (relative) ----------
rem  ST ships no portable build: the .exe is a 7z self-extractor holding a JRE plus an IzPack
rem  installer. Two attempts:
rem    a) official silent  "<outer exe> -i silent -DUSER_INSTALL_DIR=..."  (works on many machines)
rem    b) fallback  tools\install-stm32.ps1  - cuts st_setup.jar out of the inner installer and runs
rem       "<jre>\bin\java.exe -DINSTALL_PATH=... -jar st_setup.jar -console -options-system"
rem       elevated, because the installer writes HKLM and rolls back without admin rights.
rem  No goto inside ( ) blocks: cmd reports "')' was unexpected" when jumping out of one.
rem  Once the install is verified (CLI + full JRE), :drop_st_setup deletes
rem  sdk\SetupSTM32CubeProgrammer_* - 170 MB that would otherwise sit there forever.
rem  "installed" means the GUI can start too: the bundled JRE is the fragile part.  A killed
rem  install leaves bin\jre\bin short of 60 natives (glass.dll, awt.dll, ...) while the CLI
rem  keeps working, so testing STM32_Programmer_CLI.exe alone would skip the repair forever.
set "STM_CLI=%ROOT%\sdk\stm32cubeprog\bin\STM32_Programmer_CLI.exe"
set "STM_GLASS=%ROOT%\sdk\stm32cubeprog\bin\jre\bin\glass.dll"
if exist "%STM_CLI%" if exist "%STM_GLASS%" goto :stm_have
if exist "%STM_CLI%" goto :stm_repair
if /i "%~1"=="--skip-st" goto :stm_skip

set "ST_SETUP="
for /d %%D in ("%ROOT%\sdk\SetupSTM32CubeProgrammer_*") do call :pick_st "%%~fD"
if not defined ST_SETUP goto :stm_noinstall

rem  A non-elevated silent install copies the whole tree and then rolls back when it
rem  cannot write HKLM, leaving a JRE that looks plausible but is short of natives.
rem  Skip that dead end and go straight to the script that asks for UAC.
net session >nul 2>&1
if errorlevel 1 goto :stm_elevate

echo [1.6] installing STM32CubeProgrammer -^> sdk\stm32cubeprog ^(silent, wait up to 90s^) ...
rem  start (not direct call): on some machines the silent installer hangs forever and a direct
rem  call would never return, so the wait loop below could not run.
start "" "%ST_SETUP%" -i silent -DUSER_INSTALL_DIR="%ROOT%\sdk\stm32cubeprog"
set "WAIT=0"
:stm_wait
rem  ping, not timeout: timeout aborts at once when stdin is redirected (unattended run),
rem  which killed the silent installer mid-copy and left a JRE short of 60 natives.
ping -n 6 127.0.0.1 >nul 2>&1
if exist "%STM_CLI%" goto :stm_ok
set /a WAIT+=1
if %WAIT% LSS 18 goto :stm_wait

echo     silent install did not land - switching to the scripted java install ...
taskkill /f /im "SetupSTM32CubeProgrammer*" >nul 2>&1
taskkill /f /im javaw.exe >nul 2>&1
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\install-stm32.ps1" -Root "%ROOT%"
if exist "%STM_CLI%" goto :stm_ok
goto :stm_gui

:stm_ok
rem  a landed install can still ship an incomplete JRE (see the note at 1.6); make sure the
rem  GUI prerequisites are there before claiming success.
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\fix-st-jre.ps1" -Root "%ROOT%"
echo     STM32CubeProgrammer ready at sdk\stm32cubeprog
call :drop_st_setup
goto :stm_done

rem  Install dir exists but the bundled JRE is short of natives: repair instead of reinstalling.
:stm_repair
echo [1.6] STM32CubeProgrammer present, its bundled JRE is incomplete - repairing ...
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\fix-st-jre.ps1" -Root "%ROOT%"
if exist "%STM_GLASS%" goto :stm_ok
echo     [WARN] JRE still incomplete: the GUI will not start (CLI and TrustedPackageCreator
echo            keep working). Put sdk\stm32cubeprog-jre-2.24.0.zip back, or reinstall with
echo            the graphical installer into %ROOT%\sdk\stm32cubeprog.
goto :stm_done

rem  Last resort: open the graphical installer with the folder pre-filled, user clicks Next.
:stm_elevate
echo [1.6] not elevated - requesting administrator rights for the ST installer ^(UAC^) ...
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\tools\install-stm32.ps1" -Root "%ROOT%"
if exist "%STM_CLI%" goto :stm_ok
goto :stm_gui

:stm_gui
rem  never start a second installer while one is still copying into the same folder
set "STM_RUN="
for /f "delims=" %%L in ('tasklist /nh 2^>nul ^| find /i "SetupSTM32CubeProgrammer"') do set "STM_RUN=1"
if not defined STM_RUN goto :stm_gui_open
echo     an ST installer is still running - let it finish, then rerun install.bat
goto :stm_done
:stm_gui_open
echo.
echo     [WARN] automatic install failed. Opening the graphical installer instead.
echo            If it shows no window, install on another PC and copy the folder here, or set
echo            .env ZMLM88_STM32_CLI to an existing bin\STM32_Programmer_CLI.exe.
echo            Target folder: %ROOT%\sdk\stm32cubeprog
echo            ^(it needs administrator rights, UAC will ask^)
start "" "%ST_SETUP%" -DUSER_INSTALL_DIR="%ROOT%\sdk\stm32cubeprog"
echo            STM32 is optional (ST chips only). Espressif / HiSilicon are unaffected.
goto :stm_done

:sdk_has_tool
rem  "sdk unpacked ok?" -> errorlevel 0 when BurnTool.exe is there, new name or old name.
if exist "%ROOT%\sdk\BurnTool\BurnTool.exe" exit /b 0
if exist "%ROOT%\sdk\BurnTool_26.03.3\BurnTool.exe" exit /b 0
exit /b 1

:sdk_rename
rem  Strip version numbers from the tool paths the web app types. Safe to call every run.
call :sdk_rename_burn
call :sdk_rename_esp
exit /b 0

:sdk_rename_burn
rem  sdk\BurnTool_26.03.3 -> sdk\BurnTool; does nothing when the old folder is absent,
rem  and never touches an existing sdk\BurnTool.
if not exist "%ROOT%\sdk\BurnTool_26.03.3" exit /b 0
if exist "%ROOT%\sdk\BurnTool" (
  echo     [WARN] sdk\BurnTool and sdk\BurnTool_26.03.3 both exist - keeping BurnTool
  echo            the old folder is a leftover from a previous extract, safe to delete
  exit /b 0
)
echo     renaming sdk\BurnTool_26.03.3 -^> sdk\BurnTool ...
move /y "%ROOT%\sdk\BurnTool_26.03.3" "%ROOT%\sdk\BurnTool" >nul 2>&1
if exist "%ROOT%\sdk\BurnTool\BurnTool.exe" (
  echo     renamed ok
) else (
  echo     [WARN] rename failed - BurnTool.exe is running? close it and run install.bat again.
)
exit /b 0

:sdk_rename_esp
rem  sdk\flash_download_tool\flash_download_tool_3.9.11.exe -> flash_download_tool.exe
rem  (the tool reads its own name from argv, so a plain rename is safe).
if not exist "%ROOT%\sdk\flash_download_tool\flash_download_tool_3.9.11.exe" exit /b 0
if exist "%ROOT%\sdk\flash_download_tool\flash_download_tool.exe" (
  rem  already renamed once: the versioned copy is a leftover from a later extract
  echo     [WARN] sdk\flash_download_tool has both flash_download_tool.exe and the 3.9.11 copy - keeping flash_download_tool.exe
  exit /b 0
)
echo     renaming flash_download_tool_3.9.11.exe -^> flash_download_tool.exe ...
move /y "%ROOT%\sdk\flash_download_tool\flash_download_tool_3.9.11.exe" "%ROOT%\sdk\flash_download_tool\flash_download_tool.exe" >nul 2>&1
if exist "%ROOT%\sdk\flash_download_tool\flash_download_tool.exe" (
  echo     renamed ok
) else (
  echo     [WARN] rename failed - the flash tool is running? close it and run install.bat again.
)
exit /b 0

:drop_st_setup
rem  After a good install the ~170 MB ST installer folder has done its job: drop it, so the
rem  project does not carry a second copy of the tool. Normal reruns do not need it, only a
rem  JRE repair does - and that case is covered by sdk\stm32cubeprog-jre-2.24.0.zip, which
rem  --fetch pulls as its own Release asset (it is not inside sdk-all.zip).
if not exist "%ROOT%\sdk\SetupSTM32CubeProgrammer_*" exit /b 0
set "ST_RUN="
for /f "delims=" %%L in ('tasklist /nh 2^>nul ^| find /i "SetupSTM32CubeProgrammer"') do set "ST_RUN=1"
if defined ST_RUN (
  echo     [WARN] an ST installer is still running - keeping sdk\SetupSTM32CubeProgrammer_*
  exit /b 0
)
for /d %%D in ("%ROOT%\sdk\SetupSTM32CubeProgrammer_*") do call :drop_st_dir "%%~fD"
exit /b 0

:drop_st_dir
echo     removing installer folder %~nx1 ...
rmdir /s /q "%~1"
if exist "%~1" (
  echo     [WARN] could not remove %~nx1 - close any ST installer and delete it by hand
) else (
  echo     removed %~nx1
)
exit /b 0

:pick_st
if exist "%~1\SetupSTM32CubeProgrammer_2.24.0_win64.exe" set "ST_SETUP=%~1\SetupSTM32CubeProgrammer_2.24.0_win64.exe"
if defined ST_SETUP exit /b 0
if exist "%~1\SetupSTM32CubeProgrammer_win64.exe" set "ST_SETUP=%~1\SetupSTM32CubeProgrammer_win64.exe"
if defined ST_SETUP exit /b 0
for %%F in ("%~1\SetupSTM32CubeProgrammer*_win64.exe" "%~1\SetupSTM32CubeProgrammer*.exe") do if exist "%%~fF" set "ST_SETUP=%%~fF"
exit /b 0

:stm_noinstall
echo.
echo [STM32] installer not found under sdk\SetupSTM32CubeProgrammer_^*
echo         Normal on a fresh clone, where sdk-all.zip has not been unpacked yet - and after
echo         install.bat has deleted the installer folder because STM32CubeProgrammer was in place.
echo         Unzip sdk\sdk-all.zip into sdk\ to get the installer, or install ST manually:
echo           install dir:  %ROOT%\sdk\stm32cubeprog
echo           or point .env ZMLM88_STM32_CLI to its bin\STM32_Programmer_CLI.exe
echo.
goto :stm_done

:stm_have
echo [skip] STM32CubeProgrammer already installed at sdk\stm32cubeprog
call :drop_st_setup
goto :stm_done

:stm_skip
echo [skip] --skip-st given, STM32CubeProgrammer not installed

:stm_done

rem ---------- 2. virtual env ----------
if exist "%ROOT%\.venv\Scripts\python.exe" goto :venv_ok
echo [1/4] creating .venv ...
%PYCMD% -m venv "%ROOT%\.venv"
if exist "%ROOT%\.venv\Scripts\python.exe" goto :venv_ok
echo [ERROR] .venv creation failed. Delete .venv and run install.bat again.
pause & exit /b 1
:venv_ok

set "PY=%ROOT%\.venv\Scripts\python.exe"
rem  China-first: the tsinghua mirror answers in a second while pypi.org regularly stalls
rem  in the middle of a download. Override with ZMLM88_PIP_INDEX on another network.
set "IDX=%ZMLM88_PIP_INDEX%"
if "%IDX%"=="" set "IDX=https://pypi.tuna.tsinghua.edu.cn/simple"

echo [2/4] installing fastapi / uvicorn / openpyxl / pywinauto ...
"%PY%" -m pip install --disable-pip-version-check -q --prefer-binary --retries 5 --timeout 60 -i "%IDX%" -r "%ROOT%\requirements.txt"
if not errorlevel 1 goto :pip_ok
echo     %IDX% failed, retry with https://mirrors.aliyun.com/pypi/simple ...
"%PY%" -m pip install --disable-pip-version-check -q --prefer-binary --retries 5 --timeout 60 -i "https://mirrors.aliyun.com/pypi/simple" -r "%ROOT%\requirements.txt"
if not errorlevel 1 goto :pip_ok
echo     mirror failed, retry with https://pypi.org/simple ...
"%PY%" -m pip install --disable-pip-version-check -q --prefer-binary --retries 5 --timeout 60 -i "https://pypi.org/simple" -r "%ROOT%\requirements.txt"
if not errorlevel 1 goto :pip_ok
echo [ERROR] pip install failed. Check network / proxy, then run this script again.
echo         Own index: set ZMLM88_PIP_INDEX=https://your.mirror/simple  then rerun install.bat
pause & exit /b 1
:pip_ok

echo [3/4] preparing .env ...
if exist "%ROOT%\.env" goto :env_ok
if exist "%ROOT%\.env.example" goto :env_copy
type nul > "%ROOT%\.env"
goto :env_done
:env_copy
copy /y "%ROOT%\.env.example" "%ROOT%\.env" >nul
:env_done
echo     generated .env from .env.example ^(port 9494, no password^)
goto :env_ok2
:env_ok
echo     .env already exists, keep it
:env_ok2

echo [4/4] creating data / logs ...
if not exist "%ROOT%\data" mkdir "%ROOT%\data"
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs"
if not exist "%ROOT%\data\firmware" mkdir "%ROOT%\data\firmware"
rem  First run: if data\ holds no workbook yet, copy the starter sheet
rem  templates\zmlm88-software-records.xlsx (3 sample rows) to the default name,
rem  so the web UI never opens on "data file not found".
rem  If data\ already holds an .xlsx, nothing is touched.
if not exist "%ROOT%\data\*.xlsx" if exist "%ROOT%\templates\zmlm88-software-records.xlsx" copy /y "%ROOT%\templates\zmlm88-software-records.xlsx" "%ROOT%\data\zmlm88-software-records.xlsx" >nul

echo.
echo === install finished, running self-check ===
"%PY%" -m app.check
echo.
echo Next: start.bat        ^(start the web service and open the browser^)
echo.
pause
exit /b 0

rem ============================================================
rem  bundled Python: use sdk\python313, or install it from sdk\sdk-all.zip
rem  (subroutines - keep them below "pause", the main flow must not fall in)
rem ============================================================

:py_local
rem  This script's own copy, installed earlier into sdk\python313 (relative path, per-user,
rem  no HKLM write). Nothing to do when it is absent or too old.
if not exist "%ROOT%\sdk\python313\python.exe" exit /b 0
"%ROOT%\sdk\python313\python.exe" -c "import sys;raise SystemExit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1
if errorlevel 1 exit /b 0
set PYCMD="%ROOT%\sdk\python313\python.exe"
exit /b 0

:install_python
rem  sdk-all.zip ships python313\ as a ready-to-run folder. Unpacking it needs no admin
rem  rights, writes no registry key and cannot be stopped by the silent-install quirks
rem  (same version already installed, target folder locked, security software). The
rem  30 MB installer stays in the zip as a fallback for older packages.
set "PYDIR=%ROOT%\sdk\python313"
if not exist "%ROOT%\sdk\sdk-all.zip" goto :py_pkg_only

:py_unpack
echo [1] Python 3.11+ not found - unpacking the portable python313 from sdk\sdk-all.zip ...
if exist "%PYDIR%" rmdir /s /q "%PYDIR%" 2>nul
if defined TAR "%TAR%" -xf "%ROOT%\sdk\sdk-all.zip" -C "%ROOT%\sdk" "python313/*" >nul 2>&1
if exist "%PYDIR%\python.exe" goto :py_unpacked
"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.IO.Compression.FileSystem; $z=[IO.Compression.ZipFile]::OpenRead('%ROOT%\sdk\sdk-all.zip'); $out='%ROOT%\sdk'; $n=0; foreach ($e in $z.Entries) { if ($e.FullName -notlike 'python313/*') { continue }; $t=Join-Path $out $e.FullName; $d=Split-Path -Parent $t; if ($d) { New-Item -ItemType Directory -Force -Path $d | Out-Null }; if ($e.Name -ne '') { [IO.Compression.ZipFileExtensions]::ExtractToFile($e,$t,$true); $n++ } }; $z.Dispose(); Write-Host ('    extracted ' + $n + ' files to sdk\python313')"
if not exist "%PYDIR%\python.exe" goto :py_pkg_only

:py_unpacked
call :py_local
if not defined PYCMD goto :py_pkg_only
echo [1] python ready: sdk\python313 ^(portable copy, nothing installed^)
exit /b 0

:py_pkg_only
rem  Fallback: run the bundled installer silently into sdk\python313.
set "PY_PKG=%ROOT%\sdk\python-3.13.17-amd64.exe"
if exist "%PY_PKG%" goto :py_run
if not exist "%ROOT%\sdk\sdk-all.zip" goto :py_nozip
echo [1] portable copy missing - pulling python-3.13.17-amd64.exe out of sdk\sdk-all.zip ...
if not defined TAR goto :py_unzip_ps
"%TAR%" -xf "%ROOT%\sdk\sdk-all.zip" -C "%ROOT%\sdk" python-3.13.17-amd64.exe
if exist "%PY_PKG%" goto :py_run
:py_unzip_ps
"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "Add-Type -AssemblyName System.IO.Compression.FileSystem; $z=[IO.Compression.ZipFile]::OpenRead('%ROOT%\sdk\sdk-all.zip'); $e=$z.Entries | Where-Object { $_.FullName -eq 'python-3.13.17-amd64.exe' } | Select-Object -First 1; if ($e) { [IO.Compression.ZipFileExtensions]::ExtractToFile($e, '%ROOT%\sdk\python-3.13.17-amd64.exe', $true) }; $z.Dispose()"
if not exist "%PY_PKG%" goto :py_nozip

:py_run
echo [1] installing bundled Python 3.13 -^> sdk\python313 ^(silent, this user only, no admin^) ...
if exist "%PYDIR%" rmdir /s /q "%PYDIR%" 2>nul
if not exist "%ROOT%\logs" mkdir "%ROOT%\logs" >nul 2>&1
rem  start /wait: the installer is a bundle that returns before its child finishes otherwise.
rem  /log keeps the installer's own reason for a failed run inside the project.
start /wait "" "%PY_PKG%" /quiet InstallAllUsers=0 PrependPath=0 Shortcuts=0 Include_launcher=0 Include_test=0 Include_pip=1 TargetDir="%PYDIR%" /log "%ROOT%\logs\python-install.log"
set "PYRC=%ERRORLEVEL%"
echo     installer exit code: %PYRC%
call :py_local
if not defined PYCMD goto :py_fail
echo [1] python ready: sdk\python313
del /f /q "%PY_PKG%" >nul 2>&1
if exist "%PY_PKG%" (
  echo     [WARN] could not delete sdk\python-3.13.17-amd64.exe - delete it by hand
) else (
  echo     removed the installer: sdk\python-3.13.17-amd64.exe
)
exit /b 0

:py_fail
echo     [WARN] silent install failed ^(exit code %PYRC%^) - no python.exe in sdk\python313
echo            Installer log: %ROOT%\logs\python-install.log
echo            Usual causes: the same Python version is already installed for this user,
echo            the target folder was still open, or security software blocked the run.
echo            Opening the graphical installer - choose "%PYDIR%" as target folder,
echo            finish it, then run install.bat again.
start "" "%PY_PKG%"
exit /b 1

:py_nozip
echo     [WARN] sdk\sdk-all.zip has neither python313\ nor python-3.13.17-amd64.exe
echo            Put python313\ or the installer into sdk\, or install Python 3.12/3.13
echo            by hand, then rerun install.bat.
exit /b 1

rem ---------- :fetch_sdk - pull the Release assets and verify them ----------
rem  Two files, not one: sdk-all.zip (339 MB, the whole vendor bundle) and the ST JRE patch
rem  (2.4 MB) which is a separate asset and is NOT inside sdk-all.zip. The first is required - no
rem  vendor tools means no flashing - while the patch only matters when STM32CubeProgrammer's
rem  bundled JRE turns out short of natives, so a failure there is a warning, not a stop.
rem  curl.exe ships with Windows 10 1803 and later; Invoke-WebRequest is the fallback.
:fetch_sdk
if not exist "%ROOT%\sdk" mkdir "%ROOT%\sdk" >nul 2>&1
set "CURL=%SystemRoot%\System32\curl.exe"
if not exist "%CURL%" set "CURL="
echo     downloading 339 MB from the latest Release - slow lines can take 30 minutes ...
call :fetch_one "%SDK_URL%" "%ROOT%\sdk\sdk-all.zip" "%SDK_SHA%" "sdk-all.zip"
if errorlevel 1 exit /b 1
echo     downloading the 2.4 MB ST JRE patch ...
call :fetch_one "%SDK_JRE_URL%" "%ROOT%\sdk\stm32cubeprog-jre-2.24.0.zip" "%SDK_JRE_SHA%" "stm32cubeprog-jre-2.24.0.zip"
if errorlevel 1 echo     [WARN] the JRE patch did not arrive - only matters if STM32CubeProgrammer's GUI later refuses to start.
exit /b 0

rem ---------- :fetch_one <url> <dest> <sha256> <label> ----------
rem  Delayed expansion inside: the hash loop sets GOT per line and %GOT% would be frozen at parse.
:fetch_one
setlocal EnableDelayedExpansion
set "F_URL=%~1"
set "F_DST=%~2"
set "F_SHA=%~3"
set "F_LAB=%~4"
if defined CURL (
  "%CURL%" -L --fail --retry 2 --retry-delay 3 --progress-bar -o "%F_DST%" "%F_URL%"
) else (
  "%PS%" -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; try { Invoke-WebRequest -Uri '%F_URL%' -OutFile '%F_DST%' -UseBasicParsing } catch { exit 1 }"
)
if not exist "%F_DST%" (
  echo     [WARN] !F_LAB! download failed - no network, or GitHub is not reachable from this machine.
  endlocal & exit /b 1
)
echo     verifying !F_LAB! SHA-256 ...
set "GOT="
for /f "skip=1 delims=" %%H in ('certutil -hashfile "%F_DST%" SHA256 2^>nul') do (
  if not defined GOT if not "%%H"=="" set "GOT=%%H"
)
set "GOT=!GOT: =!"
if /i "!GOT!"=="!F_SHA!" (
  echo     !F_LAB! ok, SHA-256 matches
  endlocal & exit /b 0
)
echo     [WARN] !F_LAB! SHA-256 mismatch - the download was deleted.
echo            expected !F_SHA!
echo            got      !GOT!
del /q "%F_DST%" >nul 2>&1
endlocal & exit /b 1
