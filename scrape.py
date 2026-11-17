#!/usr/bin/env python
"""Ponto de entrada (linha de comando) do extrator de licitações da BLL Compras.

Exemplos:
    python scrape.py
    python scrape.py "https://bllcompras.com/Process/ProcessView?param1=..."
    python scrape.py "URL1" "URL2" --output-dir saida --abrir
    python scrape.py --urls-file links.txt

Por padrão o Chrome roda em segundo plano (sem janela). Use
``--mostrar-navegador`` se o site pedir verificação anti-robô.

Para uso sem terminal, abra a interface gráfica com ``interface.py`` ou
``interface.bat``.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from bll_scraper.execucao import (
    ler_urls_de_arquivo,
    normalizar_urls,
    processar_urls,
)
from bll_scraper.nomes import pasta_saida_padrao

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
    urls = list(args.urls)

    if args.urls_file:
        try:
            urls.extend(ler_urls_de_arquivo(args.urls_file))
        except FileNotFoundError as exc:
            raise SystemExit(str(exc))

    if not urls:
        try:
            digitada = input("Insira o link da licitação BLL: ").strip()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("Nenhuma URL informada.")
        if digitada:
            urls.append(digitada)

    return normalizar_urls(urls)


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
        default=None,
        metavar="PASTA",
        help=(
            "Pasta-base onde as pastas dos processos serão criadas "
            "(padrão: a pasta 'saida' ao lado do programa)."
        ),
    )
    parser.add_argument(
        "--abrir",
        action="store_true",
        help="Abre a planilha no programa padrão ao terminar.",
    )
    parser.add_argument(
        "--mostrar-navegador",
        action="store_true",
        help=(
            "Mostra a janela do Chrome durante a extração. Use apenas se o "
            "site pedir verificação (o padrão é segundo plano)."
        ),
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Mantido por compatibilidade: o padrão já é rodar sem janela.",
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

    pasta_saida = Path(args.output_dir) if args.output_dir else pasta_saida_padrao()
    arquivo_log = _configurar_log(pasta_saida, args.debug)
    urls = _ler_urls(args)

    if not urls:
        logger.error("Nenhuma URL para processar.")
        return 1

    logger.info("=" * 70)
    logger.info("BLL Compras - extrator de licitações")
    logger.info("%d processo(s) para extrair", len(urls))
    logger.info("Pasta de saída: %s", pasta_saida.resolve())
    logger.info("Log: %s", arquivo_log.resolve())
    logger.info("=" * 70)

    resultados = processar_urls(
        urls,
        pasta_saida,
        headless=not args.mostrar_navegador,
        timeout=args.timeout,
        debug=args.debug,
        abrir=args.abrir,
    )

    sucessos = sum(1 for resultado in resultados if resultado.arquivo is not None)
    falhas = sum(1 for resultado in resultados if resultado.erro is not None)

    logger.info("")
    logger.info("=" * 70)
    logger.info("Resumo: %d sucesso(s), %d falha(s).", sucessos, falhas)
    logger.info("=" * 70)
    return 0 if falhas == 0 else (2 if sucessos else 1)


if __name__ == "__main__":
    raise SystemExit(main())
