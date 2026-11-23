"""Fluxo completo de extração, compartilhado pela linha de comando e pela interface.

Manter esse fluxo em um só lugar evita que a CLI e a interface gráfica
divirjam com o tempo (por exemplo, uma criando o log e a outra não).
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Callable, Iterable

from .excel import salvar_excel
from .historico import registrar_planilha
from .http_extracao import extrair as extrair_http
from .models import Processo, ResultadoExecucao
from .nomes import pasta_do_processo, pasta_saida_padrao
from .processos import salvar as salvar_processo
from .scraper import BLLScraper, ScrapingError

logger = logging.getLogger("bll_scraper")

FabricaScraper = Callable[..., BLLScraper]
AoProgresso = Callable[[int, int], None]


def normalizar_urls(urls: Iterable[str]) -> list[str]:
    """Apara os links, ignora linhas vazias/comentadas e remove duplicatas."""
    vistos: set[str] = set()
    unicas: list[str] = []

    for bruto in urls:
        url = (bruto or "").strip()
        if not url or url.startswith("#") or url in vistos:
            continue
        vistos.add(url)
        unicas.append(url)

    return unicas


def ler_urls_de_arquivo(caminho: str | Path) -> list[str]:
    """Lê um .txt com um link por linha (# inicia comentário)."""
    arquivo = Path(caminho)
    if not arquivo.is_file():
        raise FileNotFoundError(f"Arquivo de URLs não encontrado: {arquivo}")
    return normalizar_urls(arquivo.read_text(encoding="utf-8").splitlines())


def abrir_arquivo(caminho: str | Path) -> None:
    """Abre um arquivo ou pasta no programa padrão do sistema."""
    caminho_texto = str(caminho)
    if hasattr(os, "startfile"):  # Windows
        os.startfile(caminho_texto)  # type: ignore[attr-defined]
        return

    import webbrowser

    webbrowser.open(Path(caminho_texto).resolve().as_uri())


def processar_urls(
    urls: Iterable[str],
    pasta_saida: str | Path | None = None,
    *,
    headless: bool = True,
    timeout: int = 45,
    debug: bool = False,
    usar_http: bool = True,
    cancelado: threading.Event | None = None,
    fabrica_scraper: FabricaScraper = BLLScraper,
    ao_progresso: AoProgresso | None = None,
) -> list[ResultadoExecucao]:
    """Extrai cada URL e gera a planilha correspondente.

    A ``pasta_saida`` é a pasta-base (padrão: ``saida`` ao lado do programa).
    Para cada processo é criada uma subpasta ``MUNICÍPIO - Nº - data``. Se o
    processo já tinha planilha, ela é substituída (o histórico guarda o caminho
    antigo para apagar a versão repetida quando a pasta muda de data).

    Um erro em um processo não interrompe os demais. O parâmetro ``cancelado``
    permite interromper o lote de URLs **entre** um processo e outro; a URL em
    andamento é sempre concluída para não deixar o Chrome órfão.
    """
    lista = normalizar_urls(urls)
    base = Path(pasta_saida) if pasta_saida else pasta_saida_padrao()
    base.mkdir(parents=True, exist_ok=True)
    pasta_debug = base / "debug" if debug else None

    logger.info(
        "Modo de execução: %s",
        "segundo plano (Chrome invisível)" if headless else "navegador visível",
    )

    resultados: list[ResultadoExecucao] = []
    total = len(lista)
    scraper = None

    try:
        for indice, url in enumerate(lista, start=1):
            if cancelado is not None and cancelado.is_set():
                logger.info("Extração interrompida pelo usuário.")
                break

            logger.info("")
            logger.info("[%d/%d] %s", indice, total, url)
            resultado = ResultadoExecucao(url=url)
            try:
                processo = None
                if usar_http:
                    try:
                        processo = extrair_http(url, timeout)
                        logger.info("Dados obtidos por HTTP (sem navegador).")
                    except Exception:  # noqa: BLE001
                        logger.debug(
                            "Extração por HTTP falhou; usando o navegador.",
                            exc_info=True,
                        )

                if processo is None:
                    if scraper is None:
                        scraper = fabrica_scraper(
                            timeout=timeout,
                            headless=headless,
                            debug_dir=pasta_debug,
                        )
                    processo = scraper.scrape(url, manter_navegador=True)
                if not processo.lotes:
                    logger.warning(
                        "Nenhum lote foi extraído; a planilha será gerada mesmo assim."
                    )
                elif processo.total_itens == 0:
                    logger.warning(
                        "Nenhum item foi extraído dos lotes; confira o resultado."
                    )

                caminho = salvar_excel(processo, pasta_do_processo(processo, base))
                logger.info("Planilha salva: %s", caminho.resolve())
                try:
                    salvar_processo(processo, caminho.parent)
                except OSError:
                    logger.warning(
                        "Não foi possível salvar os dados do processo em JSON.",
                        exc_info=True,
                    )
                resultado.processo = processo
                resultado.arquivo = caminho
                _apagar_planilha_antiga(base, processo, caminho)
            except PermissionError:
                resultado.erro = (
                    "A planilha está aberta no Excel. Feche o arquivo e tente de novo."
                )
                logger.error("%s (%s)", resultado.erro, url)
            except ScrapingError as exc:
                resultado.erro = str(exc)
                logger.error("Falha ao extrair: %s", exc)
            except Exception as exc:  # noqa: BLE001
                resultado.erro = f"Erro inesperado: {exc}"
                logger.error("Erro inesperado: %s", exc, exc_info=debug)

            resultados.append(resultado)

            if ao_progresso is not None:
                try:
                    ao_progresso(indice, total)
                except Exception:  # noqa: BLE001
                    logger.debug("Falha no callback de progresso.", exc_info=True)
    finally:
        if scraper is not None:
            try:
                scraper.fechar()
            except Exception:  # noqa: BLE001
                logger.debug("Falha ao fechar o navegador.", exc_info=True)

    return resultados


def _apagar_planilha_antiga(
    base: Path, processo: Processo, caminho: Path
) -> None:
    """Remove a planilha anterior do processo quando a pasta de saída mudou.

    O histórico guarda o último arquivo gerado; se a data da disputa mudou, a
    subpasta do processo muda de nome e a versão antiga ficaria repetida.
    """
    try:
        antigo = registrar_planilha(base, processo, caminho)
        if antigo is None or antigo == caminho or not antigo.is_file():
            return
        # Só apaga planilhas geradas pelo programa, dentro da pasta de saída:
        # o histórico é um JSON e não deve servir para apagar outros arquivos.
        if base.resolve() not in antigo.parents or not antigo.name.startswith("Licitacao_"):
            return
        antigo.unlink()
        logger.info("Planilha antiga removida: %s", antigo)
        antigo.parent.rmdir()  # só remove a pasta do processo se ficou vazia
    except OSError:
        logger.debug("Não foi possível remover a planilha antiga.", exc_info=True)
