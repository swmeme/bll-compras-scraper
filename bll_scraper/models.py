"""Modelos de dados do extrator BLL Compras."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class Item:
    """Um item (linha) de um lote."""

    numero: str
    descricao: str
    unidade: str = ""
    quantidade: float | None = None
    valor_unitario: float | None = None

    @property
    def valor_total(self) -> float:
        """Total calculado do item (0 quando algum valor estiver ausente)."""
        if self.quantidade is None or self.valor_unitario is None:
            return 0.0
        return round(self.quantidade * self.valor_unitario, 2)


@dataclass
class Lote:
    """Um lote do processo e seus itens."""

    numero: str
    titulo: str = ""
    fase: str = ""
    tipo_lote: str = ""
    quantidade: float | None = None
    valor_referencia: float | None = None
    exclusivo_me: str = ""
    local_entrega: str = ""
    garantia: str = ""
    detentor_melhor_oferta: str = ""
    melhor_oferta: float | None = None
    itens: list[Item] = field(default_factory=list)


@dataclass
class Processo:
    """Processo de licitação extraído do site."""

    url: str
    campos: dict[str, Any] = field(default_factory=dict)
    lotes: list[Lote] = field(default_factory=list)
    extraido_em: datetime = field(default_factory=datetime.now)

    @property
    def promotor(self) -> str:
        return str(self.campos.get("PROMOTOR", "") or "").strip()

    @property
    def numero_edital(self) -> str:
        return str(self.campos.get("Nº EDITAL", "") or "").strip()

    @property
    def total_itens(self) -> int:
        return sum(len(lote.itens) for lote in self.lotes)

    @property
    def total_referencia(self) -> float:
        return round(sum(item.valor_total for lote in self.lotes for item in lote.itens), 2)


@dataclass
class ResultadoExecucao:
    """Resultado de uma execução (útil para o resumo da CLI)."""

    url: str
    processo: Processo | None = None
    arquivo: Path | None = None
    erro: str | None = None

    @property
    def ok(self) -> bool:
        return self.erro is None and self.processo is not None
