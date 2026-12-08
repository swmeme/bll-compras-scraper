"""Testes da nomeação de pastas/arquivos a partir do processo."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
import sys

from bll_scraper import nomes
from bll_scraper.models import Processo
from bll_scraper.nomes import (
    limpar_nome,
    nome_pasta_processo,
    pasta_do_processo,
    pasta_do_programa,
    pasta_saida_padrao,
)


def _processo(**campos) -> Processo:
    dados = {
        "PROMOTOR": "MUNICIPIO DE EXEMPLO",
        "Nº EDITAL": "PE-012/2025",
        "Nº PROC. ADM.": "PL-1902001",
        "INICIO DISPUTA": datetime(2025, 4, 24, 9, 0),
        "FIM REC. PROPOSTA": datetime(2025, 4, 24, 8, 0),
    }
    dados.update(campos)
    return Processo(
        url="https://bllcompras.com/Process/ProcessView?param1=teste",
        campos=dados,
        extraido_em=datetime(2025, 4, 17, 15, 57),
    )


class TestNomes(unittest.TestCase):
    def test_nome_com_municipio_numero_e_data_da_disputa(self) -> None:
        self.assertEqual(
            nome_pasta_processo(_processo()),
            "MUNICIPIO DE EXEMPLO - PE-012 2025 - 2025-04-24",
        )

    def test_usa_inicio_disputa_mesmo_com_fim_de_propostas_diferente(self) -> None:
        processo = _processo(**{"INICIO DISPUTA": datetime(2025, 5, 2, 10, 30)})
        self.assertTrue(nome_pasta_processo(processo).endswith("2025-05-02"))

    def test_sem_inicio_disputa_usa_fim_das_propostas(self) -> None:
        processo = _processo(**{"INICIO DISPUTA": ""})
        self.assertTrue(nome_pasta_processo(processo).endswith("2025-04-24"))

    def test_sem_datas_usa_data_da_extracao(self) -> None:
        processo = _processo(**{"INICIO DISPUTA": "", "FIM REC. PROPOSTA": ""})
        self.assertTrue(nome_pasta_processo(processo).endswith("2025-04-17"))

    def test_sem_edital_usa_numero_do_processo_administrativo(self) -> None:
        processo = _processo(**{"Nº EDITAL": ""})
        self.assertEqual(
            nome_pasta_processo(processo),
            "MUNICIPIO DE EXEMPLO - PL-1902001 - 2025-04-24",
        )

    def test_remove_caracteres_invalidos_do_windows(self) -> None:
        processo = _processo(**{"PROMOTOR": 'PREFEITURA: "X"/Y'})
        nome = nome_pasta_processo(processo)
        for caractere in '\\/:*?"<>|':
            self.assertNotIn(caractere, nome)

    def test_limpar_nome_com_texto_vazio(self) -> None:
        self.assertEqual(limpar_nome("   "), "SEM_NOME")
        self.assertEqual(limpar_nome(None, padrao="OUTRO"), "OUTRO")

    def test_pasta_saida_padrao_fica_junto_do_programa(self) -> None:
        self.assertEqual(pasta_saida_padrao(), pasta_do_programa() / "saida")
        self.assertEqual(pasta_saida_padrao().name, "saida")
        self.assertEqual(pasta_do_programa(), Path(__file__).resolve().parent.parent)

    def test_pasta_saida_padrao_quando_instalado(self) -> None:
        original = getattr(sys, "frozen", None)
        sys.frozen = True  # type: ignore[attr-defined]
        try:
            esperado = (nomes._pasta_documentos() or Path.home()) / "BLL Compras"
            self.assertEqual(pasta_saida_padrao(), esperado)
        finally:
            if original is None:
                del sys.frozen  # type: ignore[attr-defined]
            else:
                sys.frozen = original  # type: ignore[attr-defined]


class TestPastaDoProcesso(unittest.TestCase):
    def test_reaproveita_pasta_quando_a_data_muda(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            antigo = _processo(**{"INICIO DISPUTA": datetime(2025, 4, 24)})
            novo = _processo(**{"INICIO DISPUTA": datetime(2025, 5, 2)})
            existente = base / nome_pasta_processo(antigo)
            existente.mkdir()

            self.assertEqual(pasta_do_processo(novo, base), existente)

    def test_reaproveita_sem_diferenciar_maiusculas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processo = _processo()
            existente = base / nome_pasta_processo(processo).lower()
            existente.mkdir()

            self.assertEqual(pasta_do_processo(processo, base), existente)

    def test_sem_pasta_existente_cria_com_a_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processo = _processo()

            self.assertEqual(
                pasta_do_processo(processo, base),
                base / nome_pasta_processo(processo),
            )

    def test_sem_numero_nao_reaproveita_pasta_de_outro_processo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sem_numero = _processo(**{"Nº EDITAL": "", "Nº PROC. ADM.": ""})
            outra = base / "MUNICIPIO DE EXEMPLO - SEM_NUMERO - 2025-01-01"
            outra.mkdir()

            esperado = base / nome_pasta_processo(sem_numero)
            self.assertEqual(pasta_do_processo(sem_numero, base), esperado)
            self.assertNotEqual(esperado, outra)

    def test_duplicadas_escolhe_a_mais_recente(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            processo = _processo(**{"INICIO DISPUTA": datetime(2025, 6, 1)})
            antiga = base / "MUNICIPIO DE EXEMPLO - PE-012 2025 - 2025-04-01"
            recente = base / "MUNICIPIO DE EXEMPLO - PE-012 2025 - 2025-05-01"
            antiga.mkdir()
            recente.mkdir()

            self.assertEqual(pasta_do_processo(processo, base), recente)


if __name__ == "__main__":
    unittest.main()
