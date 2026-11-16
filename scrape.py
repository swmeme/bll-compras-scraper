#!/usr/bin/env python
"""Ponto de entrada do extrator de licitações da BLL Compras.

Exemplos:
    python scrape.py
    python scrape.py "https://bllcompras.com/Process/ProcessView?param1=..."
    python scrape.py "URL1" "URL2" --output-dir saida --abrir
    python scrape.py --urls-file links.txt --headless
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from bll_scraper import BLLScraper, ScrapingError, salvar_excel

logger = logging.getLogger("bll_scraper")


def _configurar_saida_console() -> None:
    """Evita erro de codificação no console do Windows com acentos."""
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            try:
                fluxo.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _configurar_log(pasta_saida: Path, debug: bool) -> Path:
    pasta_saida.mkdir(parents=True, exist_ok=True)
    arquivo_log = pasta_saida / "bll_scraper.log"

    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(arquivo_log, encoding="utf-8"),
    ]
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
        force=True,
    )
    # O Selenium Manager é muito verboso em DEBUG.
    logging.getLogger("selenium").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return arquivo_log


def _ler_urls(args: argparse.Namespace) -> list[str]:
    urls = [url.strip() for url in args.urls if url.strip()]

    if args.urls_file:
        arquivo = Path(args.urls_file)
        if not arquivo.is_file():
            raise SystemExit(f"Arquivo de URLs não encontrado: {arquivo}")
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#"):
                urls.append(linha)

    if not urls:
        try:
            digitada = input("Insira o link da licitação BLL: ").strip()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("Nenhuma URL informada.")
        if digitada:
            urls.append(digitada)

    # Remove duplicatas mantendo a ordem.
    vistos: set[str] = set()
    unicas: list[str] = []
    for url in urls:
        if url not in vistos:
            vistos.add(url)
            unicas.append(url)
    return unicas


def _criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extrai dados de licitações da BLL Compras para uma planilha Excel.",
    )
    parser.add_argument(
        "urls",
        nargs="*",
        help="Uma ou mais URLs de processo (Process/ProcessView).",
    )
    parser.add_argument(
        "--urls-file",
        metavar="ARQUIVO",
        help="Arquivo .txt com uma URL por linha (# inicia comentário).",
    )
    parser.add_argument(
        "--output-dir",
        default="saida",
        metavar="PASTA",
        help="Pasta onde as planilhas serão salvas (padrão: saida).",
    )
    parser.add_argument(
        "--abrir",
        action="store_true",
        help="Abre a planilha no programa padrão ao terminar.",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Executa o Chrome sem interface visível.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=45,
        metavar="SEGUNDOS",
        help="Tempo máximo de espera por cada etapa (padrão: 45).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Salva os HTMLs recebidos e mostra logs detalhados.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configurar_saida_console()
    args = _criar_parser().parse_args(argv)

    pasta_saida = Path(args.output_dir)
    arquivo_log = _configurar_log(pasta_saida, args.debug)
    urls = _ler_urls(args)

    if not urls:
        logger.error("Nenhuma URL para processar.")
        return 1

    pasta_debug = pasta_saida / "debug" if args.debug else None
    if pasta_debug:
        pasta_debug.mkdir(parents=True, exist_ok=True)

    logger.info("=" * 70)
    logger.info("BLL Compras - extrator de licitações")
    logger.info("%d processo(s) para extrair", len(urls))
    logger.info("Pasta de saída: %s", pasta_saida.resolve())
    logger.info("Log: %s", arquivo_log.resolve())
    logger.info("=" * 70)

    sucessos = 0
    falhas = 0

    for indice, url in enumerate(urls, start=1):
        logger.info("")
        logger.info("[%d/%d] %s", indice, len(urls), url)
        scraper = BLLScraper(
            timeout=args.timeout,
            headless=args.headless,
            debug_dir=pasta_debug,
        )
        try:
            processo = scraper.scrape(url)
            if not processo.lotes:
                logger.warning("Nenhum lote foi extraído; a planilha será gerada mesmo assim.")
            elif processo.total_itens == 0:
                logger.warning("Nenhum item foi extraído dos lotes; confira o resultado.")

            caminho = salvar_excel(processo, pasta_saida)
            logger.info("Planilha salva: %s", caminho.resolve())
            sucessos += 1

            if args.abrir:
                try:
                    os.startfile(caminho)  # type: ignore[attr-defined]
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Não foi possível abrir a planilha: %s", exc)
        except ScrapingError as exc:
            falhas += 1
            logger.error("Falha ao extrair: %s", exc)
        except Exception as exc:  # noqa: BLE001
            falhas += 1
            logger.error("Erro inesperado: %s", exc, exc_info=args.debug)
        finally:
            scraper.fechar()

    logger.info("")
    logger.info("=" * 70)
    logger.info("Resumo: %d sucesso(s), %d falha(s).", sucessos, falhas)
    logger.info("=" * 70)
    return 0 if falhas == 0 else (2 if sucessos else 1)


if __name__ == "__main__":
    raise SystemExit(main())
