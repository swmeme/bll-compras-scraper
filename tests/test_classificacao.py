"""Testes da classificação de objetos/itens por categoria."""

from __future__ import annotations

import unittest

from bll_scraper.classificacao import (
    classificar_texto,
    normalizar,
    resumir_textos,
    resumo_rapido,
)


class NormalizacaoTests(unittest.TestCase):
    def test_remove_acentos_e_pontuacao(self) -> None:
        self.assertEqual(normalizar("MÓVEIS, utensílios/cozinha!"), "moveis utensilios cozinha")


class ClassificacaoTests(unittest.TestCase):
    def test_objeto_com_informatica_e_moveis(self) -> None:
        grupos = classificar_texto(
            "Aquisição de computadores, impressoras, mesas e cadeiras"
        )

        self.assertIn("Informática", grupos)
        self.assertIn("Mobiliário", grupos)

    def test_utensilios_de_cozinha(self) -> None:
        self.assertIn(
            "Cozinha e utensílios",
            classificar_texto("Panelas, talheres, pratos e copos para a cozinha"),
        )

    def test_generos_alimenticios(self) -> None:
        self.assertIn(
            "Alimentação",
            classificar_texto("Gêneros alimentícios para merenda escolar"),
        )

    def test_texto_sem_termos_conhecidos(self) -> None:
        self.assertEqual(classificar_texto("Objeto não especificado"), [])
        self.assertEqual(resumo_rapido(""), "Sem categoria")

    def test_resumo_rapido_limita_categorias(self) -> None:
        resumo = resumo_rapido(
            "Computadores, mesas, panelas e materiais de limpeza", limite=2
        )
        self.assertEqual(len(resumo.split(" · ")), 2)


class ResumirTextosTests(unittest.TestCase):
    def test_conta_itens_por_grupo(self) -> None:
        itens = [
            "Notebook 15 polegadas",
            "Monitor 24 polegadas",
            "Cadeira giratória",
            "Detergente neutro",
        ]

        resumo = dict(resumir_textos(itens))

        self.assertEqual(resumo["Informática"], 2)
        self.assertEqual(resumo["Mobiliário"], 1)
        self.assertEqual(resumo["Limpeza e higiene"], 1)
        self.assertEqual(resumo.get("Saúde", 0), 0)

    def test_ordem_decrescente(self) -> None:
        resumo = resumir_textos(["computador", "computador", "mesa"])
        self.assertEqual(resumo[0], ("Informática", 2))


if __name__ == "__main__":
    unittest.main()
