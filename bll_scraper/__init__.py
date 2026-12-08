"""Pacote de extração de licitações da BLL Compras."""

from .editais import Edital, buscar_editais
from .excel import salvar_excel
from .execucao import ler_urls_de_arquivo, normalizar_urls, processar_urls
from .limpeza import DIAS_PADRAO, limpar_antigas, selecionar_antigas
from .models import Item, Lote, Processo
from .nomes import nome_pasta_processo, pasta_do_processo, pasta_saida_padrao
from .parsing import CABECALHO_GERAL, CABECALHO_ITENS
from .scraper import BLLScraper, ScrapingError

__all__ = [
    "BLLScraper",
    "ScrapingError",
    "Edital",
    "buscar_editais",
    "Item",
    "Lote",
    "Processo",
    "salvar_excel",
    "processar_urls",
    "normalizar_urls",
    "ler_urls_de_arquivo",
    "nome_pasta_processo",
    "pasta_do_processo",
    "pasta_saida_padrao",
    "DIAS_PADRAO",
    "limpar_antigas",
    "selecionar_antigas",
    "CABECALHO_GERAL",
    "CABECALHO_ITENS",
]

__version__ = "2.7.1"
