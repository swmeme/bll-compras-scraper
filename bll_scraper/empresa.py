"""Dados da empresa usados na proposta e nas declarações."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

ARQUIVO_PADRAO = Path(os.getenv("APPDATA") or Path.home()) / "BLLCompras" / "empresa.json"


@dataclass
class Empresa:
    razao_social: str = "CAEC - Comercio e Serviços em Equipamentos Hospitalar Ltda - ME"
    cnpj: str = "07.501.263/0001-23"
    endereco: str = "Rua Francisco Trajano, 319 – Timbu"
    cidade: str = "Eusébio"
    uf: str = "CE"
    cep: str = "61760-000"
    inscricao_municipal: str = "61980404"
    telefone_1: str = "(85) 9 8892-5950"
    telefone_2: str = "(85) 9 9919-2259"
    telefone_3: str = "(85) 99607-2611"
    email: str = "humbertosx@yahoo.com.br"
    banco: str = "BANCO DO BRASIL - 001"
    agencia: str = "3589-0"
    conta: str = "3037-6"
    representante_nome: str = "Humberto da Silva Xavier"
    representante_cpf: str = "410.266.323-15"
    representante_rg: str = "2000002262925 – SSPDS – CE"
    representante_cargo: str = "Sócio-Diretor"
    representante_nacionalidade: str = "brasileiro"
    representante_estado_civil: str = "casado"
    representante_endereco: str = (
        "Av. Francisco Ferreira da Silva, 765, Mangabeira, Eusébio, CE, CEP 61778-350"
    )
    validade_dias: int = 60

    @property
    def endereco_completo(self) -> str:
        return f"{self.endereco} – {self.cidade} – {self.uf} – CEP {self.cep}"

    @property
    def descricao_representante(self) -> str:
        return (
            f"{self.representante_nome}, {self.representante_nacionalidade}, "
            f"{self.representante_estado_civil}, residente em {self.representante_endereco}, "
            f"portador da cédula de identidade RG nº {self.representante_rg} e do CPF nº "
            f"{self.representante_cpf}"
        )


def carregar(caminho: str | Path = ARQUIVO_PADRAO) -> Empresa:
    """Lê os dados salvos e mantém o padrão para campos ausentes ou inválidos."""
    arquivo = Path(caminho)
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Empresa()
    if not isinstance(dados, dict):
        return Empresa()

    validos = {campo.name for campo in fields(Empresa)}
    limpos = {chave: valor for chave, valor in dados.items() if chave in validos}
    try:
        if "validade_dias" in limpos:
            limpos["validade_dias"] = int(limpos["validade_dias"])
        return Empresa(**limpos)
    except (TypeError, ValueError):
        return Empresa()


def salvar(empresa: Empresa, caminho: str | Path = ARQUIVO_PADRAO) -> None:
    arquivo = Path(caminho)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(
        json.dumps(asdict(empresa), ensure_ascii=False, indent=2), encoding="utf-8"
    )
