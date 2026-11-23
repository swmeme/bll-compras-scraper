"""Testes do fluxo compartilhado (sem abrir navegador nem acessar o site)."""

from __future__ import annotations

import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path

from bll_scraper.execucao import normalizar_urls, processar_urls
from bll_scraper.models import Item, Lote, Processo
from bll_scraper.scraper import ScrapingError
from unittest import mock

URL_1 = "https://bllcompras.com/Process/ProcessView?param1=primeiro"
URL_2 = "https://bllcompras.com/Process/ProcessView?param1=segundo"


def _processo(url: str, promotor: str, edital: str) -> Processo:
    return Processo(
        url=url,
        campos={
            "PROMOTOR": promotor,
            "Nº EDITAL": edital,
            "INICIO DISPUTA": datetime(2025, 4, 24, 9, 0),
        },
        lotes=[
            Lote(
                numero="1",
                titulo="MATERIAIS",
                valor_referencia=100.0,
                itens=[Item("1", "CANETA", "Unidade", 10.0, 2.5)],
            )
        ],
        extraido_em=datetime(2025, 4, 17, 10, 0),
    )


class ScraperFalso:
    """Substitui o BLLScraper nos testes."""

    processos: dict[str, Processo] = {}
    erros: dict[str, Exception] = {}
    criados: list["ScraperFalso"] = []

    def __init__(self, timeout: int = 45, headless: bool = False, debug_dir=None) -> None:
        self.timeout = timeout
        self.headless = headless
        self.debug_dir = debug_dir
        self.fechado = False
        ScraperFalso.criados.append(self)

    def scrape(self, url: str, manter_navegador: bool = False) -> Processo:
        self.manter_navegador = manter_navegador
        if url in ScraperFalso.erros:
            raise ScraperFalso.erros[url]
        return ScraperFalso.processos[url]

    def fechar(self) -> None:
        self.fechado = True


class TestExecucao(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        # Os testes não acessam a rede: força o caminho pelo scraper falso.
        self._sem_http = mock.patch(
            "bll_scraper.execucao.extrair_http",
            side_effect=RuntimeError("sem HTTP nos testes"),
        )
        self._sem_http.start()
        self.addCleanup(self._sem_http.stop)
        ScraperFalso.processos = {
            URL_1: _processo(URL_1, "MUNICIPIO DE EXEMPLO", "PE-012/2025"),
            URL_2: _processo(URL_2, "OUTRO MUNICIPIO", "PE-099/2025"),
        }
        ScraperFalso.erros = {}
        ScraperFalso.criados = []

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_planilha_vai_para_pasta_do_processo(self) -> None:
        resultados = processar_urls([URL_1], self.base, fabrica_scraper=ScraperFalso)

        self.assertEqual(len(resultados), 1)
        self.assertIsNone(resultados[0].erro)
        arquivo = resultados[0].arquivo
        self.assertIsNotNone(arquivo)
        self.assertTrue(arquivo.exists())
        self.assertEqual(
            arquivo.parent,
            self.base / "MUNICIPIO DE EXEMPLO - PE-012 2025 - 2025-04-24",
        )
        self.assertEqual(arquivo.parent.parent, self.base)

    def test_cada_processo_tem_sua_pasta(self) -> None:
        resultados = processar_urls(
            [URL_1, URL_2], self.base, fabrica_scraper=ScraperFalso
        )

        pastas = {resultado.arquivo.parent.name for resultado in resultados}
        self.assertEqual(len(pastas), 2)
        self.assertIn("MUNICIPIO DE EXEMPLO - PE-012 2025 - 2025-04-24", pastas)
        self.assertIn("OUTRO MUNICIPIO - PE-099 2025 - 2025-04-24", pastas)

    def test_falha_em_um_processo_nao_interrompe_os_demais(self) -> None:
        ScraperFalso.erros[URL_1] = ScrapingError("página não carregou")

        resultados = processar_urls(
            [URL_1, URL_2], self.base, fabrica_scraper=ScraperFalso
        )

        self.assertEqual(len(resultados), 2)
        self.assertEqual(resultados[0].erro, "página não carregou")
        self.assertIsNone(resultados[0].arquivo)
        self.assertIsNotNone(resultados[1].arquivo)
        self.assertTrue(resultados[1].arquivo.exists())

    def test_navegador_sempre_e_fechado(self) -> None:
        ScraperFalso.erros[URL_1] = ScrapingError("falhou")

        processar_urls([URL_1, URL_2], self.base, fabrica_scraper=ScraperFalso)

        self.assertEqual(len(ScraperFalso.criados), 1)
        self.assertTrue(ScraperFalso.criados[0].fechado)

    def test_cancelamento_antes_de_comecar_nao_abre_navegador(self) -> None:
        cancelado = threading.Event()
        cancelado.set()

        resultados = processar_urls(
            [URL_1, URL_2],
            self.base,
            fabrica_scraper=ScraperFalso,
            cancelado=cancelado,
        )

        self.assertEqual(resultados, [])
        self.assertEqual(ScraperFalso.criados, [])

    def test_cancelamento_entre_processos(self) -> None:
        cancelado = threading.Event()

        def progresso(feito: int, total: int) -> None:
            cancelado.set()

        resultados = processar_urls(
            [URL_1, URL_2],
            self.base,
            fabrica_scraper=ScraperFalso,
            cancelado=cancelado,
            ao_progresso=progresso,
        )

        self.assertEqual(len(resultados), 1)
        self.assertEqual(len(ScraperFalso.criados), 1)

    def test_opcoes_chegam_ao_scraper(self) -> None:
        processar_urls(
            [URL_1],
            self.base,
            headless=True,
            timeout=90,
            debug=True,
            fabrica_scraper=ScraperFalso,
        )

        scraper = ScraperFalso.criados[0]
        self.assertTrue(scraper.headless)
        self.assertEqual(scraper.timeout, 90)
        self.assertEqual(scraper.debug_dir, self.base / "debug")

    def test_segundo_plano_e_o_padrao(self) -> None:
        processar_urls([URL_1], self.base, fabrica_scraper=ScraperFalso)

        self.assertTrue(ScraperFalso.criados[0].headless)

    def test_pode_pedir_navegador_visivel(self) -> None:
        processar_urls(
            [URL_1], self.base, headless=False, fabrica_scraper=ScraperFalso
        )

        self.assertFalse(ScraperFalso.criados[0].headless)


class TestNormalizarUrls(unittest.TestCase):
    def test_remove_vazias_comentarios_e_duplicatas(self) -> None:
        urls = [
            " https://bllcompras.com/Process/ProcessView?param1=a ",
            "",
            "# comentário",
            "https://bllcompras.com/Process/ProcessView?param1=b",
            "https://bllcompras.com/Process/ProcessView?param1=a",
            "   ",
        ]
        self.assertEqual(
            normalizar_urls(urls),
            [
                "https://bllcompras.com/Process/ProcessView?param1=a",
                "https://bllcompras.com/Process/ProcessView?param1=b",
            ],
        )


if __name__ == "__main__":
    unittest.main()
