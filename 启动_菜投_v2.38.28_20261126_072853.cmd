@echo off
setlocal
chcp 65001 >nul
title Caitou v2.38.28 2026-11-26 07:28:53 CST
cd /d "%~dp0"
set "CAITOU_PUBLIC_SNAPSHOT="
if not defined PORT set "PORT=8056"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
if /i "%~1"=="--no-browser" goto no_browser
"%PY%" -B hosted.py --real --open
if errorlevel 1 pause
exit /b %ERRORLEVEL%
:no_browser
"%PY%" -B hosted.py --real
exit /b %ERRORLEVEL%
