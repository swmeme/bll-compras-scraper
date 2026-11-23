"""Funções de leitura/limpeza dos dados da página da BLL Compras.

Tudo aqui é "puro" (recebe HTML/texto e devolve dados), sem Selenium. Assim é
possível testar o extrator com páginas salvas, sem abrir navegador.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup, Tag

from .models import Item, Lote

# Campos da aba "Licitação" e o id do elemento no site.
# Os ids são estáveis no formulário de informações do processo.
CAMPOS_GERAIS: list[tuple[str, str]] = [
    ("PROMOTOR", "Organization"),
    ("Nº EDITAL", "Number"),
    ("Nº PROC. ADM.", "AdmNumber"),
    ("FASE", "Status"),
    ("FIM REC. PROPOSTA", "ProposalAnalysisStart"),
    ("INICIO DISPUTA", "DisputeStart"),
    ("TIPO DE LANCE", "DisputeKind"),
    ("MODO DE DISPUTA", "ClosingKind"),
    ("OBJETO", "ProductOrService"),
    ("FONE PROMOTOR", "OrgPhone"),
    ("E-MAIL PROMOTOR", "OrgEmail"),
]

# Cabeçalho final da aba "Licitação" (mesmo formato da planilha-modelo).
CABECALHO_GERAL: list[str] = [titulo for titulo, _ in CAMPOS_GERAIS] + ["LINK"]

CABECALHO_ITENS: list[str] = [
    "LOTE",
    "ITEM",
    "DESCRIÇÃO",
    "UND",
    "QTD",
    "MARCA",
    "VALOR",
    "TOTAL",
]


def normalizar(texto: Any) -> str:
    """Deixa o texto minúsculo, sem acentos e com espaços simples.

    Usado para comparar rótulos/cabeçalhos independentemente de acentuação,
    pontuação e espaços (ex.: ``"Nº"``, ``"N.º"`` e ``"N°"`` viram ``"n"``).
    """
    texto = "" if texto is None else str(texto)
    # Indicadores ordinais ("Nº", "Nª", "N°") não são acentos: removemos antes.
    texto = texto.replace("º", "").replace("ª", "").replace("°", "")
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    sem_acento = sem_acento.lower()
    sem_acento = re.sub(r"[^a-z0-9]+", " ", sem_acento)
    return " ".join(sem_acento.split())


def parse_numero_br(valor: Any) -> float | None:
    """Converte valores no formato brasileiro (``"1.640,16"``) em ``float``.

    Também aceita valores já numéricos e formatos com ponto decimal
    (``"76.36"``). Devolve ``None`` quando não há número.
    """
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)

    texto = str(valor).replace("\xa0", " ").strip()
    if not texto:
        return None

    negativo = texto.startswith("-") or (texto.startswith("(") and texto.endswith(")"))
    texto = re.sub(r"[^0-9,.\-]", "", texto).lstrip("-")
    if not texto or texto in {".", ",", "-"}:
        return None

    if "," in texto:
        # Formato brasileiro: ponto é milhar, vírgula é decimal.
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", texto):
        # Apenas pontos, mas no padrão de milhar (1.640 / 1.234.567).
        texto = texto.replace(".", "")

    try:
        numero = float(texto)
    except ValueError:
        return None
    return -numero if negativo else numero


def parse_data_hora(valor: Any) -> datetime | str:
    """Converte ``"22/04/2025 08:00"`` em ``datetime``.

    Se não for uma data reconhecida, devolve o texto original (sem perder o
    dado na planilha).
    """
    texto = "" if valor is None else str(valor).strip()
    if not texto:
        return ""
    for formato in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato)
        except ValueError:
            continue
    return texto


def normalizar_telefone(valor: Any) -> int | str:
    """Mantém apenas os dígitos do telefone; devolve número quando possível."""
    digitos = re.sub(r"\D", "", "" if valor is None else str(valor))
    if not digitos:
        return ""
    try:
        return int(digitos)
    except ValueError:
        return digitos


def texto_celula(celula: Tag) -> str:
    """Texto de uma célula, considerando também ``input``/``textarea``."""
    texto = celula.get_text(" ", strip=True)
    if texto:
        return texto
    elemento = celula.find(["input", "textarea"])
    if elemento is not None:
        return valor_elemento(elemento)
    return ""


def valor_elemento(elemento: Tag | None) -> str:
    """Valor de um ``input``, texto de um ``textarea`` ou texto do elemento."""
    if elemento is None:
        return ""
    if elemento.name == "textarea":
        return elemento.get_text().strip()
    if elemento.name == "input":
        return str(elemento.get("value") or "").strip()
    return elemento.get_text(" ", strip=True)


def mapear_colunas(cabecalhos: list[str]) -> dict[str, int]:
    """Descobre o índice de cada coluna a partir do texto do cabeçalho.

    A BLL usa ``Nº | Especificação | Unidade | Quant. | Val. Ref. | ...``,
    mas o mapeamento por nome evita depender da posição exata.
    """
    mapa: dict[str, int] = {}
    for indice, cabecalho in enumerate(cabecalhos):
        nome = normalizar(cabecalho)
        if not nome:
            continue
        if "descri" in nome or "especifica" in nome:
            mapa.setdefault("descricao", indice)
        elif nome in {"unidade", "und", "un"} or nome.startswith("unid"):
            mapa.setdefault("unidade", indice)
        elif nome in {"qtd", "quant"} or nome.startswith("quant"):
            mapa.setdefault("quantidade", indice)
        elif nome.startswith("val"):
            # "Val. Ref.", "Valor", "Valor Unitário" etc.
            mapa.setdefault("valor", indice)
        elif nome in {"n", "no", "numero", "item"}:
            mapa.setdefault("numero", indice)
    return mapa


def _localizar_tabela_itens(soup: BeautifulSoup) -> Tag | None:
    """Encontra a tabela de itens dentro do painel do lote.

    A tabela certa é a que tem, na própria primeira linha, os cabeçalhos
    ``Especificação`` e ``Quant.``. A tabela externa do layout também contém
    esses textos (por aninhamento), por isso olhamos só os ``th`` diretos.
    """
    for tabela in soup.find_all("table"):
        primeira_linha = tabela.find("tr")
        if primeira_linha is None:
            continue
        ths = primeira_linha.find_all("th", recursive=False)
        if not ths:
            continue
        cabecalhos = [normalizar(th.get_text(" ", strip=True)) for th in ths]
        tem_descricao = any("descri" in c or "especifica" in c for c in cabecalhos)
        tem_quantidade = any(c == "quant" or c.startswith("quant") for c in cabecalhos)
        if tem_descricao and tem_quantidade:
            return tabela

    # Alternativa: tabela com classe table-data e cabeçalho reconhecível.
    for tabela in soup.select("table.table-data"):
        cabecalhos = [normalizar(th.get_text(" ", strip=True)) for th in tabela.find_all("th")]
        if any("especifica" in c or "descri" in c for c in cabecalhos):
            return tabela
    return None


def _valor_em(valores: list[str], indice: int) -> str:
    """Valor da coluna, ou vazio quando a linha tem menos células."""
    if 0 <= indice < len(valores):
        return valores[indice].strip()
    return ""


def parse_itens(soup: BeautifulSoup) -> list[Item]:
    """Extrai todos os itens da tabela do lote."""
    tabela = _localizar_tabela_itens(soup)
    if tabela is None:
        return []

    linhas = tabela.find_all("tr")
    if not linhas:
        return []

    cabecalhos = [
        th.get_text(" ", strip=True) for th in linhas[0].find_all(["th"], recursive=False)
    ]
    mapa = mapear_colunas(cabecalhos)
    indice_numero = mapa.get("numero", 0)
    indice_descricao = mapa.get("descricao", 1)
    indice_unidade = mapa.get("unidade", 2)
    indice_quantidade = mapa.get("quantidade", 3)
    indice_valor = mapa.get("valor", 4)

    itens: list[Item] = []
    for linha in linhas[1:]:
        celulas = linha.find_all("td", recursive=False)
        if len(celulas) < 4:
            continue

        valores = [texto_celula(celula) for celula in celulas]

        descricao = _valor_em(valores, indice_descricao)
        if not descricao:
            continue

        numero = _valor_em(valores, indice_numero) or str(len(itens) + 1)
        itens.append(
            Item(
                numero=numero,
                descricao=descricao,
                unidade=_valor_em(valores, indice_unidade),
                quantidade=parse_numero_br(_valor_em(valores, indice_quantidade)),
                valor_unitario=parse_numero_br(_valor_em(valores, indice_valor)),
            )
        )
    return itens


def _elemento_por_rotulo(soup: BeautifulSoup, rotulo: str) -> Tag | None:
    """Localiza o campo pela ``<label>`` (fallback quando o id muda)."""
    alvo = normalizar(rotulo)
    for label in soup.find_all("label"):
        if normalizar(label.get_text(" ", strip=True)) != alvo:
            continue
        celula = label.find_parent("td")
        if celula is None:
            continue
        campo = celula.find(["input", "textarea"])
        if campo is not None:
            return campo
    return None


def parse_info_gerais(html: str, url: str = "") -> dict[str, Any]:
    """Extrai as informações gerais do processo (aba ``Licitação``)."""
    soup = BeautifulSoup(html, "html.parser")
    dados: dict[str, Any] = {}

    for rotulo, id_elemento in CAMPOS_GERAIS:
        elemento = soup.find(id=id_elemento)
        if elemento is None:
            elemento = _elemento_por_rotulo(soup, rotulo)
        dados[rotulo] = valor_elemento(elemento)

    dados["FIM REC. PROPOSTA"] = parse_data_hora(dados["FIM REC. PROPOSTA"])
    dados["INICIO DISPUTA"] = parse_data_hora(dados["INICIO DISPUTA"])
    dados["FONE PROMOTOR"] = normalizar_telefone(dados["FONE PROMOTOR"])
    dados["OBJETO"] = re.sub(r"\s+", " ", str(dados["OBJETO"])).strip()
    dados["LINK"] = url

    # Edital e processo administrativo são campos diferentes, mas às vezes o
    # site informa só um deles. Nesse caso, o outro repete o valor existente.
    edital = str(dados.get("Nº EDITAL", "") or "").strip()
    processo = str(dados.get("Nº PROC. ADM.", "") or "").strip()
    dados["Nº EDITAL"] = edital or processo
    dados["Nº PROC. ADM."] = processo or edital
    return dados


def parse_painel_lote(html: str, numero_esperado: str = "") -> Lote:
    """Extrai os dados do lote e a lista de itens do painel carregado."""
    soup = BeautifulSoup(html, "html.parser")
    painel = soup.find(id="ProcessBatchItems")
    escopo: Tag | BeautifulSoup = painel if painel is not None else soup

    def campo(id_elemento: str) -> str:
        return valor_elemento(escopo.find(id=id_elemento)).strip()

    lote = Lote(
        numero=campo("Number") or str(numero_esperado or "").strip(),
        titulo=campo("Title"),
        fase=campo("Status"),
        tipo_lote=campo("BidKind"),
        quantidade=parse_numero_br(campo("Quantity")),
        valor_referencia=parse_numero_br(campo("BaseValue")),
        exclusivo_me=campo("IsMeExclusive"),
        local_entrega=campo("DeliveryPlace"),
        garantia=campo("Warranty"),
        detentor_melhor_oferta=campo("WinnerName"),
        melhor_oferta=parse_numero_br(campo("WinnerBidValue")),
    )
    lote.itens = parse_itens(soup)
    return lote


def mesmo_numero(a: Any, b: Any) -> bool:
    """Compara números de lote tolerando formatação (``"1"`` x ``"01"``)."""
    na, nb = normalizar(a), normalizar(b)
    if not na or not nb:
        return False
    if na == nb:
        return True

    # "1" e "01" são o mesmo lote.
    if na.isdigit() and nb.isdigit():
        return int(na) == int(nb)

    digitos_a = re.sub(r"\D", "", na)
    digitos_b = re.sub(r"\D", "", nb)
    return bool(digitos_a) and digitos_a == digitos_b
