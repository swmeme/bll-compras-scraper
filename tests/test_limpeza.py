"""Testes da seleção/remoção de processos antigos da pasta de saída."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from bll_scraper.limpeza import (
    DIAS_PADRAO,
    data_de_encerramento,
    limpar_antigas,
    selecionar_antigas,
)

AGORA = datetime(2026, 12, 7, 12, 0, 0)


def criar_pasta(
    base: Path,
    nome: str,
    fim: datetime | None = None,
    *,
    com_json: bool = True,
    marcador: bool = True,
) -> Path:
    """Cria uma pasta de processo com os arquivos que o app gera."""
    pasta = base / nome
    pasta.mkdir()
    if com_json:
        dados = {"url": "https://bllcompras.com/Process/ProcessView?param1=x", "campos": {}, "lotes": []}
        if fim is not None:
            dados["campos"]["FIM REC. PROPOSTA"] = fim.isoformat()
        (pasta / "processo.json").write_text(
            json.dumps(dados), encoding="utf-8"
        )
    if marcador:
        (pasta / "Licitacao_TESTE.xlsx").write_bytes(b"x")
    return pasta


class TestDataDeEncerramento(unittest.TestCase):
    def test_prefere_o_fim_das_propostas_do_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pasta = criar_pasta(
                base,
                "MUNICIPIO - 1 - 2026-01-01",
                fim=datetime(2026, 12, 1, 10, 30),
            )

            self.assertEqual(
                data_de_encerramento(pasta), datetime(2026, 12, 1, 10, 30)
            )

    def test_json_invalido_cai_para_a_data_da_pasta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pasta = criar_pasta(base, "MUNICIPIO - 1 - 2026-01-15")
            (pasta / "processo.json").write_text(
                '{"campos": {"FIM REC. PROPOSTA": "data invalida"}}',
                encoding="utf-8",
            )

            self.assertEqual(
                data_de_encerramento(pasta), datetime(2026, 1, 15)
            )

    def test_sem_json_usa_a_data_no_fim_do_nome(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pasta = criar_pasta(base, "MUNICIPIO - 1 - 2026-02-03", com_json=False)

            self.assertEqual(
                data_de_encerramento(pasta), datetime(2026, 2, 3)
            )

    def test_sem_json_e_sem_data_retorna_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasta = criar_pasta(Path(tmp), "MUNICIPIO - 1", com_json=False)

            self.assertIsNone(data_de_encerramento(pasta))


class TestSelecionarAntigas(unittest.TestCase):
    def test_seleciona_apenas_quem_passou_de_15_dias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            antiga = criar_pasta(
                base, "ANTIGA - 1 - 2026-11-01", fim=AGORA - timedelta(days=20)
            )
            criar_pasta(base, "RECENTE - 2 - 2026-12-05", fim=AGORA - timedelta(days=2))
            limite = criar_pasta(
                base, "LIMITE - 3 - 2026-11-22", fim=AGORA - timedelta(days=15)
            )

            selecionadas = selecionar_antigas(base, dias=DIAS_PADRAO, agora=AGORA)

            self.assertEqual([item.pasta for item in selecionadas], [antiga])
            self.assertNotIn(limite, [item.pasta for item in selecionadas])

    def test_usa_data_da_pasta_quando_falta_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            antiga = criar_pasta(base, "ANTIGA - 1 - 2026-10-01", com_json=False)

            selecionadas = selecionar_antigas(base, agora=AGORA)

            self.assertEqual(len(selecionadas), 1)
            self.assertEqual(selecionadas[0].pasta, antiga)
            self.assertEqual(selecionadas[0].data, datetime(2026, 10, 1))

    def test_ignora_pasta_sem_marcador_de_processo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            criar_pasta(base, "PASTA QUALQUER - 2026-01-01", com_json=False, marcador=False)

            self.assertEqual(selecionar_antigas(base, agora=AGORA), [])

    def test_ignora_pasta_sem_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            criar_pasta(base, "SEM DATA", com_json=False)

            self.assertEqual(selecionar_antigas(base, agora=AGORA), [])

    def test_ignora_arquivos_soltos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "MUNICIPIO - 1 - 2026-01-01.xlsx").write_bytes(b"x")

            self.assertEqual(selecionar_antigas(base, agora=AGORA), [])

    def test_ordena_da_data_mais_antiga_para_a_mais_recente(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            recente = criar_pasta(base, "B - 2 - 2026-11-20", fim=datetime(2026, 11, 20))
            antiga = criar_pasta(base, "A - 1 - 2026-10-01", fim=datetime(2026, 10, 1))

            selecionadas = selecionar_antigas(base, agora=AGORA)

            self.assertEqual([item.pasta for item in selecionadas], [antiga, recente])

    def test_dias_negativos_sao_rejeitados(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                selecionar_antigas(Path(tmp), dias=-1, agora=AGORA)


class TestLimparAntigas(unittest.TestCase):
    def test_move_somente_as_antigas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            antiga = criar_pasta(base, "ANTIGA - 1 - 2026-10-01", fim=datetime(2026, 10, 1))
            recente = criar_pasta(base, "RECENTE - 2 - 2026-12-06", fim=datetime(2026, 12, 6))
            movidas: list[Path] = []

            resultado = limpar_antigas(
                base, agora=AGORA, mover=lambda pasta: movidas.append(pasta)
            )

            self.assertEqual(movidas, [antiga])
            self.assertEqual(resultado.movidos, [antiga])
            self.assertEqual(resultado.falhas, [])
            self.assertTrue(recente.is_dir())

    def test_registra_falha_ao_mover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            antiga = criar_pasta(base, "ANTIGA - 1 - 2026-10-01", fim=datetime(2026, 10, 1))

            def mover_com_erro(_pasta: Path) -> None:
                raise OSError("sem permissão")

            resultado = limpar_antigas(base, agora=AGORA, mover=mover_com_erro)

            self.assertEqual(resultado.movidos, [])
            self.assertEqual(len(resultado.falhas), 1)
            self.assertEqual(resultado.falhas[0][0], antiga)
            self.assertIn("sem permissão", resultado.falhas[0][1])

    def test_sem_antigas_nao_chama_o_movimento(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            criar_pasta(base, "RECENTE - 1 - 2026-12-06", fim=datetime(2026, 12, 6))
            movidas: list[Path] = []

            resultado = limpar_antigas(
                base, agora=AGORA, mover=lambda pasta: movidas.append(pasta)
            )

            self.assertEqual(movidas, [])
            self.assertEqual(resultado.movidos, [])


if __name__ == "__main__":
    unittest.main()
