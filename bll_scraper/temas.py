"""Paletas de cores dos temas da interface.

O tema é escolhido na barra lateral e salvo em ``config.json``. Como o Tkinter
não troca cores de widgets já criados de forma confiável, a troca é aplicada
reiniciando o aplicativo.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tema:
    nome: str
    rotulo: str
    fundo: str
    superficie: str
    superficie_2: str
    borda: str
    texto: str
    texto_suave: str
    primaria: str
    primaria_ativa: str
    acento: str
    aviso: str
    erro: str
    sucesso: str
    zebra: str
    selecao: str
    nova: str
    pendente: str
    extraida: str
    sidebar: str
    sidebar_texto: str
    sidebar_suave: str
    sidebar_ativo: str
    sidebar_borda: str


HIBRIDO = Tema(
    nome="hibrido",
    rotulo="Híbrido",
    fundo="#eef2f7",
    superficie="#ffffff",
    superficie_2="#f7f9fc",
    borda="#dfe6ef",
    texto="#17222d",
    texto_suave="#65758a",
    primaria="#1f5f99",
    primaria_ativa="#184a77",
    acento="#1aa7c2",
    aviso="#a15c00",
    erro="#b00020",
    sucesso="#1b6b2a",
    zebra="#f7f9fc",
    selecao="#dce9f7",
    nova="#eaf7ef",
    pendente="#fff7e6",
    extraida="#f7f9fc",
    sidebar="#0e1a25",
    sidebar_texto="#f3f7fb",
    sidebar_suave="#93a6b7",
    sidebar_ativo="#17344d",
    sidebar_borda="#1b2a38",
)

LIGHT = Tema(
    nome="light",
    rotulo="Light",
    fundo="#f3f6fa",
    superficie="#ffffff",
    superficie_2="#f8fbfe",
    borda="#e4eaf2",
    texto="#16222e",
    texto_suave="#6a7a8d",
    primaria="#1f4e78",
    primaria_ativa="#173d5e",
    acento="#2a9d8f",
    aviso="#a15c00",
    erro="#b00020",
    sucesso="#1b6b2a",
    zebra="#f8fafc",
    selecao="#dce9f7",
    nova="#eaf7ef",
    pendente="#fff7e6",
    extraida="#f8fafc",
    sidebar="#ffffff",
    sidebar_texto="#16222e",
    sidebar_suave="#6a7a8d",
    sidebar_ativo="#eef4fa",
    sidebar_borda="#e4eaf2",
)

GLASS = Tema(
    nome="glass",
    rotulo="Glass",
    fundo="#0b1f31",
    superficie="#123047",
    superficie_2="#16384f",
    borda="#28566d",
    texto="#eef8ff",
    texto_suave="#a9c6d6",
    primaria="#2f8fc4",
    primaria_ativa="#2677a4",
    acento="#4cc9f0",
    aviso="#f0b35a",
    erro="#ff7a7a",
    sucesso="#57e0c4",
    zebra="#16384f",
    selecao="#1d4a63",
    nova="#153f39",
    pendente="#3b321c",
    extraida="#123047",
    sidebar="#0e2838",
    sidebar_texto="#f2fbff",
    sidebar_suave="#a9c6d6",
    sidebar_ativo="#1a4054",
    sidebar_borda="#1d4358",
)

TEMAS: dict[str, Tema] = {
    HIBRIDO.nome: HIBRIDO,
    LIGHT.nome: LIGHT,
    GLASS.nome: GLASS,
}

POR_ROTULO: dict[str, str] = {tema.rotulo: tema.nome for tema in TEMAS.values()}
PADRAO = HIBRIDO.nome


def obter(nome: str | None) -> Tema:
    """Devolve o tema pelo id, caindo no padrão quando desconhecido."""
    return TEMAS.get((nome or "").strip().lower(), HIBRIDO)
