"""Testes do registro JSON do processo."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from bll_scraper.models import Item, Lote, Processo
from bll_scraper.processos import carregar, salvar


def _processo() -> Processo:
    return Processo(
        url="https://bllcompras.com/Process/ProcessView?param1=abc",
        campos={
            "PROMOTOR": "MUNICÍPIO DE EXEMPLO",
            "Nº EDITAL": "PE-001/2026",
            "Nº PROC. ADM.": "2026.01.0001",
            "INICIO DISPUTA": datetime(2026, 12, 1, 9, 0),
            "FONE PROMOTOR": 8835310295,
        },
        lotes=[
            Lote(
                numero="1",
                titulo="MATERIAIS",
                itens=[Item("1", "CANETA", "Unidade", 10.0, 2.5)],
            )
        ],
        extraido_em=datetime(2026, 11, 23, 15, 0),
    )


class TestProcessos(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_salva_e_carrega(self) -> None:
        original = _processo()
        salvar(original, self.pasta)

        carregado = carregar(self.pasta)
        self.assertIsNotNone(carregado)
        self.assertEqual(carregado.url, original.url)
        self.assertEqual(carregado.promotor, original.promotor)
        self.assertEqual(carregado.numero_edital, original.numero_edital)
        self.assertEqual(carregado.campos["FONE PROMOTOR"], 8835310295)
        self.assertEqual(carregado.campos["INICIO DISPUTA"], datetime(2026, 12, 1, 9, 0))
        self.assertEqual(len(carregado.lotes), 1)
        self.assertEqual(carregado.lotes[0].itens[0].descricao, "CANETA")
        self.assertEqual(carregado.lotes[0].itens[0].valor_total, 25.0)

    def test_pasta_sem_json_devolve_none(self) -> None:
        self.assertIsNone(carregar(self.pasta))


if __name__ == "__main__":
    unittest.main()
