@echo off
setlocal
chcp 65001 >nul
title Caitou v2.38.24 2026-11-25 08:56:31 CST
cd /d "%~dp0"
set "CAITOU_PUBLIC_SNAPSHOT="
if not defined PORT set "PORT=8056"
if exist "%~dp0..\caitou-full-web\.akshare-runtime" set "PYTHONPATH=%~dp0..\caitou-full-web\.akshare-runtime;%PYTHONPATH%"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
if /i "%~1"=="--no-browser" goto no_browser
"%PY%" -B hosted.py --real --open
if errorlevel 1 pause
exit /b %ERRORLEVEL%
:no_browser
"%PY%" -B hosted.py --real
exit /b %ERRORLEVEL%
