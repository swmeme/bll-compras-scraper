"""Pacote de extração de licitações da BLL Compras."""

from .excel import salvar_excel
from .models import Item, Lote, Processo
from .parsing import CABECALHO_GERAL, CABECALHO_ITENS
from .scraper import BLLScraper, ScrapingError

__all__ = [
    "BLLScraper",
    "ScrapingError",
    "Item",
    "Lote",
    "Processo",
    "salvar_excel",
    "CABECALHO_GERAL",
    "CABECALHO_ITENS",
]

__version__ = "2.0.0"
