@echo off
cd /d "%~dp0"
python scrape.py %*
set CODIGO=%ERRORLEVEL%
if not "%CODIGO%"=="0" pause
if "%~1"=="" pause
exit /b %CODIGO%
