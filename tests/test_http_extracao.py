"""Testes da consulta rápida do fim das propostas (sem acessar o site)."""

from __future__ import annotations

import unittest
from datetime import datetime
from unittest.mock import patch

from bll_scraper.http_extracao import ExtracaoHTTPError, data_fim_propostas

HTML_INFO = """
<table>
  <tr>
    <td><label>Fim recebimento de propostas</label></td>
    <td><input id="ProposalAnalysisStart" value="24/11/2026 07:00"></td>
  </tr>
</table>
"""


class DataFimPropostasTests(unittest.TestCase):
    def test_le_a_data_do_process_information(self) -> None:
        with patch(
            "bll_scraper.http_extracao._postar", return_value=HTML_INFO
        ) as postar:
            data = data_fim_propostas(
                "https://bllcompras.com/Process/ProcessView?param1=abc%3D",
                timeout=10,
            )

        self.assertEqual(data, datetime(2026, 11, 24, 7, 0))
        postar.assert_called_once()

    def test_link_sem_param1_e_erro(self) -> None:
        with self.assertRaises(ExtracaoHTTPError):
            data_fim_propostas("https://bllcompras.com/Process/ProcessView")

    def test_data_invalida_retorna_none(self) -> None:
        html = '<input id="ProposalAnalysisStart" value="sem data">'
        with patch("bll_scraper.http_extracao._postar", return_value=html):
            data = data_fim_propostas(
                "https://bllcompras.com/Process/ProcessView?param1=x"
            )

        self.assertIsNone(data)


if __name__ == "__main__":
    unittest.main()
