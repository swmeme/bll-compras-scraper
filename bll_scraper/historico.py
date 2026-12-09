"""Memória dos processos já vistos nas buscas e das planilhas geradas.

O arquivo ``bll_historico.json`` fica na pasta de saída, junto das planilhas,
então cada pasta tem o seu próprio histórico. Com ele a interface marca em
vermelho o que já apareceu em uma busca anterior e o programa substitui a
planilha antiga em vez de criar uma cópia repetida.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .editais import Edital, chave_edital
from .models import Processo
from .parsing import normalizar

logger = logging.getLogger("bll_scraper")

ARQUIVO = "bll_historico.json"


def chave_processo(promotor: str, numero: str, url: str = "") -> str:
    """Mesma identidade usada na busca: promotor + número do processo."""
    base = normalizar(numero)
    return f"{normalizar(promotor)}|{base or normalizar(url)}"


def carregar(pasta: str | Path) -> dict[str, dict]:
    """Lê o histórico da pasta; arquivo ausente ou inválido vira histórico vazio."""
    caminho = Path(pasta) / ARQUIVO
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(dados, dict):
        return {}
    return {str(chave): valor for chave, valor in dados.items() if isinstance(valor, dict)}


def salvar(pasta: str | Path, registros: dict[str, dict]) -> None:
    """Grava o histórico de forma legível (uma linha por processo)."""
    caminho = Path(pasta) / ARQUIVO
    try:
        caminho.write_text(
            json.dumps(registros, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Não foi possível salvar o histórico de buscas: %s", exc)


def _data_iso(valor: object) -> datetime | None:
    if not isinstance(valor, str) or not valor:
        return None
    try:
        return datetime.fromisoformat(valor)
    except ValueError:
        return None


def preencher_datas(
    pasta: str | Path, editais: Iterable[Edital]
) -> list[Edital]:
    """Preenche ``fim_propostas`` com as datas já vistas em buscas anteriores."""
    registros = carregar(pasta)
    preenchidos: list[Edital] = []
    for edital in editais:
        registro = registros.get(chave_edital(edital)) or {}
        data = _data_iso(registro.get("fim_propostas"))
        preenchidos.append(
            replace(edital, fim_propostas=data) if data else edital
        )
    return preenchidos


def registrar_datas(
    pasta: str | Path, datas: dict[str, datetime]
) -> None:
    """Guarda as datas carregadas no painel para reutilizar nas próximas buscas."""
    if not datas:
        return
    registros = carregar(pasta)
    for chave, data in datas.items():
        registros.setdefault(chave, {})["fim_propostas"] = data.isoformat(
            timespec="minutes"
        )
    salvar(pasta, registros)


SITUACAO_NOVO = "novo"
SITUACAO_PENDENTE = "pendente"
SITUACAO_EXTRAIDO = "extraido"
SITUACAO_IGNORADO = "ignorado"


def marcar_ignorado(
    pasta: str | Path, chave: str, ignorado: bool = True
) -> None:
    """Marca/desmarca um processo como descartado da lista de interesse."""
    registros = carregar(pasta)
    if ignorado:
        registros.setdefault(chave, {})["ignorado"] = True
    else:
        registro = registros.get(chave)
        if registro is not None:
            registro.pop("ignorado", None)
    salvar(pasta, registros)


def situacoes_editais(
    pasta: str | Path, editais: Iterable[Edital]
) -> dict[str, str]:
    """Diz, para cada edital, se é novo, pendente, extraído ou descartado.

    Um processo é considerado extraído quando o histórico aponta para uma
    planilha que ainda existe no disco. Se o arquivo foi apagado, volta a
    aparecer como pendente.
    """
    registros = carregar(pasta)
    situacoes: dict[str, str] = {}
    for edital in editais:
        chave = chave_edital(edital)
        registro = registros.get(chave)
        if not registro:
            situacoes[chave] = SITUACAO_NOVO
            continue
        if registro.get("ignorado"):
            situacoes[chave] = SITUACAO_IGNORADO
            continue
        arquivo = registro.get("arquivo")
        extraido = False
        if isinstance(arquivo, str) and arquivo:
            try:
                extraido = Path(arquivo).is_file()
            except OSError:
                extraido = False
        situacoes[chave] = (
            SITUACAO_EXTRAIDO if extraido else SITUACAO_PENDENTE
        )
    return situacoes


def contar_situacoes(situacoes: dict[str, str]) -> dict[str, int]:
    """Conta quantos editais estão em cada situação."""
    contagem = {
        SITUACAO_NOVO: 0,
        SITUACAO_PENDENTE: 0,
        SITUACAO_EXTRAIDO: 0,
        SITUACAO_IGNORADO: 0,
    }
    for situacao in situacoes.values():
        if situacao in contagem:
            contagem[situacao] += 1
    return contagem


def registrar_busca(
    pasta: str | Path, editais: Iterable[Edital]
) -> tuple[list[Edital], list[Edital]]:
    """Anota os editais como vistos e devolve ``(novos, já conhecidos)``.

    A comparação é feita antes de gravar, então a primeira busca marca tudo
    como novo e as seguintes só destacam o que realmente apareceu depois.
    """
    registros = carregar(pasta)
    agora = datetime.now().isoformat(timespec="seconds")
    novos: list[Edital] = []
    conhecidos: list[Edital] = []

    for edital in editais:
        chave = chave_edital(edital)
        registro = registros.get(chave)
        if registro is None:
            novo = True
            registro = {
                "promotor": edital.promotor,
                "numero": edital.numero,
                "primeira_vez": agora,
            }
            registros[chave] = registro
        else:
            novo = False
            registro["promotor"] = edital.promotor
            registro["numero"] = edital.numero

        registro["disputa"] = edital.disputa_texto or registro.get("disputa", "")
        if edital.fim_propostas:
            registro["fim_propostas"] = edital.fim_propostas.isoformat(
                timespec="minutes"
            )
        registro["url"] = edital.url
        registro["visto_em"] = agora

        (novos if novo else conhecidos).append(edital)

    salvar(pasta, registros)
    return novos, conhecidos


def registrar_planilha(
    pasta: str | Path, processo: Processo, arquivo: str | Path
) -> Path | None:
    """Anota a planilha do processo e devolve o arquivo antigo, se mudou de lugar.

    O caminho antigo é devolvido para quem chamou apagar a versão repetida
    (por exemplo, quando a pasta do processo mudou de data).
    """
    registros = carregar(pasta)
    chave = chave_processo(
        processo.promotor, processo.numero_edital, processo.url
    )
    registro = registros.setdefault(
        chave,
        {
            "promotor": processo.promotor,
            "numero": processo.numero_edital,
            "primeira_vez": datetime.now().isoformat(timespec="seconds"),
        },
    )

    novo = Path(arquivo).resolve()
    antigo = Path(registro["arquivo"]).resolve() if registro.get("arquivo") else None
    registro["arquivo"] = str(novo)
    registro["extraido_em"] = datetime.now().isoformat(timespec="seconds")
    salvar(pasta, registros)

    if antigo is not None and antigo != novo:
        return antigo
    return None
