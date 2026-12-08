# -*- mode: python ; coding: utf-8 -*-
"""Receita do PyInstaller para gerar o executável do BLL Compras.

Use ``gerar_instalador.bat`` (ou ``python -m PyInstaller bll_scraper.spec``).
O resultado fica em ``dist/BLL Compras/``.
"""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# O Selenium 4.5x importa os drivers sob demanda (``webdriver.__getattr__``),
# então a análise estática do PyInstaller não enxerga módulos como
# ``selenium.webdriver.chrome.webdriver``. Sem esta lista o executável falhava
# com "No module named 'selenium.webdriver.chrome.webdriver'" ao buscar editais.
submodulos_selenium = collect_submodules("selenium")

app = Analysis(
    ["interface.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("recursos/bll.ico", "recursos"),
        ("recursos/bll.png", "recursos"),
        ("recursos/modelos", "recursos/modelos"),
        # Inclui o selenium-manager (baixa/gerencia o ChromeDriver sozinho).
        *collect_data_files("selenium"),
    ],
    hiddenimports=submodulos_selenium,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "numpy", "pandas", "PIL"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(app.pure)

exe = EXE(
    pyz,
    app.scripts,
    [],
    exclude_binaries=True,
    name="BLL Compras",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="recursos/bll.ico",
    version="recursos/versao_info.txt",
)

colecao = COLLECT(
    exe,
    app.binaries,
    app.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="BLL Compras",
)
