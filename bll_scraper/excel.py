"""Geração da planilha Excel no formato usado para montar as propostas."""

from __future__ import annotations

import logging
import math
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .models import Processo
from .nomes import limpar_nome
from .parsing import CABECALHO_GERAL, CABECALHO_ITENS

logger = logging.getLogger("bll_scraper")

AZUL = "1F4E78"

# A coluna C da aba "Licitação" guarda o Nº PROC. ADM. (informações gerais) e a
# descrição dos itens (bloco de itens); por isso é larga e com texto quebrado.
_LARGURA_DESCRICAO = 50
_LARGURA_DESCRICAO_DADOS = 80

_FONTE_CABECALHO = Font(bold=True, color="FFFFFF", size=11)
_FONTE_NEGRITO = Font(bold=True)
_PREENCHIMENTO_CABECALHO = PatternFill("solid", start_color=AZUL, end_color=AZUL)
_ALINHAMENTO_CABECALHO = Alignment(horizontal="center", vertical="center", wrap_text=True)
_ALINHAMENTO_TOPO = Alignment(vertical="top", wrap_text=False)
_ALINHAMENTO_ENVOLVENDO = Alignment(vertical="top", wrap_text=True)
_ALINHAMENTO_CENTRO = Alignment(horizontal="center", vertical="center")

_BORDA_FINA = Border(
    left=Side(style="thin", color="BFBFBF"),
    right=Side(style="thin", color="BFBFBF"),
    top=Side(style="thin", color="BFBFBF"),
    bottom=Side(style="thin", color="BFBFBF"),
)


def _estilizar_cabecalho(celula) -> None:
    celula.font = _FONTE_CABECALHO
    celula.fill = _PREENCHIMENTO_CABECALHO
    celula.alignment = _ALINHAMENTO_CABECALHO
    celula.border = _BORDA_FINA


def _estilizar_celula(celula, alinhamento: Alignment = _ALINHAMENTO_TOPO) -> None:
    celula.alignment = alinhamento
    celula.border = _BORDA_FINA


def _escrever_celula(ws: Worksheet, linha: int, coluna: int, valor: object):
    """Escreve o valor garantindo que texto do site não vire fórmula.

    O openpyxl interpreta texto que começa com ``=`` como fórmula. Forçando o
    tipo ``s`` (string) o conteúdo aparece como texto, como deve ser.
    """
    celula = ws.cell(row=linha, column=coluna, value=valor)
    if isinstance(valor, str):
        celula.data_type = "s"
    return celula


def _valor_int_ou_texto(valor: str) -> int | str:
    """Número do item como inteiro quando possível (igual à planilha-modelo)."""
    texto = str(valor).strip()
    if texto.isdigit():
        return int(texto)
    return texto


def _altura_do_texto(texto: str, largura: float, maximo: int = 320) -> int:
    """Altura aproximada para o texto quebrado em várias linhas.

    O Excel não recalcula a altura ao abrir um arquivo gerado, então a altura é
    estimada pela quantidade de caracteres que cabem na largura da coluna.
    """
    linhas = max(1, math.ceil(len(str(texto or "")) / max(largura * 1.1, 10)))
    return min(maximo, max(16, linhas * 14))


def _caminho_da_planilha(pasta: Path, nome_base: str) -> Path:
    """Reaproveita o nome do processo e apaga versões repetidas da planilha.

    A pasta é sempre de um único processo, então qualquer ``Licitacao_*.xlsx``
    ali dentro é uma versão antiga (por exemplo, ``..._2.xlsx``).
    """
    caminho = pasta / f"{nome_base}.xlsx"
    for antigo in pasta.glob("Licitacao_*.xlsx"):
        if antigo.name == caminho.name:
            continue
        try:
            antigo.unlink()
            logger.info("Planilha repetida removida: %s", antigo.name)
        except OSError as exc:
            logger.warning("Não foi possível remover %s: %s", antigo.name, exc)
    return caminho


def _escrever_informacoes_gerais(ws: Worksheet, processo: Processo) -> None:
    for coluna, titulo in enumerate(CABECALHO_GERAL, start=1):
        celula = ws.cell(row=1, column=coluna, value=titulo)
        _estilizar_cabecalho(celula)

    for coluna, titulo in enumerate(CABECALHO_GERAL, start=1):
        valor = processo.campos.get(titulo, "")
        celula = _escrever_celula(ws, 2, coluna, valor)
        envolver = titulo in {"OBJETO", "LINK"}
        _estilizar_celula(celula, _ALINHAMENTO_ENVOLVENDO if envolver else _ALINHAMENTO_TOPO)
        if isinstance(valor, datetime):
            celula.number_format = "dd/mm/yyyy hh:mm"

    larguras = {
        "A": 18,  # PROMOTOR
        "B": 16,  # Nº EDITAL
        "C": _LARGURA_DESCRICAO,  # Nº PROC. ADM. / DESCRIÇÃO dos itens
        "D": 20,  # FASE / UND
        "E": 18,  # FIM REC. PROPOSTA
        "F": 18,  # INICIO DISPUTA
        "G": 18,  # TIPO DE LANCE
        "H": 20,  # MODO DE DISPUTA
        "I": 60,  # OBJETO
        "J": 18,  # FONE PROMOTOR
        "K": 30,  # E-MAIL PROMOTOR
        "L": 50,  # LINK
    }
    for coluna, largura in larguras.items():
        ws.column_dimensions[coluna].width = largura
    ws.row_dimensions[1].height = 30
    # Altura extra para o objeto completo ficar legível.
    ws.row_dimensions[2].height = 100


def _escrever_itens(ws: Worksheet, processo: Processo) -> int | None:
    """Escreve o bloco de itens; devolve a última linha usada."""
    linha_cabecalho = 4
    for coluna, titulo in enumerate(CABECALHO_ITENS, start=1):
        celula = ws.cell(row=linha_cabecalho, column=coluna, value=titulo)
        _estilizar_cabecalho(celula)
    ws.row_dimensions[linha_cabecalho].height = 24

    linha = linha_cabecalho + 1
    if processo.total_itens == 0:
        ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=8)
        celula = ws.cell(row=linha, column=1, value="Nenhum item encontrado neste processo.")
        celula.font = Font(italic=True, color="808080")
        _estilizar_celula(celula)
        return None

    for lote in processo.lotes:
        if not lote.itens:
            continue
        primeira_linha_lote = linha

        for item in lote.itens:
            _escrever_celula(ws, linha, 1, lote.numero)
            _escrever_celula(ws, linha, 2, _valor_int_ou_texto(item.numero))
            _escrever_celula(ws, linha, 3, item.descricao)
            _escrever_celula(ws, linha, 4, item.unidade)
            ws.cell(row=linha, column=5, value=item.quantidade)
            ws.cell(row=linha, column=6, value=None)  # MARCA: preenchimento manual
            ws.cell(row=linha, column=7, value=item.valor_unitario)
            ws.cell(row=linha, column=8, value=f"=G{linha}*E{linha}")

            for coluna in range(1, 9):
                _estilizar_celula(ws.cell(row=linha, column=coluna))

            # A descrição é longa: quebra em várias linhas e ajusta a altura.
            ws.cell(row=linha, column=3).alignment = _ALINHAMENTO_ENVOLVENDO
            ws.row_dimensions[linha].height = _altura_do_texto(
                item.descricao, _LARGURA_DESCRICAO
            )
            ws.cell(row=linha, column=1).alignment = _ALINHAMENTO_CENTRO
            ws.cell(row=linha, column=2).alignment = _ALINHAMENTO_CENTRO
            ws.cell(row=linha, column=4).alignment = _ALINHAMENTO_CENTRO
            ws.cell(row=linha, column=5).number_format = "#,##0.##"
            ws.cell(row=linha, column=7).number_format = 'R$ #,##0.00'
            ws.cell(row=linha, column=8).number_format = 'R$ #,##0.00'
            linha += 1

        # Como na planilha-modelo, o número do lote ocupa todas as linhas dele.
        if linha - 1 > primeira_linha_lote:
            ws.merge_cells(
                start_row=primeira_linha_lote,
                start_column=1,
                end_row=linha - 1,
                end_column=1,
            )
            ws.cell(row=primeira_linha_lote, column=1).alignment = _ALINHAMENTO_CENTRO

    ultima_linha_item = linha - 1

    # Linha final de total (mesmo layout do modelo: A:F e G:H mesclados).
    ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=6)
    celula_rotulo = ws.cell(row=linha, column=1, value="VALOR TOTAL:")
    celula_rotulo.font = _FONTE_NEGRITO
    celula_rotulo.alignment = Alignment(horizontal="right", vertical="center")

    ws.merge_cells(start_row=linha, start_column=7, end_row=linha, end_column=8)
    celula_total = ws.cell(row=linha, column=7, value=f"=SUM(H5:H{ultima_linha_item})")
    celula_total.font = _FONTE_NEGRITO
    celula_total.number_format = 'R$ #,##0.00'
    celula_total.alignment = Alignment(horizontal="right", vertical="center")

    for coluna in range(1, 9):
        _estilizar_celula(ws.cell(row=linha, column=coluna))
    ws.row_dimensions[linha].height = 22
    return linha


def _escrever_aba_dados(wb: Workbook, processo: Processo) -> None:
    """Aba plana (sem mesclagens) para filtros, conferência e tabelas dinâmicas."""
    ws = wb.create_sheet("Itens (dados)")
    cabecalhos = [
        "LOTE",
        "TÍTULO DO LOTE",
        "ITEM",
        "DESCRIÇÃO",
        "UND",
        "QTD",
        "VALOR REF.",
        "TOTAL REF.",
    ]
    for coluna, titulo in enumerate(cabecalhos, start=1):
        _estilizar_cabecalho(ws.cell(row=1, column=coluna, value=titulo))

    linha = 2
    for lote in processo.lotes:
        for item in lote.itens:
            valores = [
                lote.numero,
                lote.titulo,
                _valor_int_ou_texto(item.numero),
                item.descricao,
                item.unidade,
                item.quantidade,
                item.valor_unitario,
                item.valor_total,
            ]
            for coluna, valor in enumerate(valores, start=1):
                celula = _escrever_celula(ws, linha, coluna, valor)
                _estilizar_celula(celula)
            # Descrição com texto quebrado, como na aba principal.
            ws.cell(row=linha, column=4).alignment = _ALINHAMENTO_ENVOLVENDO
            ws.row_dimensions[linha].height = _altura_do_texto(
                item.descricao, _LARGURA_DESCRICAO_DADOS
            )
            ws.cell(row=linha, column=1).alignment = _ALINHAMENTO_CENTRO
            ws.cell(row=linha, column=3).alignment = _ALINHAMENTO_CENTRO
            ws.cell(row=linha, column=5).alignment = _ALINHAMENTO_CENTRO
            ws.cell(row=linha, column=6).number_format = "#,##0.##"
            ws.cell(row=linha, column=7).number_format = 'R$ #,##0.00'
            ws.cell(row=linha, column=8).number_format = 'R$ #,##0.00'
            linha += 1

    larguras = [10, 45, 10, _LARGURA_DESCRICAO_DADOS, 10, 12, 16, 18]
    for indice, largura in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(indice)].width = largura
    ws.freeze_panes = "A2"
    if linha > 2:
        ws.auto_filter.ref = f"A1:H{linha - 1}"


def _escrever_aba_lotes(wb: Workbook, processo: Processo) -> None:
    ws = wb.create_sheet("Lotes")
    cabecalhos = [
        "Nº",
        "TÍTULO",
        "FASE",
        "TIPO DE LOTE",
        "QUANTIDADE",
        "VALOR REF.",
        "EXCLUSIVO ME/EPP",
        "LOCAL DE ENTREGA",
        "GARANTIA",
        "DETENTOR DA MELHOR OFERTA",
        "MELHOR OFERTA",
        "ITENS",
    ]
    for coluna, titulo in enumerate(cabecalhos, start=1):
        _estilizar_cabecalho(ws.cell(row=1, column=coluna, value=titulo))

    for linha, lote in enumerate(processo.lotes, start=2):
        valores = [
            lote.numero,
            lote.titulo,
            lote.fase,
            lote.tipo_lote,
            lote.quantidade,
            lote.valor_referencia,
            lote.exclusivo_me,
            lote.local_entrega,
            lote.garantia,
            lote.detentor_melhor_oferta,
            lote.melhor_oferta,
            len(lote.itens),
        ]
        for coluna, valor in enumerate(valores, start=1):
            celula = _escrever_celula(ws, linha, coluna, valor)
            _estilizar_celula(celula)
        ws.cell(row=linha, column=1).alignment = _ALINHAMENTO_CENTRO
        ws.cell(row=linha, column=5).number_format = "#,##0.##"
        ws.cell(row=linha, column=6).number_format = 'R$ #,##0.00'
        ws.cell(row=linha, column=11).number_format = 'R$ #,##0.00'
        ws.cell(row=linha, column=12).alignment = _ALINHAMENTO_CENTRO

    larguras = [8, 45, 22, 16, 12, 16, 16, 24, 20, 40, 16, 8]
    for indice, largura in enumerate(larguras, start=1):
        ws.column_dimensions[get_column_letter(indice)].width = largura
    ws.freeze_panes = "A2"
    if processo.lotes:
        ws.auto_filter.ref = f"A1:L{len(processo.lotes) + 1}"


def salvar_excel(
    processo: Processo,
    pasta_saida: str | Path = "saida",
    nome_arquivo: str | None = None,
) -> Path:
    """Cria e salva a planilha; devolve o caminho completo do arquivo."""
    pasta = Path(pasta_saida)
    pasta.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Licitação"

    _escrever_informacoes_gerais(ws, processo)
    _escrever_itens(ws, processo)
    _escrever_aba_dados(wb, processo)
    _escrever_aba_lotes(wb, processo)

    ws.freeze_panes = "A5"

    if nome_arquivo:
        nome_base = limpar_nome(Path(nome_arquivo).stem, 120)
    else:
        promotor = limpar_nome(processo.promotor, 40)
        edital = limpar_nome(processo.numero_edital, 20)
        data = processo.extraido_em.strftime("%Y%m%d")
        nome_base = f"Licitacao_{promotor}_{edital}_{data}"

    caminho = _caminho_da_planilha(pasta, nome_base)
    wb.save(caminho)
    return caminho
