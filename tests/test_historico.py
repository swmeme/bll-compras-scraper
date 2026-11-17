"""Testes do histórico de buscas (sem abrir navegador nem acessar o site)."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from bll_scraper.editais import Edital
from bll_scraper.historico import (
    ARQUIVO,
    carregar,
    chave_processo,
    registrar_busca,
    registrar_planilha,
)
from bll_scraper.models import Processo


def _edital(numero: str, promotor: str = "MUNICIPIO DE EXEMPLO") -> Edital:
    return Edital(
        url=f"https://bllcompras.com/Process/ProcessView?param1={numero}",
        promotor=promotor,
        numero=numero,
        disputa=datetime(2026, 11, 19, 10, 0),
    )


class HistoricoTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sem_arquivo_devolve_vazio(self) -> None:
        self.assertEqual(carregar(self.pasta), {})

    def test_primeira_busca_tudo_novo_depois_tudo_conhecido(self) -> None:
        editais = [_edital("1/2026"), _edital("2/2026")]

        novos, conhecidos = registrar_busca(self.pasta, editais)
        self.assertEqual((len(novos), len(conhecidos)), (2, 0))

        # A mesma lista em uma nova busca não é mais novidade.
        novos, conhecidos = registrar_busca(self.pasta, editais)
        self.assertEqual((len(novos), len(conhecidos)), (0, 2))

        # Um processo que apareceu depois é o único marcado como novo.
        novos, conhecidos = registrar_busca(
            self.pasta, [*editais, _edital("3/2026")]
        )
        self.assertEqual([edital.numero for edital in novos], ["3/2026"])
        self.assertEqual(len(conhecidos), 2)

        self.assertTrue((self.pasta / ARQUIVO).is_file())

    def test_mesmo_processo_com_link_novo_continua_conhecido(self) -> None:
        registrar_busca(self.pasta, [_edital("1/2026")])
        # O token do link muda a cada consulta; promotor + número não.
        outro_link = Edital(
            url="https://bllcompras.com/Process/ProcessView?param1=token-novo",
            promotor="MUNICIPIO DE EXEMPLO",
            numero="1/2026",
        )

        novos, conhecidos = registrar_busca(self.pasta, [outro_link])

        self.assertEqual(novos, [])
        self.assertEqual(len(conhecidos), 1)

    def test_chave_ignora_acentos_e_caixa(self) -> None:
        self.assertEqual(
            chave_processo("MUNICÍPIO DE SÃO JOSÉ", "PE-01/2026"),
            chave_processo("municipio de sao jose", "pe-01/2026"),
        )

    def test_registrar_planilha_devolve_caminho_antigo(self) -> None:
        processo = Processo(
            url="https://bllcompras.com/Process/ProcessView?param1=x",
            campos={"PROMOTOR": "MUNICIPIO DE EXEMPLO", "Nº EDITAL": "1/2026"},
        )
        antigo = self.pasta / "OLD" / "Licitacao.xlsx"
        atual = self.pasta / "NEW" / "Licitacao.xlsx"

        self.assertIsNone(registrar_planilha(self.pasta, processo, antigo))
        self.assertEqual(
            registrar_planilha(self.pasta, processo, atual), antigo.resolve()
        )
        self.assertIsNone(registrar_planilha(self.pasta, processo, atual))

    def test_arquivo_invalido_nao_quebra(self) -> None:
        (self.pasta / ARQUIVO).write_text("{isso não é json", encoding="utf-8")
        self.assertEqual(carregar(self.pasta), {})


if __name__ == "__main__":
    unittest.main()
