@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%PORT%"=="" set "PORT=18755"
set "OPEN_ARG=--open"
echo %* | findstr /i /c:"--no-browser" >nul && set "OPEN_ARG="
python hosted.py %OPEN_ARG%
