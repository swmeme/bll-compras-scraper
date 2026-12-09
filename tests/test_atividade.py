"""Testes dos textos/cálculos do indicador de atividade (sem Tk)."""

from __future__ import annotations

import unittest

from bll_scraper.atividade import (
    formatar_tempo,
    fracao_progresso,
    texto_progresso,
)


class FormatacaoTests(unittest.TestCase):
    def test_minutos_e_segundos(self) -> None:
        self.assertEqual(formatar_tempo(0), "0:00")
        self.assertEqual(formatar_tempo(9), "0:09")
        self.assertEqual(formatar_tempo(65), "1:05")

    def test_horas(self) -> None:
        self.assertEqual(formatar_tempo(3661), "1:01:01")

    def test_negativo_vira_zero(self) -> None:
        self.assertEqual(formatar_tempo(-5), "0:00")


class ProgressoTests(unittest.TestCase):
    def test_texto_com_percentual(self) -> None:
        self.assertEqual(texto_progresso(12, 117), "12 de 117 · 10%")
        self.assertEqual(texto_progresso(1, 3), "1 de 3 · 33%")
        self.assertEqual(texto_progresso(117, 117), "117 de 117 · 100%")

    def test_total_invalido_nao_divide_por_zero(self) -> None:
        self.assertEqual(texto_progresso(0, 0), "")
        self.assertEqual(fracao_progresso(0, 0), 0.0)

    def test_fracao_limitada_entre_zero_e_um(self) -> None:
        self.assertEqual(fracao_progresso(5, 10), 0.5)
        self.assertEqual(fracao_progresso(-2, 10), 0.0)
        self.assertEqual(fracao_progresso(20, 10), 1.0)


if __name__ == "__main__":
    unittest.main()
