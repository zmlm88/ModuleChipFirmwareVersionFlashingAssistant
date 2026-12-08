@echo off
rem ---------------------------------------------------------------------------
rem ModuleChipFirmwareVersionFlashingAssistant - stop.bat
rem Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
rem Licensed under the ZMLM88 Software License (see LICENSE):
rem   Free for personal and non-commercial use. Commercial use or redistribution
rem   requires written permission. Do not remove the copyright notice or build fingerprint.
rem ---------------------------------------------------------------------------
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem ============================================================
rem  Stop the local web service (kills the PID listening on the port)
rem    stop.bat            port from .env (ZMLM88_PUBLIC_PORT), default 9494
rem    stop.bat 8088       explicit port
rem  Note: only the local web service is stopped; vendor flashers are left alone (close them yourself).
rem ============================================================

set "PORT=%~1"
if "%PORT%"=="" (
  for /f "usebackq tokens=1,* delims==" %%A in (`findstr /b /c:"ZMLM88_PUBLIC_PORT=" ".env" 2^>nul`) do set "PORT=%%B"
)
if "%PORT%"=="" set "PORT=9494"
set "PORT=%PORT: =%"

set "FOUND="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:"LISTENING" ^| findstr /r /c:":%PORT% "') do (
  set "FOUND=1"
  echo Killing PID %%P ^(port %PORT%^) ...
  taskkill /f /pid %%P >nul 2>&1
)

if defined FOUND (
  echo Port %PORT% released.
) else (
  echo Nothing is listening on port %PORT%.
)