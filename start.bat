@echo off
rem ---------------------------------------------------------------------------
rem ModuleChipFirmwareVersionFlashingAssistant - start.bat
rem Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
rem Licensed under the ZMLM88 Software License (see LICENSE):
rem   Free for personal and non-commercial use. Commercial use or redistribution
rem   requires written permission. Do not remove the copyright notice or build fingerprint.
rem ---------------------------------------------------------------------------
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title ZMLM88 single-PC service

rem ============================================================
rem  Start the web service on THIS machine (uvicorn only, no nginx)
rem    start.bat                    port from .env (9494), opens browser
rem    start.bat --port 8088        another port
rem    start.bat --host 127.0.0.1   this machine only
rem    start.bat --no-browser       do not open browser
rem  Stop: Ctrl+C in this window, or run stop.bat in another window
rem ============================================================

if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] not installed yet. Run install.bat first.
  pause & exit /b 1
)

".venv\Scripts\python.exe" -m app.serve %*

if errorlevel 1 (
  echo.
  echo Service exited with code %ERRORLEVEL%. See the message above.
  pause
)