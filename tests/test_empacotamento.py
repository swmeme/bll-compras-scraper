"""Garante que o executável inclui os módulos do Selenium carregados sob demanda.

O Selenium 4.5x importa os drivers por ``__getattr__``/``importlib``; sem os
``hiddenimports`` no ``bll_scraper.spec`` o app instalado quebrava com
``No module named 'selenium.webdriver.chrome.webdriver'``.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from bll_scraper.scraper import validar_selenium

RAIZ = Path(__file__).resolve().parent.parent


class TestEmpacotamento(unittest.TestCase):
    def test_spec_inclui_submodulos_do_selenium(self) -> None:
        spec = (RAIZ / "bll_scraper.spec").read_text(encoding="utf-8")

        self.assertIn('collect_submodules("selenium")', spec)
        self.assertIn("hiddenimports=submodulos_selenium", spec)

    def test_modulos_preguicosos_do_selenium_importam(self) -> None:
        validar_selenium()


if __name__ == "__main__":
    unittest.main()
