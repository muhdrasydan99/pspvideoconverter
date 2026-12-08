@echo off
setlocal
cd /d "%~dp0"

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw main.py %*
    exit /b 0
)

py main.py %*
if errorlevel 1 pause
