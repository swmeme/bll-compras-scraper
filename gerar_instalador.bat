@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  BLL Compras - geracao do executavel e do instalador
echo ============================================================
echo.

echo [1/4] Verificando o Python...
python --version >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado no PATH. Instale o Python 3.10+ e tente de novo.
    goto erro
)

echo [2/4] Instalando dependencias de empacotamento...
python -m pip install --upgrade --quiet pyinstaller >nul
if errorlevel 1 goto erro

echo [3/4] Gerando o executavel com PyInstaller...
python -m PyInstaller --noconfirm --clean bll_scraper.spec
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

echo.
echo ============================================================
echo  Pronto!
echo  Executavel: dist\BLL Compras\BLL Compras.exe
echo  Instalador: dist\Instalador BLL Compras 2.1.0.exe
echo ============================================================
if not defined BLL_NO_PAUSE pause
exit /b 0

:erro
echo.
echo Falha na geracao. Leia as mensagens acima.
if not defined BLL_NO_PAUSE pause
exit /b 1