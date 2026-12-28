@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not defined PORT set "PORT=18755"
set "OPEN_ARG=--open"
if /i "%~1"=="--no-browser" set "OPEN_ARG="
if not defined CAITOU_PYTHON set "CAITOU_PYTHON=python"
"%CAITOU_PYTHON%" -B hosted.py %OPEN_ARG%
if errorlevel 1 (
  echo Please check Python and port availability.
  if defined OPEN_ARG pause
  exit /b 1
)
