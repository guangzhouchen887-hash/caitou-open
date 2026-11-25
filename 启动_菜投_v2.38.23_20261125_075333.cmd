@echo off
setlocal
chcp 65001 >nul
title Caitou v2.38.23 2026-11-25 07:53:33 CST
cd /d "%~dp0"
set "CAITOU_PUBLIC_SNAPSHOT="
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
