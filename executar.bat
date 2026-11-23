@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" scrape.py %*
) else (
    python scrape.py %*
)
set CODIGO=%ERRORLEVEL%
if not "%CODIGO%"=="0" pause
if "%~1"=="" pause
exit /b %CODIGO%
