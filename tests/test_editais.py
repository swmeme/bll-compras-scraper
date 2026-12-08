"""Testes da busca de editais (sem abrir navegador nem acessar o site)."""

from __future__ import annotations

import unittest
from datetime import datetime

from bll_scraper.editais import (
    Edital,
    combinacoes,
    juntar_editais,
    parse_editais,
)
from bll_scraper.opcoes import ATIVIDADES, ESTADOS, id_atividade, id_estado

HTML_DOIS_EDITAIS = """
<tr>
  <td><a href="/Process/ProcessView?param1=abc" target="_blank">info</a></td>
  <td>MUNICIPIO DE BARBALHA</td>
  <td>2026.10.16.1</td>
  <td>PREG&#195;O ELETR&#212;NICO</td>
  <td>Contrata&#231;&#227;o de materiais de consumo</td>
  <td>9</td>
  <td>19/11/2026 10:00</td>
</tr>
<tr>
  <td><a href="https://bllcompras.com/Process/ProcessView?param1=def">info</a></td>
  <td>SERVICO AUTONOMO DE AGUA E ESGOTO</td>
  <td>03080001.2026PE</td>
  <td>DISPENSA</td>
  <td>M&#243;veis e eletrodom&#233;sticos</td>
  <td>4</td>
  <td>24/11/2026 08:30</td>
</tr>
"""


class ParseEditaisTests(unittest.TestCase):
    def test_le_as_linhas_da_busca(self) -> None:
        editais = parse_editais(HTML_DOIS_EDITAIS)

        self.assertEqual(len(editais), 2)
        primeiro = editais[0]
        self.assertEqual(primeiro.promotor, "MUNICIPIO DE BARBALHA")
        self.assertEqual(primeiro.numero, "2026.10.16.1")
        self.assertEqual(primeiro.modalidade, "PREGÃO ELETRÔNICO")
        self.assertEqual(primeiro.objeto, "Contratação de materiais de consumo")
        self.assertEqual(primeiro.lotes, 9)
        self.assertEqual(primeiro.disputa, datetime(2026, 11, 19, 10, 0))
        self.assertEqual(primeiro.disputa_texto, "19/11/2026 10:00")

        # Link relativo vira absoluto; link absoluto é mantido.
        self.assertEqual(
            primeiro.url, "https://bllcompras.com/Process/ProcessView?param1=abc"
        )
        self.assertEqual(editais[1].url, "https://bllcompras.com/Process/ProcessView?param1=def")

    def test_html_vazio_ou_invalido(self) -> None:
        self.assertEqual(parse_editais(""), [])
        self.assertEqual(parse_editais("   "), [])
        self.assertEqual(parse_editais("<tr><td>sem link</td></tr>"), [])

    def test_data_invalida_nao_quebra(self) -> None:
        html = """
        <tr>
          <td><a href="/Process/ProcessView?param1=x">i</a></td>
          <td>PREFEITURA</td><td>1/2026</td><td>PREGAO</td>
          <td>Objeto</td><td>2</td><td>sem data</td>
        </tr>
        """
        edital = parse_editais(html)[0]

        self.assertIsNone(edital.disputa)
        self.assertEqual(edital.disputa_texto, "")
        self.assertEqual(edital.lotes, 2)

    def test_fim_das_propostas_formatado(self) -> None:
        edital = Edital(
            url="https://bllcompras.com/Process/ProcessView?param1=x",
            fim_propostas=datetime(2026, 11, 24, 7, 0),
        )

        self.assertEqual(edital.fim_propostas_texto, "24/11/2026 07:00")
        self.assertEqual(Edital(url="https://x").fim_propostas_texto, "")


class JuntarEditaisTests(unittest.TestCase):
    def test_remove_repetidos_e_ordena_por_disputa(self) -> None:
        # O mesmo processo aparece em atividades diferentes com URLs distintas.
        repetido = Edital(
            url="https://bllcompras.com/Process/ProcessView?param1=outro-token",
            promotor="MUNICIPIO DE BARBALHA",
            numero="2026.10.16.1",
            disputa=datetime(2026, 11, 19, 10, 0),
        )
        tarde = Edital(
            url="https://bllcompras.com/Process/ProcessView?param1=c",
            promotor="PREFEITURA B",
            numero="2/2026",
            disputa=datetime(2026, 11, 20, 8, 0),
        )
        cedo = Edital(
            url="https://bllcompras.com/Process/ProcessView?param1=b",
            promotor="PREFEITURA C",
            numero="3/2026",
            disputa=datetime(2026, 11, 18, 8, 0),
        )

        resultado = juntar_editais([tarde, repetido, cedo])

        self.assertEqual(len(resultado), 3)
        self.assertEqual(
            [edital.promotor for edital in resultado],
            ["PREFEITURA C", "MUNICIPIO DE BARBALHA", "PREFEITURA B"],
        )

    def test_sem_numero_nao_junta_processos_diferentes(self) -> None:
        editais = [
            Edital(url="https://bllcompras.com/Process/ProcessView?param1=1", promotor="A"),
            Edital(url="https://bllcompras.com/Process/ProcessView?param1=2", promotor="A"),
        ]

        self.assertEqual(len(juntar_editais(editais)), 2)


class OpcoesTests(unittest.TestCase):
    def test_atividade_por_nome_ou_id(self) -> None:
        self.assertEqual(id_atividade("45"), "45")
        self.assertEqual(id_atividade("MOBILIÁRIO EM GERAL"), "45")
        self.assertEqual(id_atividade("mobiliario em geral"), "45")
        self.assertIsNone(id_atividade(""))
        self.assertIsNone(id_atividade(None))

    def test_estado_por_sigla_ou_id(self) -> None:
        self.assertEqual(id_estado("CE"), "6")
        self.assertEqual(id_estado("ce"), "6")
        self.assertEqual(id_estado("6"), "6")
        self.assertIsNone(id_estado(None))

    def test_valor_desconhecido(self) -> None:
        with self.assertRaises(ValueError):
            id_atividade("ATIVIDADE QUE NÃO EXISTE")
        with self.assertRaises(ValueError):
            id_estado("ZZ")

    def test_listas_batem_com_o_site(self) -> None:
        self.assertEqual(len(ATIVIDADES), 253)
        self.assertEqual(set(ATIVIDADES), {str(i) for i in range(1, 254)})
        self.assertEqual(len(ESTADOS), 27)
        self.assertEqual(set(ESTADOS.values()), {str(i) for i in range(1, 28)})


class CombinacoesTests(unittest.TestCase):
    def test_produto_cartesiano(self) -> None:
        self.assertEqual(
            combinacoes(["1", "2"], ["5", "6"]),
            [("1", "5"), ("1", "6"), ("2", "5"), ("2", "6")],
        )
        self.assertEqual(combinacoes([], ["5"]), [])


if __name__ == "__main__":
    unittest.main()
