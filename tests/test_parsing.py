"""Testes das funções de leitura/limpeza (sem navegador)."""

from __future__ import annotations

import unittest
from datetime import datetime

from bll_scraper.parsing import (
    mapear_colunas,
    mesmo_numero,
    normalizar,
    parse_data_hora,
    parse_info_gerais,
    parse_numero_br,
    parse_painel_lote,
)

HTML_INFORMACOES = """
<html><body>
<table class="table no-padding table-form">
  <tr><td>
    <table>
      <tr>
        <td><label>PROMOTOR</label><input id="Organization" value="MUNICIPIO DE EXEMPLO" /></td>
        <td><label>N&#186; EDITAL</label><input id="Number" value="PE-012-2025" /></td>
        <td><label>N&#186; PROC. ADM.</label><input id="AdmNumber" value="PL-1902001" /></td>
      </tr>
    </table>
  </td></tr>
  <tr><td>
    <table>
      <tr>
        <td><label>FASE</label><input id="Status" value="RECEPÇÃO DE PROPOSTAS" /></td>
        <td><label>FIM REC. PROPOSTA</label><input id="ProposalAnalysisStart" value="24/04/2025 08:00" /></td>
        <td><label>INICIO DISPUTA</label><input id="DisputeStart" value="24/04/2025 09:00" /></td>
      </tr>
    </table>
  </td></tr>
  <tr><td>
    <table>
      <tr>
        <td><label>TIPO DE LANCE</label><input id="DisputeKind" value="MENOR LANCE" /></td>
        <td><label>MODO DE DISPUTA</label><input id="ClosingKind" value="ABERTO E FECHADO" /></td>
      </tr>
    </table>
  </td></tr>
  <tr><td>
    <table>
      <tr>
        <td><label>OBJETO</label><textarea id="ProductOrService">
            Compra de materiais   diversos
        </textarea></td>
      </tr>
    </table>
  </td></tr>
  <tr><td>
    <table>
      <tr>
        <td><label>FONE PROMOTOR</label><input id="OrgPhone" value="(88) 3531-0295" /></td>
        <td><label>E-MAIL PROMOTOR</label><input id="OrgEmail" value="licitacao@exemplo.com" /></td>
      </tr>
    </table>
  </td></tr>
</table>
</body></html>
"""

HTML_PAINEL_LOTE = """
<html><body>
<div id="ProcessViewInfo">
  <table>
    <tr><td>
      <table id="ProcessBatchItems">
        <tr>
          <td><label>Nº</label><input id="Number" value="2" /></td>
          <td><label>FASE:</label><input id="Status" value="HOMOLOGADO" /></td>
          <td><label>TÍTULO</label><input id="Title" value="MATERIAIS DE ESCRITÓRIO" /></td>
        </tr>
        <tr>
          <td><label>TIPO DE LOTE</label><input id="BidKind" value="GLOBAL" /></td>
          <td><label>QUANTIDADE</label><input id="Quantity" value="1" /></td>
          <td><label>VALOR REF.</label><input id="BaseValue" value="4.297,19" /></td>
        </tr>
        <tr>
          <td><label>EXCLUSIVO ME/EPP</label><input id="IsMeExclusive" value="SIM" /></td>
          <td><label>LOCAL DE ENTREGA</label><input id="DeliveryPlace" value="CONFORME EDITAL" /></td>
          <td><label>GARANTIA</label><input id="Warranty" value="12 MESES" /></td>
        </tr>
        <tr>
          <td><label>DETENTOR DA MELHOR OFERTA</label><input id="WinnerName" value="FORNECEDOR LTDA" /></td>
          <td><label>MELHOR OFERTA</label><input id="WinnerBidValue" value="4.200,00" /></td>
        </tr>
      </table>
    </td></tr>
    <tr><td>
      <table class="table table-striped table-defaultsys table-bordered table-data">
        <thead>
          <tr>
            <th>Nº</th><th>Especificação</th><th>Unidade</th><th>Quant.</th>
            <th>Val. Ref.</th><th>Info. Req.</th><th>Arq. Req.</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>6</td><td>BLOCO ADESIVO 76MMX102MM</td><td>Pacote</td>
            <td>88,00</td><td>8,40</td><td></td><td></td>
          </tr>
          <tr>
            <td>7</td><td>BLOCO DE RECADO ADESIVO</td><td>Bloco</td>
            <td>1.000,00</td><td>6,69</td><td></td><td></td>
          </tr>
        </tbody>
      </table>
    </td></tr>
  </table>
</div>
</body></html>
"""


class TestNumeros(unittest.TestCase):
    def test_formato_brasileiro(self) -> None:
        self.assertEqual(parse_numero_br("1.640,16"), 1640.16)
        self.assertEqual(parse_numero_br("4.297,19"), 4297.19)
        self.assertEqual(parse_numero_br("88,00"), 88.0)
        self.assertEqual(parse_numero_br("R$ 646.132,4400"), 646132.44)
        self.assertEqual(parse_numero_br("0,00"), 0.0)

    def test_ponto_decimal(self) -> None:
        self.assertEqual(parse_numero_br("76.36"), 76.36)
        self.assertEqual(parse_numero_br("1.234"), 1234.0)

    def test_invalidos(self) -> None:
        self.assertIsNone(parse_numero_br(""))
        self.assertIsNone(parse_numero_br(None))
        self.assertIsNone(parse_numero_br("N/A"))

    def test_negativo(self) -> None:
        self.assertEqual(parse_numero_br("-12,50"), -12.5)


class TestNormalizacao(unittest.TestCase):
    def test_normalizar(self) -> None:
        self.assertEqual(normalizar("Nº"), "n")
        self.assertEqual(normalizar("Especificação"), "especificacao")
        self.assertEqual(normalizar("  Val.   Ref. "), "val ref")
        self.assertEqual(normalizar("Quant."), "quant")

    def test_mesmo_numero(self) -> None:
        self.assertTrue(mesmo_numero("1", "01"))
        self.assertTrue(mesmo_numero("2", "2"))
        self.assertFalse(mesmo_numero("2", "3"))

    def test_mapear_colunas(self) -> None:
        mapa = mapear_colunas(["Nº", "Especificação", "Unidade", "Quant.", "Val. Ref."])
        self.assertEqual(mapa["numero"], 0)
        self.assertEqual(mapa["descricao"], 1)
        self.assertEqual(mapa["unidade"], 2)
        self.assertEqual(mapa["quantidade"], 3)
        self.assertEqual(mapa["valor"], 4)


class TestDatas(unittest.TestCase):
    def test_data_hora(self) -> None:
        self.assertEqual(
            parse_data_hora("22/04/2025 08:00"),
            datetime(2025, 4, 22, 8, 0),
        )
        self.assertEqual(parse_data_hora(""), "")

    def test_data_desconhecida(self) -> None:
        self.assertEqual(parse_data_hora("A DEFINIR"), "A DEFINIR")


class TestInformacoesGerais(unittest.TestCase):
    def test_extrai_campos(self) -> None:
        dados = parse_info_gerais(HTML_INFORMACOES, url="https://bllcompras.com/Process/ProcessView?param1=x")

        self.assertEqual(dados["PROMOTOR"], "MUNICIPIO DE EXEMPLO")
        self.assertEqual(dados["Nº EDITAL"], "PE-012-2025")
        self.assertEqual(dados["Nº PROC. ADM."], "PL-1902001")
        self.assertEqual(dados["FASE"], "RECEPÇÃO DE PROPOSTAS")
        self.assertEqual(dados["FIM REC. PROPOSTA"], datetime(2025, 4, 24, 8, 0))
        self.assertEqual(dados["INICIO DISPUTA"], datetime(2025, 4, 24, 9, 0))
        self.assertEqual(dados["TIPO DE LANCE"], "MENOR LANCE")
        self.assertEqual(dados["MODO DE DISPUTA"], "ABERTO E FECHADO")
        self.assertEqual(dados["OBJETO"], "Compra de materiais diversos")
        self.assertEqual(dados["FONE PROMOTOR"], 8835310295)
        self.assertEqual(dados["E-MAIL PROMOTOR"], "licitacao@exemplo.com")
        self.assertIn("ProcessView", dados["LINK"])

    def test_numero_administrativo_repete_edital_quando_falta(self) -> None:
        html = (
            '<table><tr><td><label>Nº EDITAL</label>'
            '<input id="Number" value="PE-077/2026" /></td></tr></table>'
        )
        dados = parse_info_gerais(html)

        self.assertEqual(dados["Nº EDITAL"], "PE-077/2026")
        self.assertEqual(dados["Nº PROC. ADM."], "PE-077/2026")

    def test_edital_repete_numero_administrativo_quando_falta(self) -> None:
        html = (
            '<table><tr><td><label>Nº PROC. ADM.</label>'
            '<input id="AdmNumber" value="2026.01.0001" /></td></tr></table>'
        )
        dados = parse_info_gerais(html)

        self.assertEqual(dados["Nº EDITAL"], "2026.01.0001")
        self.assertEqual(dados["Nº PROC. ADM."], "2026.01.0001")


class TestPainelLote(unittest.TestCase):
    def test_extrai_lote_e_itens(self) -> None:
        lote = parse_painel_lote(HTML_PAINEL_LOTE)

        self.assertEqual(lote.numero, "2")
        self.assertEqual(lote.titulo, "MATERIAIS DE ESCRITÓRIO")
        self.assertEqual(lote.fase, "HOMOLOGADO")
        self.assertEqual(lote.tipo_lote, "GLOBAL")
        self.assertEqual(lote.quantidade, 1.0)
        self.assertEqual(lote.valor_referencia, 4297.19)
        self.assertEqual(lote.exclusivo_me, "SIM")
        self.assertEqual(lote.local_entrega, "CONFORME EDITAL")
        self.assertEqual(lote.garantia, "12 MESES")
        self.assertEqual(lote.detentor_melhor_oferta, "FORNECEDOR LTDA")
        self.assertEqual(lote.melhor_oferta, 4200.0)

        self.assertEqual(len(lote.itens), 2)
        primeiro = lote.itens[0]
        self.assertEqual(primeiro.numero, "6")
        self.assertEqual(primeiro.descricao, "BLOCO ADESIVO 76MMX102MM")
        self.assertEqual(primeiro.unidade, "Pacote")
        self.assertEqual(primeiro.quantidade, 88.0)
        self.assertEqual(primeiro.valor_unitario, 8.40)
        self.assertEqual(primeiro.valor_total, 739.20)

        segundo = lote.itens[1]
        self.assertEqual(segundo.quantidade, 1000.0)
        self.assertEqual(segundo.valor_total, 6690.0)

    def test_lote_sem_itens(self) -> None:
        html = HTML_PAINEL_LOTE.split("<table class=\"table table-striped")[0] + "</table></div></body></html>"
        lote = parse_painel_lote(html)
        self.assertEqual(lote.itens, [])


if __name__ == "__main__":
    unittest.main()
