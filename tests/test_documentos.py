"""Testes da geração da proposta e das declarações."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from docx import Document

from bll_scraper.documentos import gerar_documentos
from bll_scraper.empresa import Empresa
from bll_scraper.models import Item, Lote, Processo


def _processo() -> Processo:
    return Processo(
        url="https://bllcompras.com/Process/ProcessView?param1=teste",
        campos={
            "PROMOTOR": "MUNICÍPIO DE EXEMPLO",
            "Nº EDITAL": "PE-010/2026",
            "Nº PROC. ADM.": "2026.01.0001",
            "OBJETO": "Aquisição de materiais de escritório",
            "INICIO DISPUTA": datetime(2026, 12, 1, 9, 0),
        },
        lotes=[
            Lote(
                numero="1",
                titulo="MATERIAIS",
                itens=[Item("1", "CANETA ESFEROGRÁFICA", "Unidade", 10.0, 2.5)],
            ),
            Lote(
                numero="2",
                titulo="MÓVEIS",
                itens=[Item("1", "CADEIRA GIRATÓRIA", "Unidade", 2.0, 250.0)],
            ),
        ],
        extraido_em=datetime(2026, 11, 23, 15, 0),
    )


def _textos(caminho: Path) -> list[str]:
    doc = Document(caminho)
    textos = [par.text for par in doc.paragraphs]
    for tabela in doc.tables:
        for linha in tabela.rows:
            for celula in linha.cells:
                textos.append(celula.text)
    return textos


class TestDocumentos(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)
        self.empresa = Empresa()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _gerar(self, processo: Processo | None = None):
        processo = processo or _processo()
        lote = processo.lotes[0]
        valores = {(lote.numero, "1"): (2.5, "BIC")}
        return processo, gerar_documentos(
            processo,
            [lote],
            valores,
            self.empresa,
            self.pasta,
            validade_dias=60,
            data=datetime(2026, 11, 23),
        )

    def test_gera_arquivos_sem_placeholders(self) -> None:
        _, (proposta, declaracoes) = self._gerar()

        self.assertTrue(proposta.exists())
        self.assertTrue(declaracoes.exists())
        self.assertEqual(proposta.suffix, ".docx")

        for caminho in (proposta, declaracoes):
            for texto in _textos(caminho):
                self.assertNotIn("{{", texto, f"placeholder sobrando em {caminho.name}")

    def test_proposta_so_com_os_lotes_escolhidos(self) -> None:
        _, (proposta, _) = self._gerar()
        textos = "\n".join(_textos(proposta))

        self.assertIn("CANETA ESFEROGRÁFICA", textos)
        self.assertNotIn("CADEIRA GIRATÓRIA", textos)
        self.assertIn("MUNICÍPIO DE EXEMPLO", textos)
        self.assertIn("PE-010/2026", textos)
        self.assertIn("2026.01.0001", textos)

    def test_valor_total_e_extenso(self) -> None:
        _, (proposta, _) = self._gerar()
        textos = "\n".join(_textos(proposta))

        self.assertIn("R$ 25,00", textos)
        self.assertIn("vinte e cinco reais", textos)

    def test_declaracoes_com_dados_da_licitacao(self) -> None:
        _, (_, declaracoes) = self._gerar()
        textos = "\n".join(_textos(declaracoes))

        self.assertIn("MUNICÍPIO DE EXEMPLO", textos)
        self.assertIn("CAEC", textos)
        self.assertIn("DECLARA", textos)

    def test_processo_administrativo_usa_edital_quando_falta(self) -> None:
        processo = _processo()
        processo.campos["Nº PROC. ADM."] = ""
        lote = processo.lotes[0]
        _, declaracoes = gerar_documentos(
            processo,
            [lote],
            {(lote.numero, "1"): (2.5, "")},
            self.empresa,
            self.pasta,
            data=datetime(2026, 11, 23),
        )
        textos = "\n".join(_textos(declaracoes))
        self.assertIn("PROCESSO ADMINISTRATIVO Nº PE-010/2026", textos)

    def test_exige_valor_para_todos_os_itens(self) -> None:
        processo = _processo()
        with self.assertRaises(ValueError):
            gerar_documentos(
                processo, [processo.lotes[0]], {}, self.empresa, self.pasta
            )


if __name__ == "__main__":
    unittest.main()
