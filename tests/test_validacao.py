"""Testes da validação de links de processo."""

from __future__ import annotations

import unittest

from bll_scraper.scraper import url_de_processo


class TestUrlDeProcesso(unittest.TestCase):
    def test_aceita_dominio_e_subdominio(self) -> None:
        self.assertTrue(
            url_de_processo("https://bllcompras.com/Process/ProcessView?param1=a")
        )
        self.assertTrue(
            url_de_processo("http://www.bllcompras.com/Process/ProcessView?param1=a")
        )

    def test_rejeita_dominios_parecidos(self) -> None:
        self.assertFalse(
            url_de_processo("https://bllcompras.com.outro-site.com/Process/ProcessView")
        )
        self.assertFalse(
            url_de_processo("https://outrabllcompras.com/Process/ProcessView")
        )

    def test_rejeita_outros_links(self) -> None:
        links = [
            "",
            "ftp://bllcompras.com/Process/ProcessView",
            "https://bllcompras.com/editais",
            "https://exemplo.com/Process/ProcessView",
        ]
        for link in links:
            with self.subTest(link=link):
                self.assertFalse(url_de_processo(link))


if __name__ == "__main__":
    unittest.main()
