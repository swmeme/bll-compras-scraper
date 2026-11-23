"""Janela para escolher lotes, informar preços/marcas e gerar os documentos."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .documentos import gerar_documentos
from .empresa import Empresa
from .models import Processo


def _valor_br(valor: float) -> str:
    texto = f"{valor:,.2f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _ler_valor(texto: str) -> float:
    """Aceita ``1.234,56`` e ``1234.56``."""
    limpo = texto.strip().replace("R$", "").replace(" ", "")
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    return float(limpo)


class JanelaDocumentos(tk.Toplevel):
    def __init__(self, pai, processo: Processo, empresa: Empresa, pasta: Path):
        super().__init__(pai)
        self.title(f"Gerar documentos — {processo.promotor}")
        self.transient(pai)
        self.grab_set()
        self.minsize(760, 620)
        self.processo = processo
        self.empresa = empresa
        self.pasta = pasta
        self._valores: dict[tuple[str, str], list] = {}

        for lote in processo.lotes:
            for item in lote.itens:
                referencia = item.valor_unitario or 0.0
                self._valores[(lote.numero, item.numero)] = [referencia, ""]

        self._montar()
        self._selecionar_todos()

    def _montar(self) -> None:
        quadro = ttk.Frame(self, padding=10)
        quadro.pack(fill="both", expand=True)

        topo = ttk.Frame(quadro)
        topo.pack(fill="x", pady=(0, 8))
        ttk.Label(topo, text="Modalidade:").pack(side="left")
        self.var_modalidade = tk.StringVar(value="PREGÃO ELETRÔNICO")
        ttk.Combobox(
            topo,
            textvariable=self.var_modalidade,
            values=["PREGÃO ELETRÔNICO", "CONCORRÊNCIA", "DISPENSA", "OUTROS"],
            width=24,
        ).pack(side="left", padx=(6, 18))
        ttk.Label(topo, text="Validade (dias):").pack(side="left")
        self.var_validade = tk.StringVar(value=str(self.empresa.validade_dias))
        ttk.Spinbox(topo, from_=15, to=180, width=6, textvariable=self.var_validade).pack(
            side="left", padx=6
        )

        ttk.Label(quadro, text="Lotes da licitação (Ctrl/Shift para vários):").pack(anchor="w")
        self.tree_lotes = ttk.Treeview(
            quadro,
            columns=("lote", "itens", "total"),
            show="headings",
            height=6,
            selectmode="extended",
        )
        for coluna, titulo, largura in (
            ("lote", "Lote", 80),
            ("itens", "Itens", 80),
            ("total", "Total referência", 160),
        ):
            self.tree_lotes.heading(coluna, text=titulo)
            self.tree_lotes.column(coluna, width=largura, anchor="center")
        self.tree_lotes.pack(fill="x", pady=(4, 4))
        self.tree_lotes.bind("<<TreeviewSelect>>", lambda _e: self._mostrar_itens())

        botoes = ttk.Frame(quadro)
        botoes.pack(fill="x", pady=(0, 8))
        ttk.Button(botoes, text="Selecionar todos", command=self._selecionar_todos).pack(side="left")
        ttk.Button(botoes, text="Limpar seleção", command=self._limpar_selecao).pack(
            side="left", padx=(6, 0)
        )

        ttk.Label(
            quadro,
            text="Itens dos lotes escolhidos (duplo clique para editar valor e marca):",
        ).pack(anchor="w")
        self.tree_itens = ttk.Treeview(
            quadro,
            columns=("lote", "item", "descricao", "qtd", "valor", "marca"),
            show="headings",
            height=10,
        )
        for coluna, titulo, largura in (
            ("lote", "Lote", 60),
            ("item", "Item", 60),
            ("descricao", "Descrição", 330),
            ("qtd", "Qtd", 70),
            ("valor", "Valor unit.", 110),
            ("marca", "Marca", 140),
        ):
            self.tree_itens.heading(coluna, text=titulo)
            self.tree_itens.column(
                coluna, width=largura, anchor="center" if coluna != "descricao" else "w"
            )
        self.tree_itens.pack(fill="both", expand=True, pady=(4, 6))
        self.tree_itens.bind("<Double-1>", self._editar_item)

        self.lbl_total = ttk.Label(quadro, text="Total: R$ 0,00")
        self.lbl_total.pack(anchor="e", pady=(0, 8))

        rodape = ttk.Frame(quadro)
        rodape.pack(fill="x")
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="Gerar proposta e declarações", command=self._gerar).pack(
            side="right", padx=(0, 8)
        )

        for indice, lote in enumerate(self.processo.lotes):
            total = sum((item.valor_total for item in lote.itens), 0.0)
            self.tree_lotes.insert(
                "",
                "end",
                iid=str(indice),
                values=(lote.numero, len(lote.itens), f"R$ {_valor_br(total)}"),
            )

    def _lotes_escolhidos(self) -> list:
        return [int(iid) for iid in self.tree_lotes.selection()]

    def _selecionar_todos(self) -> None:
        self.tree_lotes.selection_set(self.tree_lotes.get_children())
        self._mostrar_itens()

    def _limpar_selecao(self) -> None:
        self.tree_lotes.selection_remove(self.tree_lotes.selection())
        self._mostrar_itens()

    def _mostrar_itens(self) -> None:
        self.tree_itens.delete(*self.tree_itens.get_children())
        for indice in self._lotes_escolhidos():
            lote = self.processo.lotes[indice]
            for item in lote.itens:
                chave = (lote.numero, item.numero)
                valor, marca = self._valores[chave]
                self.tree_itens.insert(
                    "",
                    "end",
                    iid=f"{lote.numero}|{item.numero}",
                    values=(
                        lote.numero,
                        item.numero,
                        item.descricao,
                        item.quantidade or "",
                        f"R$ {_valor_br(valor)}",
                        marca,
                    ),
                )
        self._atualizar_total()

    def _atualizar_total(self) -> None:
        total = 0.0
        for indice in self._lotes_escolhidos():
            for item in self.processo.lotes[indice].itens:
                valor, _ = self._valores[(self.processo.lotes[indice].numero, item.numero)]
                total += (item.quantidade or 0) * valor
        self.lbl_total.configure(text=f"Total: R$ {_valor_br(total)}")

    def _editar_item(self, _evento=None) -> None:
        selecionado = self.tree_itens.selection()
        if not selecionado:
            return
        lote_numero, item_numero = selecionado[0].split("|", 1)
        chave = (lote_numero, item_numero)
        valor, marca = self._valores[chave]

        janela = tk.Toplevel(self)
        janela.title("Editar item")
        janela.transient(self)
        janela.grab_set()

        ttk.Label(janela, text="Marca:").grid(row=0, column=0, padx=10, pady=10, sticky="e")
        var_marca = tk.StringVar(value=marca)
        ttk.Entry(janela, textvariable=var_marca, width=30).grid(
            row=0, column=1, padx=10, pady=10
        )

        ttk.Label(janela, text="Valor unitário:").grid(
            row=1, column=0, padx=10, pady=(0, 10), sticky="e"
        )
        var_valor = tk.StringVar(value=_valor_br(valor))
        ttk.Entry(janela, textvariable=var_valor, width=30).grid(
            row=1, column=1, padx=10, pady=(0, 10)
        )

        def salvar() -> None:
            try:
                novo = _ler_valor(var_valor.get())
            except ValueError:
                messagebox.showerror("Valor inválido", "Digite um valor numérico.", parent=janela)
                return
            if novo <= 0:
                messagebox.showerror("Valor inválido", "O valor precisa ser maior que zero.", parent=janela)
                return
            self._valores[chave] = [novo, var_marca.get().strip()]
            self._mostrar_itens()
            janela.destroy()

        ttk.Button(janela, text="Salvar", command=salvar).grid(
            row=2, column=0, columnspan=2, pady=(0, 12)
        )
        janela.bind("<Return>", lambda _e: salvar())

    def _gerar(self) -> None:
        indices = self._lotes_escolhidos()
        if not indices:
            messagebox.showwarning("Lotes", "Selecione pelo menos um lote.", parent=self)
            return

        lotes = [self.processo.lotes[i] for i in indices]
        valores = {}
        faltando = []
        for lote in lotes:
            for item in lote.itens:
                valor, marca = self._valores[(lote.numero, item.numero)]
                if valor <= 0:
                    faltando.append(f"Lote {lote.numero}, item {item.numero}")
                valores[(lote.numero, item.numero)] = (valor, marca)
        if faltando:
            messagebox.showwarning(
                "Valores pendentes",
                "Informe o valor unitário dos itens:\n\n" + "\n".join(faltando[:10]),
                parent=self,
            )
            return

        try:
            proposta, declaracoes = gerar_documentos(
                self.processo,
                lotes,
                valores,
                self.empresa,
                self.pasta,
                modalidade=self.var_modalidade.get(),
                validade_dias=int(self.var_validade.get() or self.empresa.validade_dias),
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Erro ao gerar", str(exc), parent=self)
            return

        messagebox.showinfo(
            "Documentos gerados",
            f"Proposta:\n{proposta.name}\n\nDeclarações:\n{declaracoes.name}\n\n"
            f"Pasta:\n{self.pasta}",
            parent=self,
        )
        self.destroy()
