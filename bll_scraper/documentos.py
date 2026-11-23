"""Geração da proposta e das declarações em Word a partir dos modelos."""

from __future__ import annotations

import copy
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from docx import Document
from docx.table import Table, _Cell, _Row
from num2words import num2words

from .empresa import Empresa
from .models import Item, Lote, Processo
from .nomes import limpar_nome

MESES = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)

PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


@dataclass
class ItemProposta:
    """Item escolhido para a proposta, com o preço e a marca informados."""

    lote: Lote
    item: Item
    valor_unitario: float
    marca: str = ""

    @property
    def total(self) -> float:
        return round((self.item.quantidade or 0) * self.valor_unitario, 2)


def _pasta_modelos() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "recursos" / "modelos"


def _limpar_paragrafo(par):
    """Remove runs e hyperlinks, devolvendo o formato do primeiro run."""
    formato = None
    for run in par.runs:
        if run._r.rPr is not None:
            formato = copy.deepcopy(run._r.rPr)
            break
    for filho in list(par._p):
        if filho.tag.endswith("}r") or filho.tag.endswith("}hyperlink"):
            par._p.remove(filho)
    return formato


def _adicionar_run(par, texto: str, formato, negrito: bool) -> None:
    if not texto:
        return
    run = par.add_run(texto)
    if formato is not None:
        run._r.insert(0, copy.deepcopy(formato))
    run.bold = negrito


def _definir_texto(par, texto: str, negrito: bool = False) -> None:
    """Troca todo o texto do parágrafo, inclusive dentro de hyperlinks."""
    formato = _limpar_paragrafo(par)
    _adicionar_run(par, texto, formato, negrito)


def _celulas_unicas(tabela: Table):
    for tc in tabela._tbl.iter_tcs():
        yield _Cell(tc, tabela)


def _substituir_no_documento(doc: Document, dados: dict[str, str]) -> None:
    def trocar(par) -> None:
        texto = par.text
        if "{{" not in texto:
            return

        formato = _limpar_paragrafo(par)
        for indice, parte in enumerate(PLACEHOLDER.split(texto)):
            if not parte:
                continue
            if indice % 2 == 0:  # texto fixo
                _adicionar_run(par, parte, formato, negrito=False)
            else:  # campo mutável
                valor = dados.get(parte) or "{{" + parte + "}}"
                _adicionar_run(par, valor, formato, negrito=True)

    for par in doc.paragraphs:
        trocar(par)
    for tabela in doc.tables:
        for celula in _celulas_unicas(tabela):
            for par in celula.paragraphs:
                trocar(par)


def _moeda(valor: float) -> str:
    texto = f"{valor:,.2f}"
    return "R$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _quantidade(valor: float | None) -> str:
    if valor is None:
        return ""
    numero = Decimal(str(valor)).normalize()
    texto = format(numero, "f")
    return texto.replace(".", ",")


def _extenso(valor: float) -> str:
    reais = int(valor)
    centavos = int(round((valor - reais) * 100))
    texto = num2words(reais, lang="pt_BR")
    texto += " real" if reais == 1 else " reais"
    if centavos:
        texto += " e " + num2words(centavos, lang="pt_BR")
        texto += " centavo" if centavos == 1 else " centavos"
    return texto


def _local_data(empresa: Empresa, data: datetime) -> str:
    return (
        f"{empresa.cidade} ({empresa.uf}), {data.day} de "
        f"{MESES[data.month - 1]} de {data.year}"
    )


def _contexto(
    processo: Processo,
    empresa: Empresa,
    modalidade: str,
    data: datetime,
    validade_dias: int | None,
) -> dict[str, str]:
    campos = processo.campos
    edital = str(campos.get("Nº EDITAL", "") or "").strip()
    processo_adm = str(campos.get("Nº PROC. ADM.", "") or "").strip() or edital
    promotor = processo.promotor or "ÓRGÃO PROMOTOR"
    return {
        "DESTINATARIO": f"À COMISSÃO DE LICITAÇÃO – {promotor}",
        "MODALIDADE": modalidade.strip().upper(),
        "NUMERO_EDITAL": edital or "—",
        "NUMERO_PROCESSO": processo_adm or "—",
        "OBJETO": str(campos.get("OBJETO", "") or "").strip() or "—",
        "PROMOTOR": promotor,
        "RAZAO_SOCIAL": empresa.razao_social,
        "CNPJ": empresa.cnpj,
        "ENDERECO_COMPLETO": empresa.endereco_completo,
        "CIDADE": empresa.cidade,
        "UF": empresa.uf,
        "INSCRICAO_MUNICIPAL": empresa.inscricao_municipal,
        "TELEFONE_1": empresa.telefone_1,
        "TELEFONE_2": empresa.telefone_2,
        "TELEFONE_3": empresa.telefone_3,
        "EMAIL": empresa.email,
        "BANCO": empresa.banco,
        "AGENCIA": empresa.agencia,
        "CONTA": empresa.conta,
        "REPRESENTANTE_NOME": empresa.representante_nome,
        "REPRESENTANTE_CPF": empresa.representante_cpf,
        "REPRESENTANTE_CARGO": empresa.representante_cargo,
        "REPRESENTANTE_DESCRICAO": empresa.descricao_representante,
        "LOCAL_DATA": _local_data(empresa, data),
        "VALIDADE_DIAS": str(validade_dias or empresa.validade_dias),
    }


def _itens_da_proposta(
    lotes: list[Lote],
    valores: dict[tuple[str, str], tuple[float, str]],
) -> list[ItemProposta]:
    itens: list[ItemProposta] = []
    for lote in lotes:
        for item in lote.itens:
            escolhido = valores.get((lote.numero, item.numero))
            if escolhido is None:
                raise ValueError(
                    f"Informe o valor do item {item.numero} do lote {lote.numero}."
                )
            valor, marca = escolhido
            if valor <= 0:
                raise ValueError(
                    f"O valor do item {item.numero} do lote {lote.numero} "
                    "precisa ser maior que zero."
                )
            itens.append(ItemProposta(lote, item, valor, marca))
    return itens


def _tabela_de_itens(doc: Document) -> Table:
    for tabela in doc.tables:
        cabecalho = [celula.text.strip() for celula in tabela.rows[0].cells]
        if "LOTE" in cabecalho and "ITEM" in cabecalho:
            return tabela
    raise ValueError("Tabela de itens não encontrada no modelo da proposta.")


def _preencher_tabela(tabela: Table, itens: list[ItemProposta]) -> None:
    modelo = tabela.rows[1]._tr
    total = tabela.rows[-1]._tr

    for item in itens:
        linha = copy.deepcopy(modelo)
        total.addprevious(linha)
        valores = [
            item.lote.numero,
            item.item.numero,
            item.item.descricao,
            item.item.unidade,
            _quantidade(item.item.quantidade),
            item.marca,
            _moeda(item.valor_unitario),
            _moeda(item.total),
        ]
        for celula, texto in zip(_Row(linha, tabela).cells, valores):
            _definir_texto(celula.paragraphs[0], texto, negrito=True)

    tabela._tbl.remove(modelo)


def _nome_arquivo(prefixo: str, processo: Processo, data: datetime) -> str:
    promotor = limpar_nome(processo.promotor, 40, "SEM_PROMOTOR")
    edital = limpar_nome(processo.numero_edital, 20, "SEM_EDITAL")
    return f"{prefixo}_{promotor}_{edital}_{data:%Y%m%d}.docx"


def gerar_documentos(
    processo: Processo,
    lotes: list[Lote],
    valores: dict[tuple[str, str], tuple[float, str]],
    empresa: Empresa,
    pasta_saida: str | Path,
    *,
    modalidade: str = "PREGÃO ELETRÔNICO",
    validade_dias: int | None = None,
    data: datetime | None = None,
) -> tuple[Path, Path]:
    """Gera a proposta e as declarações apenas com os lotes escolhidos.

    ``valores`` usa a chave ``(numero_do_lote, numero_do_item)`` e guarda
    ``(valor_unitario, marca)``.
    """
    if not lotes:
        raise ValueError("Selecione pelo menos um lote.")
    itens = _itens_da_proposta(lotes, valores)
    if not itens:
        raise ValueError("Os lotes escolhidos não possuem itens.")

    data = data or datetime.now()
    pasta = Path(pasta_saida)
    pasta.mkdir(parents=True, exist_ok=True)
    contexto = _contexto(processo, empresa, modalidade, data, validade_dias)
    total = round(sum(item.total for item in itens), 2)
    contexto["VALOR_TOTAL"] = _moeda(total)
    contexto["VALOR_GLOBAL"] = _moeda(total)
    contexto["VALOR_EXTENSO"] = _extenso(total)

    proposta = Document(_pasta_modelos() / "proposta.docx")
    _preencher_tabela(_tabela_de_itens(proposta), itens)
    _substituir_no_documento(proposta, contexto)
    caminho_proposta = pasta / _nome_arquivo("Proposta", processo, data)
    proposta.save(caminho_proposta)

    declaracoes = Document(_pasta_modelos() / "declaracoes.docx")
    _substituir_no_documento(declaracoes, contexto)
    caminho_declaracoes = pasta / _nome_arquivo("Declaracoes", processo, data)
    declaracoes.save(caminho_declaracoes)

    return caminho_proposta, caminho_declaracoes
