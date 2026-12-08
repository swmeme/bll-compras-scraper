"""Seleção e envio para a Lixeira de pastas de processos antigos.

A data usada é o fim do recebimento de propostas (``FIM REC. PROPOSTA``) gravado
no ``processo.json``. Quando o JSON não existe, usa a data no fim do nome da
pasta (data da disputa). Pastas sem nenhuma das duas são ignoradas.
"""

from __future__ import annotations

import ctypes
import json
import logging
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .parsing import parse_data_hora
from .processos import NOME_ARQUIVO

logger = logging.getLogger("bll_scraper")

DIAS_PADRAO = 15
CAMPO_FIM = "FIM REC. PROPOSTA"

# Só entra na limpeza pasta que tenha um destes arquivos gerados pelo programa.
_PADROES_MARCADOR = ("Licitacao_*.xlsx", "Proposta_*.docx", "Declaracoes_*.docx")
_DATA_NO_NOME = re.compile(r"(\d{4})-(\d{2})-(\d{2})$")


@dataclass(frozen=True)
class ProcessoAntigo:
    """Pasta de processo considerada antiga e a data usada na decisão."""

    pasta: Path
    data: datetime
    origem: str


@dataclass
class ResultadoLimpeza:
    """Pastas movidas para a Lixeira e eventuais falhas."""

    movidos: list[Path] = field(default_factory=list)
    falhas: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.movidos) + len(self.falhas)


def _data_do_json(pasta: Path) -> datetime | None:
    try:
        dados = json.loads((pasta / NOME_ARQUIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict):
        return None
    campos = dados.get("campos")
    if not isinstance(campos, dict):
        return None
    valor = campos.get(CAMPO_FIM)
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        data = datetime.fromisoformat(valor)
    except ValueError:
        data = parse_data_hora(valor)
    return data if isinstance(data, datetime) else None


def _data_do_nome(pasta: Path) -> datetime | None:
    encontrada = _DATA_NO_NOME.search(pasta.name)
    if encontrada is None:
        return None
    try:
        return datetime.strptime(encontrada.group(0), "%Y-%m-%d")
    except ValueError:
        return None


def data_de_encerramento(pasta: str | Path) -> datetime | None:
    """Data do fim das propostas; JSON primeiro, nome da pasta como reserva."""
    caminho = Path(pasta)
    return _data_do_json(caminho) or _data_do_nome(caminho)


def _tem_marcador(pasta: Path) -> bool:
    if (pasta / NOME_ARQUIVO).is_file():
        return True
    return any(
        any(pasta.glob(padrao)) for padrao in _PADROES_MARCADOR
    )


def selecionar_antigas(
    pasta_base: str | Path,
    dias: int = DIAS_PADRAO,
    agora: datetime | None = None,
) -> list[ProcessoAntigo]:
    """Lista as pastas de processo encerradas há mais de ``dias`` dias.

    Só olha subpastas diretas da pasta de saída, exige um marcador de processo
    (``processo.json``, ``Licitacao_*.xlsx``, ``Proposta_*.docx`` ou
    ``Declaracoes_*.docx``) e ignora pastas sem data. O resultado vem da mais
    antiga para a mais recente.
    """
    if dias < 0:
        raise ValueError("dias deve ser maior ou igual a zero")

    momento = agora or datetime.now()
    limite = timedelta(days=dias)
    try:
        entradas = list(Path(pasta_base).iterdir())
    except OSError:
        return []

    antigas: list[ProcessoAntigo] = []
    for pasta in entradas:
        try:
            if not pasta.is_dir() or pasta.is_symlink():
                continue
        except OSError:
            continue
        if not _tem_marcador(pasta):
            continue

        data = _data_do_json(pasta)
        origem = "processo.json"
        if data is None:
            data = _data_do_nome(pasta)
            origem = "nome da pasta"
        if data is None:
            continue
        if momento - data > limite:
            antigas.append(ProcessoAntigo(pasta, data, origem))

    antigas.sort(key=lambda item: item.data)
    return antigas


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


_FO_DELETE = 3
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400


def mover_para_lixeira(pasta: str | Path) -> None:
    """Move uma pasta para a Lixeira do Windows (permite desfazer)."""
    if sys.platform != "win32":
        raise OSError("A Lixeira só está disponível no Windows.")

    caminho = Path(pasta).resolve()
    if not caminho.is_dir():
        raise OSError(f"Pasta não encontrada: {caminho}")

    # SHFileOperationW espera uma lista terminada em dois caracteres nulos.
    operacao = _SHFILEOPSTRUCTW(
        hwnd=None,
        wFunc=_FO_DELETE,
        pFrom=str(caminho) + "\0",
        pTo=None,
        fFlags=(
            _FOF_ALLOWUNDO
            | _FOF_NOCONFIRMATION
            | _FOF_SILENT
            | _FOF_NOERRORUI
        ),
        fAnyOperationsAborted=0,
        hNameMappings=None,
        lpszProgressTitle=None,
    )
    resultado = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operacao))
    if resultado != 0:
        raise OSError(
            f"Não foi possível mover para a Lixeira (código {resultado})."
        )
    if operacao.fAnyOperationsAborted:
        raise OSError("A operação de mover para a Lixeira foi cancelada.")


def limpar_antigas(
    pasta_base: str | Path,
    dias: int = DIAS_PADRAO,
    agora: datetime | None = None,
    mover=None,
) -> ResultadoLimpeza:
    """Move para a Lixeira as pastas de processo encerradas há mais de ``dias``.

    ``mover`` permite injetar outra função nos testes; o padrão é
    :func:`mover_para_lixeira`.
    """
    acao = mover or mover_para_lixeira
    resultado = ResultadoLimpeza()

    for item in selecionar_antigas(pasta_base, dias=dias, agora=agora):
        try:
            acao(item.pasta)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Não foi possível mover %s para a Lixeira: %s", item.pasta, exc
            )
            resultado.falhas.append((item.pasta, str(exc)))
        else:
            logger.info("Processo antigo movido para a Lixeira: %s", item.pasta)
            resultado.movidos.append(item.pasta)

    return resultado
