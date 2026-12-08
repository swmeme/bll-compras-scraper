"""Extração sem navegador: usa os mesmos endpoints do site por HTTP.

O site responde em JSON com o HTML de cada parte. É muito mais rápido que
renderizar a página inteira no Chrome; se algo falhar, quem chamou usa o
navegador como reserva.
"""

from __future__ import annotations

import json
import re
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from .models import Processo
from .parsing import parse_info_gerais, parse_painel_lote

BASE = "https://bllcompras.com"
CABECALHOS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
    ),
    "Content-Type": "application/json;charset=utf-8",
    "X-Requested-With": "XMLHttpRequest",
}
MAX_PARALELO = 5
ONCLICK_LOTE = re.compile(
    r"GetBatchItemsInfo\('([^']+)',\s*this,\s*'([^']+)'\)"
)

_sessao_local = threading.local()


class ExtracaoHTTPError(RuntimeError):
    """Falha ao obter os dados do processo por HTTP."""


def _sessao() -> requests.Session:
    sessao = getattr(_sessao_local, "sessao", None)
    if sessao is None:
        sessao = requests.Session()
        sessao.headers.update(CABECALHOS)
        _sessao_local.sessao = sessao
    return sessao


def _postar(caminho: str, timeout: int) -> str:
    resposta = _sessao().post(BASE + caminho, data=b"{}", timeout=timeout)
    resposta.raise_for_status()
    try:
        dados = resposta.json()
    except ValueError as exc:
        raise ExtracaoHTTPError("O site devolveu uma resposta inválida.") from exc
    if dados.get("modal") == "error":
        raise ExtracaoHTTPError(
            BeautifulSoup(str(dados.get("html", "")), "html.parser").get_text(
                " ", strip=True
            )
            or "O site recusou a consulta."
        )
    return str(dados.get("html") or "")


def _extrair_lote(linha, timeout: int):
    achado = ONCLICK_LOTE.search(linha.get("onclick", ""))
    if achado is None:
        return None
    id_lote, fk_processo = achado.group(1), achado.group(2)
    numero = linha.get_text(" ", strip=True)
    painel = _postar(
        "/Process/ProcessBatchItems?param1="
        f"{urllib.parse.quote(id_lote, safe='')}"
        f"&param2={urllib.parse.quote(fk_processo, safe='')}",
        timeout,
    )
    return numero, painel


def data_fim_propostas(url: str, timeout: int = 45) -> datetime | None:
    """Consulta só as informações gerais e devolve o fim das propostas.

    É uma requisição por processo, usada para preencher a coluna do painel de
    editais sem extrair os lotes/itens.
    """
    consulta = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    param1 = (consulta.get("param1") or [""])[0]
    if not param1:
        raise ExtracaoHTTPError("O link não tem o parâmetro param1.")

    codificado = urllib.parse.quote(param1, safe="")
    info = _postar(f"/Process/ProcessInformation?param1={codificado}", timeout)
    campos = parse_info_gerais(info, url)
    valor = campos.get("FIM REC. PROPOSTA")
    return valor if isinstance(valor, datetime) else None


def extrair(url: str, timeout: int = 45) -> Processo:
    """Lê informações gerais, lotes e itens direto dos endpoints do site."""
    consulta = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    param1 = (consulta.get("param1") or [""])[0]
    if not param1:
        raise ExtracaoHTTPError("O link não tem o parâmetro param1.")

    codificado = urllib.parse.quote(param1, safe="")
    info = _postar(f"/Process/ProcessInformation?param1={codificado}", timeout)
    processo = Processo(url=url, campos=parse_info_gerais(info, url))

    lotes = _postar(f"/Process/ProcessBatches?param1={codificado}", timeout)
    soup = BeautifulSoup(lotes, "html.parser")
    linhas = soup.select("#batchListRows tr[onclick]")
    if not linhas:
        raise ExtracaoHTTPError("Nenhum lote encontrado na resposta do site.")

    with ThreadPoolExecutor(max_workers=min(MAX_PARALELO, len(linhas))) as executor:
        respostas = list(
            executor.map(lambda linha: _extrair_lote(linha, timeout), linhas)
        )

    for indice, resposta in enumerate(respostas, start=1):
        if resposta is None:
            continue
        numero, painel = resposta
        processo.lotes.append(
            parse_painel_lote(painel, numero or str(indice))
        )

    if not processo.lotes:
        raise ExtracaoHTTPError("Nenhum lote encontrado na resposta do site.")
    return processo
