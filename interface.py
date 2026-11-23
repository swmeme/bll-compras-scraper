#!/usr/bin/env python
"""Abre a interface gráfica do extrator da BLL Compras.

Uso normal: dê dois cliques em ``interface.bat`` ou execute::

    python interface.py

A interface é feita em Tkinter (que já acompanha o Python); não é preciso
instalar nada além do ``requirements.txt``.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _avisar(erro: Exception) -> None:
    mensagem = (
        "Não foi possível abrir a interface do BLL Compras.\n\n"
        f"Detalhe: {erro}\n\n"
        "Rode o setup.bat na pasta do projeto\n"
        "(ou instale as dependências com: pip install -r requirements.txt)."
    )
    try:
        import tkinter as tk
        from tkinter import messagebox

        raiz = tk.Tk()
        raiz.withdraw()
        messagebox.showerror("BLL Compras", mensagem)
        raiz.destroy()
    except Exception:  # noqa: BLE001
        print(mensagem, file=sys.stderr)


def main() -> int:
    raiz = Path(__file__).resolve().parent
    if str(raiz) not in sys.path:
        sys.path.insert(0, str(raiz))

    try:
        from bll_scraper.gui import main as abrir_interface
    except ModuleNotFoundError as exc:
        _avisar(exc)
        return 1

    return abrir_interface(autoteste="--autoteste" in sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
