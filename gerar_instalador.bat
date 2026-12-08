@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  BLL Compras - geracao do executavel e do instalador
echo ============================================================
echo.

echo [1/4] Verificando o Python...
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
%PY% --version >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado no PATH. Rode setup.bat ou instale o Python 3.10+.
    goto erro
)

echo [2/4] Instalando dependencias de empacotamento...
%PY% -m pip install --upgrade --quiet -r requirements-dev.txt >nul
if errorlevel 1 goto erro

echo [3/4] Gerando o executavel com PyInstaller...
%PY% -m PyInstaller --noconfirm --clean bll_scraper.spec
if errorlevel 1 goto erro

echo      Testando o executavel gerado...
start "" /wait "dist\BLL Compras\BLL Compras.exe" --autoteste
if errorlevel 1 (
    echo O executavel abriu com erro. Veja as mensagens acima.
    goto erro
)

echo [4/4] Gerando o instalador com o Inno Setup...
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Inno Setup 6 nao encontrado.
    echo Instale com:  winget install JRSoftware.InnoSetup
    goto erro
)
"%ISCC%" instalador.iss
if errorlevel 1 goto erro

rem Le a versao do instalador.iss para nomear o arquivo e o checksum.
for /f "tokens=3" %%v in ('findstr /r /c:"^#define MeuAppVersao" instalador.iss') do set "VERSAO=%%~v"
if not defined VERSAO (
    echo Nao foi possivel ler MeuAppVersao de instalador.iss.
    goto erro
)
set "INSTALADOR=dist\Instalador BLL Compras %VERSAO%.exe"
if not exist "%INSTALADOR%" (
    echo Instalador nao encontrado: %INSTALADOR%
    goto erro
)

rem Gera o .sha256 no mesmo formato das releases: <hash>  <arquivo>
for /f "delims=" %%h in ('powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 -LiteralPath $env:INSTALADOR).Hash"') do set "HASH=%%h"
if not defined HASH (
    echo Nao foi possivel calcular o SHA-256 do instalador.
    goto erro
)
> "%INSTALADOR%.sha256" echo %HASH%  Instalador BLL Compras %VERSAO%.exe

echo.
echo ============================================================
echo  Pronto!
echo  Executavel: dist\BLL Compras\BLL Compras.exe
echo  Instalador: %INSTALADOR%
echo  SHA-256:    %HASH%
echo ============================================================
if not defined BLL_NO_PAUSE pause
exit /b 0

:erro
echo.
echo Falha na geracao. Leia as mensagens acima.
if not defined BLL_NO_PAUSE pause
exit /b 1