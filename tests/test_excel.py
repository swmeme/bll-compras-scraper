"""Testes da geração da planilha Excel."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from bll_scraper.excel import salvar_excel
from bll_scraper.models import Item, Lote, Processo


def _processo_exemplo() -> Processo:
    return Processo(
        url="https://bllcompras.com/Process/ProcessView?param1=teste",
        campos={
            "PROMOTOR": "MUNICIPIO DE EXEMPLO",
            "Nº EDITAL": "PE-012/2025",
            "Nº PROC. ADM.": "PL-1902001",
            "FASE": "RECEPÇÃO DE PROPOSTAS",
            "FIM REC. PROPOSTA": datetime(2025, 4, 24, 8, 0),
            "INICIO DISPUTA": datetime(2025, 4, 24, 9, 0),
            "TIPO DE LANCE": "MENOR LANCE",
            "MODO DE DISPUTA": "ABERTO E FECHADO",
            "OBJETO": "Compra de materiais diversos",
            "FONE PROMOTOR": 8835310295,
            "E-MAIL PROMOTOR": "licitacao@exemplo.com",
            "LINK": "https://bllcompras.com/Process/ProcessView?param1=teste",
        },
        lotes=[
            Lote(
                numero="1",
                titulo="MATERIAIS DE ESCRITÓRIO",
                quantidade=1.0,
                valor_referencia=1000.0,
                itens=[
                    Item("1", "BLOCO ADESIVO", "Pacote", 88.0, 8.40),
                    Item("2", "CANETA ESFEROGRÁFICA", "Unidade", 10.0, 2.50),
                ],
            ),
            Lote(
                numero="2",
                titulo="EQUIPAMENTOS",
                valor_referencia=5000.0,
                itens=[Item("3", "CADEIRA", "Unidade", 2.0, 250.0)],
            ),
        ],
        extraido_em=datetime(2025, 4, 17, 15, 57),
    )


class TestExcel(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_arquivo_e_abas(self) -> None:
        processo = _processo_exemplo()
        caminho = salvar_excel(processo, self.pasta)

        self.assertTrue(caminho.exists())
        self.assertTrue(caminho.name.startswith("Licitacao_MUNICIPIO DE EXEMPLO_PE-012 2025"))

        wb = load_workbook(caminho)
        self.assertEqual(wb.sheetnames, ["Licitação", "Itens (dados)", "Lotes"])

    def test_informacoes_e_itens(self) -> None:
        processo = _processo_exemplo()
        caminho = salvar_excel(processo, self.pasta)
        wb = load_workbook(caminho)
        ws = wb["Licitação"]

        self.assertEqual(ws["A1"].value, "PROMOTOR")
        self.assertEqual(ws["L1"].value, "LINK")
        self.assertEqual(ws["A2"].value, "MUNICIPIO DE EXEMPLO")
        self.assertEqual(ws["B2"].value, "PE-012/2025")
        self.assertEqual(ws["E2"].value, datetime(2025, 4, 24, 8, 0))

        self.assertEqual([ws.cell(row=4, column=c).value for c in range(1, 9)], [
            "LOTE", "ITEM", "DESCRIÇÃO", "UND", "QTD", "MARCA", "VALOR", "TOTAL",
        ])
        self.assertEqual(ws["A5"].value, "1")
        self.assertEqual(ws["B5"].value, 1)
        self.assertEqual(ws["C5"].value, "BLOCO ADESIVO")
        self.assertEqual(ws["D5"].value, "Pacote")
        self.assertEqual(ws["E5"].value, 88)
        self.assertEqual(ws["G5"].value, 8.4)
        self.assertEqual(ws["H5"].value, "=G5*E5")

        # Lote 1 mesclado nas duas linhas.
        self.assertIn("A5:A6", {str(r) for r in ws.merged_cells.ranges})
        self.assertEqual(ws["A7"].value, "2")

        # Linha de total após o último item (itens nas linhas 5, 6 e 7).
        self.assertEqual(ws["A8"].value, "VALOR TOTAL:")
        self.assertEqual(ws["G8"].value, "=SUM(H5:H7)")
        self.assertIn("A8:F8", {str(r) for r in ws.merged_cells.ranges})
        self.assertIn("G8:H8", {str(r) for r in ws.merged_cells.ranges})

    def test_aba_dados_plana(self) -> None:
        processo = _processo_exemplo()
        caminho = salvar_excel(processo, self.pasta)
        ws = load_workbook(caminho)["Itens (dados)"]

        self.assertEqual(ws["A1"].value, "LOTE")
        self.assertEqual(ws["D1"].value, "DESCRIÇÃO")
        self.assertEqual(ws.max_row, 4)
        self.assertEqual(ws["A2"].value, "1")
        self.assertEqual(ws["A4"].value, "2")
        self.assertEqual(ws["H2"].value, 739.2)
        self.assertEqual(ws.auto_filter.ref, "A1:H4")

    def test_aba_lotes(self) -> None:
        processo = _processo_exemplo()
        caminho = salvar_excel(processo, self.pasta)
        ws = load_workbook(caminho)["Lotes"]

        self.assertEqual(ws["A1"].value, "Nº")
        self.assertEqual(ws["B2"].value, "MATERIAIS DE ESCRITÓRIO")
        self.assertEqual(ws["L2"].value, 2)
        self.assertEqual(ws["L3"].value, 1)

    def test_substitui_planilha_do_mesmo_processo(self) -> None:
        processo = _processo_exemplo()
        primeiro = salvar_excel(processo, self.pasta)

        # Uma sobra de uma execução antiga (mesmo processo) não deve ficar.
        repetida = self.pasta / "Licitacao_MUNICIPIO DE EXEMPLO_PE-012 2025_2.xlsx"
        repetida.write_bytes(b"antiga")

        segundo = salvar_excel(processo, self.pasta)

        self.assertEqual(primeiro, segundo)
        self.assertFalse(repetida.exists())
        self.assertEqual(len(list(self.pasta.glob("Licitacao_*.xlsx"))), 1)

    def test_descricao_dos_itens_quebra_linha(self) -> None:
        processo = _processo_exemplo()
        caminho = salvar_excel(processo, self.pasta)

        licitacao = load_workbook(caminho)["Licitação"]
        dados = load_workbook(caminho)["Itens (dados)"]

        # Descrição do item (C5) e da aba de dados (D2) com texto quebrado.
        self.assertTrue(licitacao["C5"].alignment.wrap_text)
        self.assertTrue(dados["D2"].alignment.wrap_text)
        # A coluna é larga o bastante para o texto não ficar espremido.
        self.assertGreaterEqual(licitacao.column_dimensions["C"].width, 40)

    def test_texto_do_site_nao_vira_formula(self) -> None:
        processo = _processo_exemplo()
        processo.campos["PROMOTOR"] = '=HYPERLINK("http://exemplo", "clique")'
        processo.campos["OBJETO"] = "=1+1"
        processo.lotes[0].itens[0].descricao = "=2+2"

        caminho = salvar_excel(processo, self.pasta)
        licitacao = load_workbook(caminho)["Licitação"]

        self.assertEqual(licitacao["A2"].data_type, "s")
        self.assertEqual(
            licitacao["A2"].value, '=HYPERLINK("http://exemplo", "clique")'
        )
        self.assertEqual(licitacao["I2"].value, "=1+1")
        self.assertEqual(licitacao["C5"].data_type, "s")
        self.assertEqual(licitacao["C5"].value, "=2+2")
        # As fórmulas do próprio programa continuam sendo fórmulas.
        self.assertEqual(licitacao["H5"].data_type, "f")


if __name__ == "__main__":
    unittest.main()
