"""Testes do resumo de processo (lotes, itens e categorias)."""

from __future__ import annotations

import unittest

from bll_scraper.models import Item, Lote, Processo
from bll_scraper.resumo import (
    formatar_moeda,
    formatar_quantidade,
    resumir,
    texto_categorias,
)


def _processo() -> Processo:
    return Processo(
        url="https://bllcompras.com/Process/ProcessView?param1=x",
        campos={"PROMOTOR": "MUNICIPIO DE EXEMPLO"},
        lotes=[
            Lote(
                numero="1",
                titulo="Informática",
                valor_referencia=1000.0,
                itens=[
                    Item("1", "Notebook 15", "Un", 2, 500.0),
                    Item("2", "Monitor 24", "Un", 2, 0.0),
                ],
            ),
            Lote(
                numero="2",
                titulo="Mobiliário",
                valor_referencia=300.0,
                itens=[Item("1", "Cadeira giratória", "Un", 3, 100.0)],
            ),
        ],
    )


class ResumoTests(unittest.TestCase):
    def test_resume_lotes_itens_e_categorias(self) -> None:
        resumo = resumir(_processo())

        self.assertEqual(resumo.total_lotes, 2)
        self.assertEqual(resumo.total_itens, 3)
        self.assertEqual(resumo.total_referencia, 1300.0)
        self.assertEqual(dict(resumo.categorias)["Informática"], 2)
        self.assertEqual(dict(resumo.categorias)["Mobiliário"], 1)

    def test_texto_de_categorias(self) -> None:
        self.assertEqual(
            texto_categorias([("Informática", 2), ("Mobiliário", 1)]),
            "Informática (2) · Mobiliário (1)",
        )
        self.assertEqual(texto_categorias([]), "Sem categorias identificadas")

    def test_formata_moeda(self) -> None:
        self.assertEqual(formatar_moeda(1234.5), "R$ 1.234,50")
        self.assertEqual(formatar_moeda(None), "—")

    def test_formata_quantidade(self) -> None:
        self.assertEqual(formatar_quantidade(2.0), "2")
        self.assertEqual(formatar_quantidade(1.5), "1,50")
        self.assertEqual(formatar_quantidade(None), "—")


if __name__ == "__main__":
    unittest.main()
