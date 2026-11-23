@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  BLL Compras - preparacao do ambiente (.venv)
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Criando o ambiente virtual .venv...
    py -3 -m venv .venv 2>nul
    if not exist ".venv\Scripts\python.exe" python -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo Python nao encontrado. Instale o Python 3.10+ e tente de novo.
        goto erro
    )
) else (
    echo [1/3] Ambiente virtual .venv ja existe.
)

echo [2/3] Atualizando o pip...
".venv\Scripts\python.exe" -m pip install --upgrade --quiet pip
if errorlevel 1 goto erro

echo [3/3] Instalando as dependencias do requirements.txt...
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
if errorlevel 1 goto erro

echo.
echo Ambiente pronto em .venv:
".venv\Scripts\python.exe" -c "import sys, selenium, bs4, openpyxl; print('  Python', sys.version.split()[0]); print('  selenium', selenium.__version__); print('  beautifulsoup4', bs4.__version__); print('  openpyxl', openpyxl.__version__)"
echo.
echo Use interface.bat (interface grafica) ou executar.bat (linha de comando).
if not defined BLL_NO_PAUSE pause
exit /b 0

:erro
echo.
echo Falha na preparacao do ambiente.
if not defined BLL_NO_PAUSE pause
exit /b 1
