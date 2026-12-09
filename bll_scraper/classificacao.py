"""Classificação simples de objetos/itens de licitação por categoria.

Serve para dar um resumo rápido ("Informática, Mobiliário, Cozinha") sem
depender de IA: procura termos conhecidos no texto normalizado. É uma
heurística — o resumo detalhado continua sendo o objeto e os itens extraídos.
"""

from __future__ import annotations

import re
import unicodedata

GRUPOS: dict[str, tuple[str, ...]] = {
    "Informática": (
        "computador",
        "computadores",
        "notebook",
        "notebooks",
        "monitor",
        "monitores",
        "impressora",
        "impressoras",
        "mouse",
        "teclado",
        "teclados",
        "software",
        "servidor",
        "switch",
        "roteador",
        "memoria",
        "processador",
        "toner",
        "cartucho",
        "informatica",
        "computacao",
    ),
    "Mobiliário": (
        "movel",
        "moveis",
        "mobiliario",
        "mesa",
        "mesas",
        "cadeira",
        "cadeiras",
        "armario",
        "estante",
        "sofa",
        "poltrona",
        "gaveteiro",
        "bancada",
        "rack",
    ),
    "Cozinha e utensílios": (
        "cozinha",
        "utensilio",
        "utensilios",
        "panela",
        "panelas",
        "talher",
        "talheres",
        "prato",
        "pratos",
        "copo",
        "copos",
        "fogao",
        "geladeira",
        "liquidificador",
        "frigideira",
        "travessa",
        "concha",
        "microondas",
    ),
    "Limpeza e higiene": (
        "detergente",
        "desinfetante",
        "sabao",
        "papel higienico",
        "lixeira",
        "vassoura",
        "rodo",
        "alcool",
        "esponja",
        "limpeza",
        "higiene",
    ),
    "Saúde": (
        "medicamento",
        "seringa",
        "luva",
        "gaze",
        "hospitalar",
        "cirurgico",
        "curativo",
        "termometro",
        "saude",
    ),
    "Construção": (
        "cimento",
        "areia",
        "tijolo",
        "tinta",
        "argamassa",
        "tubo",
        "conexao",
        "ferro",
        "madeira",
        "construcao",
        "hidraulico",
    ),
    "Veículos": (
        "veiculo",
        "veiculos",
        "pneu",
        "combustivel",
        "caminhao",
        "moto",
        "onibus",
        "automotivo",
    ),
    "Serviços": (
        "manutencao",
        "locacao",
        "obra",
        "consultoria",
        "servico",
        "servicos",
        "capacitacao",
        "treinamento",
    ),
    "Alimentação": (
        "alimento",
        "alimentos",
        "generos alimenticios",
        "merenda",
        "refeicao",
        "carne",
        "arroz",
        "feijao",
        "leite",
    ),
    "EPI e uniformes": (
        "uniforme",
        "vestuario",
        "camisa",
        "calca",
        "sapato",
        "epi",
        "protecao individual",
    ),
}


def normalizar(texto: object) -> str:
    """Minúsculas, sem acentos e com pontuação trocada por espaço."""
    decomposto = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).strip()


def _contem(texto_normalizado: str, termo: str) -> bool:
    return re.search(rf"\b{re.escape(termo)}\b", texto_normalizado) is not None


def classificar_texto(texto: object) -> list[str]:
    """Devolve os grupos encontrados no texto, na ordem de ``GRUPOS``."""
    normalizado = normalizar(texto)
    if not normalizado:
        return []
    return [
        grupo
        for grupo, termos in GRUPOS.items()
        if any(_contem(normalizado, termo) for termo in termos)
    ]


def resumir_textos(textos: list[str]) -> list[tuple[str, int]]:
    """Conta quantos textos/itens caem em cada grupo (decrescente)."""
    contagem: dict[str, int] = {}
    for texto in textos:
        for grupo in classificar_texto(texto):
            contagem[grupo] = contagem.get(grupo, 0) + 1
    return sorted(contagem.items(), key=lambda item: (-item[1], item[0]))


def resumo_rapido(texto: object, limite: int = 3) -> str:
    """Resumo curto para a coluna da tabela."""
    grupos = classificar_texto(texto)
    if not grupos:
        return "Sem categoria"
    return " · ".join(grupos[:limite])
