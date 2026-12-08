"""Nomes de pastas e arquivos gerados a partir dos dados do processo."""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from .models import Processo

_CARACTERES_INVALIDOS = re.compile(r'[\\/:*?"<>|\r\n\t]+')
_ESPACOS = re.compile(r"\s+")

# Campo usado como "número do processo" na pasta de saída.
CAMPOS_NUMERO = ("Nº EDITAL", "Nº PROC. ADM.")
# Datas tentadas em ordem para identificar o dia da disputa.
CAMPOS_DATA = ("INICIO DISPUTA", "FIM REC. PROPOSTA")


def limpar_nome(texto: object, limite: int = 80, padrao: str = "SEM_NOME") -> str:
    """Deixa o texto seguro para nome de arquivo/pasta no Windows."""
    nome = _CARACTERES_INVALIDOS.sub(" ", str(texto or ""))
    nome = _ESPACOS.sub(" ", nome).strip(" .")
    return nome[:limite].strip(" .") or padrao


def data_disputa(processo: Processo) -> datetime:
    """Data da disputa; cai para o fim das propostas/extração se necessário."""
    for chave in CAMPOS_DATA:
        valor = processo.campos.get(chave)
        if isinstance(valor, datetime):
            return valor
    return processo.extraido_em


def prefixo_pasta_processo(processo: Processo) -> str:
    """Parte estável do nome da pasta: ``PROMOTOR - NÚMERO`` (sem a data)."""
    promotor = limpar_nome(processo.promotor, 60, "SEM_PROMOTOR")
    numero = ""
    for chave in CAMPOS_NUMERO:
        numero = limpar_nome(processo.campos.get(chave), 40, "")
        if numero:
            break
    return f"{promotor} - {numero or 'SEM_NUMERO'}"


def nome_pasta_processo(processo: Processo) -> str:
    """Codinome da pasta: ``MUNICÍPIO - Nº DO PROCESSO - AAAA-MM-DD``."""
    return f"{prefixo_pasta_processo(processo)} - {data_disputa(processo):%Y-%m-%d}"


def pasta_do_processo(processo: Processo, pasta_base: str | Path) -> Path:
    """Pasta exclusiva do processo dentro da pasta de saída escolhida.

    Se já existir uma pasta do mesmo processo (mesmo promotor e número), ela é
    reaproveitada mesmo que a data no nome tenha mudado. Isso evita pastas
    repetidas quando o site altera a data da disputa entre extrações.
    """
    base = Path(pasta_base)
    prefixo = prefixo_pasta_processo(processo)
    if not prefixo.endswith("SEM_NUMERO"):
        alvo = prefixo.casefold()
        try:
            candidatas = [
                pasta
                for pasta in base.iterdir()
                if pasta.is_dir()
                and (
                    pasta.name.casefold() == alvo
                    or pasta.name.casefold().startswith(alvo + " - ")
                )
            ]
        except OSError:
            candidatas = []
        if candidatas:
            # O sufixo AAAA-MM-DD ordena cronologicamente; fica com o mais novo.
            return sorted(candidatas, key=lambda pasta: pasta.name)[-1]
    return base / nome_pasta_processo(processo)


def pasta_do_programa() -> Path:
    """Pasta onde o programa está instalado (funciona também empacotado)."""
    if getattr(sys, "frozen", False):  # PyInstaller ou similar
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def pasta_saida_padrao() -> Path:
    """Pasta de saída padrão.

    Rodando do código, fica em ``<pasta do programa>/saida``; instalado como
    aplicativo, fica em ``Documentos/BLL Compras`` (fora da pasta de
    instalação, para o usuário achar as planilhas com facilidade).
    """
    if getattr(sys, "frozen", False):
        return (_pasta_documentos() or Path.home()) / "BLL Compras"
    return pasta_do_programa() / "saida"


def _pasta_documentos() -> Path | None:
    """Pasta Documentos do usuário (funciona com OneDrive e Windows localizado)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(260)
        # CSIDL_PERSONAL = 5 (Documentos)
        resultado = ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)
        if resultado == 0 and buffer.value:
            return Path(buffer.value)
    except Exception:  # noqa: BLE001
        pass
    return None
