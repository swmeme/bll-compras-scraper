"""Grava e lê o processo extraído em JSON, junto da planilha."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .models import Item, Lote, Processo
from .parsing import parse_data_hora

NOME_ARQUIVO = "processo.json"
CAMPOS_DATA = ("FIM REC. PROPOSTA", "INICIO DISPUTA")


def salvar(processo: Processo, pasta: str | Path) -> Path:
    """Salva os dados completos do processo (lotes e itens) na pasta dele."""
    destino = Path(pasta) / NOME_ARQUIVO
    dados = {
        "url": processo.url,
        "campos": {
            chave: valor.isoformat() if isinstance(valor, datetime) else valor
            for chave, valor in processo.campos.items()
        },
        "extraido_em": processo.extraido_em.isoformat(),
        "lotes": [
            {
                "numero": lote.numero,
                "titulo": lote.titulo,
                "fase": lote.fase,
                "tipo_lote": lote.tipo_lote,
                "quantidade": lote.quantidade,
                "valor_referencia": lote.valor_referencia,
                "exclusivo_me": lote.exclusivo_me,
                "local_entrega": lote.local_entrega,
                "garantia": lote.garantia,
                "detentor_melhor_oferta": lote.detentor_melhor_oferta,
                "melhor_oferta": lote.melhor_oferta,
                "itens": [
                    {
                        "numero": item.numero,
                        "descricao": item.descricao,
                        "unidade": item.unidade,
                        "quantidade": item.quantidade,
                        "valor_unitario": item.valor_unitario,
                    }
                    for item in lote.itens
                ],
            }
            for lote in processo.lotes
        ],
    }
    destino.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    return destino


def carregar(caminho: str | Path) -> Processo | None:
    """Lê o JSON da pasta do processo; devolve ``None`` se não existir."""
    arquivo = Path(caminho)
    if arquivo.is_dir():
        arquivo = arquivo / NOME_ARQUIVO
    try:
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict):
        return None

    campos = dict(dados.get("campos") or {})
    for chave in CAMPOS_DATA:
        valor = campos.get(chave)
        if isinstance(valor, str) and valor:
            try:
                campos[chave] = datetime.fromisoformat(valor)
            except ValueError:
                campos[chave] = parse_data_hora(valor)

    lotes = []
    for lote in dados.get("lotes") or []:
        itens = [
            Item(
                numero=str(item.get("numero", "")),
                descricao=str(item.get("descricao", "")),
                unidade=str(item.get("unidade", "")),
                quantidade=item.get("quantidade"),
                valor_unitario=item.get("valor_unitario"),
            )
            for item in lote.get("itens") or []
        ]
        lotes.append(
            Lote(
                numero=str(lote.get("numero", "")),
                titulo=str(lote.get("titulo", "")),
                fase=str(lote.get("fase", "")),
                tipo_lote=str(lote.get("tipo_lote", "")),
                quantidade=lote.get("quantidade"),
                valor_referencia=lote.get("valor_referencia"),
                exclusivo_me=str(lote.get("exclusivo_me", "")),
                local_entrega=str(lote.get("local_entrega", "")),
                garantia=str(lote.get("garantia", "")),
                detentor_melhor_oferta=str(lote.get("detentor_melhor_oferta", "")),
                melhor_oferta=lote.get("melhor_oferta"),
                itens=itens,
            )
        )

    extraido = dados.get("extraido_em")
    try:
        extraido_em = datetime.fromisoformat(extraido) if extraido else datetime.now()
    except ValueError:
        extraido_em = datetime.now()

    return Processo(
        url=str(dados.get("url", "")),
        campos=campos,
        lotes=lotes,
        extraido_em=extraido_em,
    )
