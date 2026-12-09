"""Resumo de um processo para a janela de conferência antes da extração."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .classificacao import resumir_textos
from .models import Processo


@dataclass(frozen=True)
class LoteResumo:
    numero: str
    titulo: str
    itens: int
    valor: float | None


@dataclass(frozen=True)
class ResumoProcesso:
    total_lotes: int
    total_itens: int
    total_referencia: float
    categorias: list[tuple[str, int]]
    lotes: list[LoteResumo]


def resumir(processo: Processo) -> ResumoProcesso:
    """Agrupa os itens por categoria e resume os lotes do processo."""
    textos = [
        item.descricao
        for lote in processo.lotes
        for item in lote.itens
        if item.descricao
    ]
    lotes = [
        LoteResumo(
            numero=lote.numero,
            titulo=lote.titulo,
            itens=len(lote.itens),
            valor=lote.valor_referencia,
        )
        for lote in processo.lotes
    ]
    total_referencia = round(
        sum(
            item.valor_total
            for lote in processo.lotes
            for item in lote.itens
        ),
        2,
    )
    return ResumoProcesso(
        total_lotes=len(processo.lotes),
        total_itens=sum(len(lote.itens) for lote in processo.lotes),
        total_referencia=total_referencia,
        categorias=resumir_textos(textos),
        lotes=lotes,
    )


def texto_categorias(categorias: list[tuple[str, int]]) -> str:
    """Uma linha legível com as categorias e a quantidade de itens."""
    if not categorias:
        return "Sem categorias identificadas"
    return " · ".join(f"{nome} ({quantidade})" for nome, quantidade in categorias)


def formatar_moeda(valor: float | None) -> str:
    if valor is None:
        return "—"
    texto = f"{valor:,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def formatar_quantidade(valor: float | None) -> str:
    if valor is None:
        return "—"
    if float(valor).is_integer():
        return str(int(valor))
    return f"{valor:.2f}".replace(".", ",")


def dicionario(resumo: ResumoProcesso) -> dict[str, Any]:
    """Versão simples para logs/testes."""
    return {
        "total_lotes": resumo.total_lotes,
        "total_itens": resumo.total_itens,
        "total_referencia": resumo.total_referencia,
        "categorias": resumo.categorias,
        "lotes": [
            {
                "numero": lote.numero,
                "titulo": lote.titulo,
                "itens": lote.itens,
                "valor": lote.valor,
            }
            for lote in resumo.lotes
        ],
    }
