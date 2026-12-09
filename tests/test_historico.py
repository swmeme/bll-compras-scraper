"""Testes do histórico de buscas (sem abrir navegador nem acessar o site)."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from bll_scraper.editais import Edital
from bll_scraper.historico import (
    ARQUIVO,
    SITUACAO_IGNORADO,
    carregar,
    chave_processo,
    contar_situacoes,
    marcar_ignorado,
    preencher_datas,
    registrar_busca,
    registrar_datas,
    registrar_planilha,
    situacoes_editais,
)
from bll_scraper.models import Processo


def _edital(
    numero: str,
    promotor: str = "MUNICIPIO DE EXEMPLO",
    fim: datetime | None = None,
) -> Edital:
    return Edital(
        url=f"https://bllcompras.com/Process/ProcessView?param1={numero}",
        promotor=promotor,
        numero=numero,
        disputa=datetime(2026, 11, 19, 10, 0),
        fim_propostas=fim,
    )


class HistoricoTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sem_arquivo_devolve_vazio(self) -> None:
        self.assertEqual(carregar(self.pasta), {})

    def test_primeira_busca_tudo_novo_depois_tudo_conhecido(self) -> None:
        editais = [_edital("1/2026"), _edital("2/2026")]

        novos, conhecidos = registrar_busca(self.pasta, editais)
        self.assertEqual((len(novos), len(conhecidos)), (2, 0))

        # A mesma lista em uma nova busca não é mais novidade.
        novos, conhecidos = registrar_busca(self.pasta, editais)
        self.assertEqual((len(novos), len(conhecidos)), (0, 2))

        # Um processo que apareceu depois é o único marcado como novo.
        novos, conhecidos = registrar_busca(
            self.pasta, [*editais, _edital("3/2026")]
        )
        self.assertEqual([edital.numero for edital in novos], ["3/2026"])
        self.assertEqual(len(conhecidos), 2)

        self.assertTrue((self.pasta / ARQUIVO).is_file())

    def test_mesmo_processo_com_link_novo_continua_conhecido(self) -> None:
        registrar_busca(self.pasta, [_edital("1/2026")])
        # O token do link muda a cada consulta; promotor + número não.
        outro_link = Edital(
            url="https://bllcompras.com/Process/ProcessView?param1=token-novo",
            promotor="MUNICIPIO DE EXEMPLO",
            numero="1/2026",
        )

        novos, conhecidos = registrar_busca(self.pasta, [outro_link])

        self.assertEqual(novos, [])
        self.assertEqual(len(conhecidos), 1)

    def test_chave_ignora_acentos_e_caixa(self) -> None:
        self.assertEqual(
            chave_processo("MUNICÍPIO DE SÃO JOSÉ", "PE-01/2026"),
            chave_processo("municipio de sao jose", "pe-01/2026"),
        )

    def test_registrar_planilha_devolve_caminho_antigo(self) -> None:
        processo = Processo(
            url="https://bllcompras.com/Process/ProcessView?param1=x",
            campos={"PROMOTOR": "MUNICIPIO DE EXEMPLO", "Nº EDITAL": "1/2026"},
        )
        antigo = self.pasta / "OLD" / "Licitacao.xlsx"
        atual = self.pasta / "NEW" / "Licitacao.xlsx"

        self.assertIsNone(registrar_planilha(self.pasta, processo, antigo))
        self.assertEqual(
            registrar_planilha(self.pasta, processo, atual), antigo.resolve()
        )
        self.assertIsNone(registrar_planilha(self.pasta, processo, atual))

    def test_arquivo_invalido_nao_quebra(self) -> None:
        (self.pasta / ARQUIVO).write_text("{isso não é json", encoding="utf-8")
        self.assertEqual(carregar(self.pasta), {})

    def test_guarda_e_reaproveita_o_fim_das_propostas(self) -> None:
        fim = datetime(2026, 11, 24, 7, 0)
        registrar_busca(self.pasta, [_edital("1/2026", fim=fim)])

        registro = carregar(self.pasta)[chave_processo("MUNICIPIO DE EXEMPLO", "1/2026")]
        self.assertEqual(registro["fim_propostas"], "2026-11-24T07:00")

        # Numa nova busca o edital (mesmo sem a data) recebe a data do histórico.
        preenchido = preencher_datas(self.pasta, [_edital("1/2026")])[0]
        self.assertEqual(preenchido.fim_propostas, fim)

    def test_registrar_datas_preenche_registros_existentes(self) -> None:
        edital = _edital("1/2026")
        registrar_busca(self.pasta, [edital])
        fim = datetime(2026, 12, 1, 9, 30)

        registrar_datas(self.pasta, {chave_processo(edital.promotor, edital.numero): fim})

        preenchido = preencher_datas(self.pasta, [edital])[0]
        self.assertEqual(preenchido.fim_propostas, fim)

    def test_situacoes_novo_pendente_e_extraido(self) -> None:
        novo = _edital("1/2026")
        pendente = _edital("2/2026")
        extraido = _edital("3/2026")
        registrar_busca(self.pasta, [pendente, extraido])

        arquivo = self.pasta / "Licitacao_3.xlsx"
        arquivo.write_bytes(b"x")
        processo = Processo(
            url=extraido.url,
            campos={"PROMOTOR": extraido.promotor, "Nº EDITAL": extraido.numero},
        )
        registrar_planilha(self.pasta, processo, arquivo)

        situacoes = situacoes_editais(self.pasta, [novo, pendente, extraido])

        self.assertEqual(
            situacoes[chave_processo(novo.promotor, novo.numero)], "novo"
        )
        self.assertEqual(
            situacoes[chave_processo(pendente.promotor, pendente.numero)],
            "pendente",
        )
        self.assertEqual(
            situacoes[chave_processo(extraido.promotor, extraido.numero)],
            "extraido",
        )
        self.assertEqual(
            contar_situacoes(situacoes),
            {"novo": 1, "pendente": 1, "extraido": 1, "ignorado": 0},
        )

    def test_descartar_e_reativar_processo(self) -> None:
        edital = _edital("1/2026")
        registrar_busca(self.pasta, [edital])
        chave = chave_processo(edital.promotor, edital.numero)

        marcar_ignorado(self.pasta, chave, True)
        self.assertEqual(
            situacoes_editais(self.pasta, [edital])[chave],
            SITUACAO_IGNORADO,
        )

        marcar_ignorado(self.pasta, chave, False)
        self.assertEqual(
            situacoes_editais(self.pasta, [edital])[chave],
            "pendente",
        )

    def test_planilha_apagada_volta_a_pendente(self) -> None:
        edital = _edital("1/2026")
        registrar_busca(self.pasta, [edital])
        arquivo = self.pasta / "Licitacao_1.xlsx"
        arquivo.write_bytes(b"x")
        processo = Processo(
            url=edital.url,
            campos={"PROMOTOR": edital.promotor, "Nº EDITAL": edital.numero},
        )
        registrar_planilha(self.pasta, processo, arquivo)
        arquivo.unlink()

        situacoes = situacoes_editais(self.pasta, [edital])

        self.assertEqual(
            situacoes[chave_processo(edital.promotor, edital.numero)],
            "pendente",
        )


if __name__ == "__main__":
    unittest.main()
