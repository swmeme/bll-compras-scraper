"""Componentes visuais arredondados para o Tkinter.

O Tkinter padrão só desenha retângulos. Estes widgets usam Canvas para
desenhar cartões, botões e chips com cantos arredondados, mantendo a API
parecida com a dos widgets nativos (``configure(state=...)``, ``pack/grid``).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from typing import Callable


def _poligono_arredondado(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    raio: float,
    **kwargs,
) -> int:
    """Desenha um retângulo arredondado suave e devolve o id do item."""
    raio = max(1, min(raio, (x2 - x1) / 2, (y2 - y1) / 2))
    pontos = (
        x1 + raio, y1,
        x2 - raio, y1,
        x2, y1,
        x2, y1 + raio,
        x2, y2 - raio,
        x2, y2,
        x2 - raio, y2,
        x1 + raio, y2,
        x1, y2,
        x1, y2 - raio,
        x1, y1 + raio,
        x1, y1,
    )
    return canvas.create_polygon(
        pontos, smooth=True, splinesteps=36, **kwargs
    )


def retangulo_arredondado(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    raio: float,
    **kwargs,
) -> int:
    """Atalho público para desenhar um retângulo arredondado."""
    return _poligono_arredondado(canvas, x1, y1, x2, y2, raio, **kwargs)


class Cartao(tk.Canvas):
    """Cartão com fundo arredondado e um ``corpo`` para os widgets internos."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        fundo: str,
        superficie: str,
        borda: str,
        raio: int = 14,
        padding: int = 16,
        sombra: str | None = None,
        altura: int | None = None,
        **kwargs,
    ) -> None:
        if altura is not None:
            kwargs["height"] = altura
        super().__init__(
            master,
            bg=fundo,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._raio = raio
        self._padding = padding
        self._superficie = superficie
        self._borda = borda
        self._sombra = sombra
        self.corpo = tk.Frame(self, bg=superficie)
        self._janela = self.create_window(
            padding, padding, anchor="nw", window=self.corpo
        )
        self.bind("<Configure>", self._ao_redimensionar)
        self._desenhar()

    def _ao_redimensionar(self, _evento: object = None) -> None:
        self._desenhar()

    def _desenhar(self) -> None:
        largura = self.winfo_width()
        altura = self.winfo_height()
        if largura <= 2 or altura <= 2:
            return
        self.delete("cartao")
        if self._sombra:
            _poligono_arredondado(
                self,
                2,
                3,
                largura - 1,
                altura - 1,
                self._raio,
                fill=self._sombra,
                outline=self._sombra,
                tags="cartao",
            )
        _poligono_arredondado(
            self,
            0,
            0,
            largura - 1,
            altura - 1,
            self._raio,
            fill=self._superficie,
            outline=self._borda,
            width=1,
            tags="cartao",
        )
        self.tag_lower("cartao")
        pad = self._padding
        self.coords(self._janela, pad, pad)
        self.itemconfigure(
            self._janela,
            width=max(1, largura - 2 * pad),
            height=max(1, altura - 2 * pad),
        )

    def atualizar_cores(
        self, *, fundo: str, superficie: str, borda: str, sombra: str | None
    ) -> None:
        self.configure(bg=fundo)
        self.corpo.configure(bg=superficie)
        self._superficie = superficie
        self._borda = borda
        self._sombra = sombra
        self._desenhar()

    def redesenhar(self) -> None:
        """Redesenha o cartão após mudança de altura ou cores."""
        self._desenhar()


class Botao(tk.Canvas):
    """Botão/chip arredondado, com hover, foco por teclado e estado."""

    _ESTILOS = {
        "primario": ("primaria", "branco", "primaria", "primaria_ativa"),
        "secundario": ("superficie", "texto", "borda", "superficie_2"),
        "link": ("superficie", "primaria", "superficie", "superficie_2"),
        "nav": ("sidebar", "sidebar_suave", "sidebar", "sidebar_ativo"),
        "nav_ativo": (
            "sidebar_ativo",
            "sidebar_texto",
            "sidebar_ativo",
            "sidebar_ativo",
        ),
        "chip": ("sidebar", "sidebar_suave", "sidebar", "sidebar_ativo"),
        "chip_ativo": (
            "sidebar_ativo",
            "sidebar_texto",
            "sidebar_ativo",
            "sidebar_ativo",
        ),
    }

    def __init__(
        self,
        master: tk.Misc,
        texto: str,
        comando: Callable[[], None] | None = None,
        *,
        estilo: str = "secundario",
        cores: dict[str, str],
        fonte: tuple,
        fundo: str,
        largura: int | None = None,
        altura: int = 34,
        raio: int = 9,
        alinhamento: str = "center",
        padding: int = 14,
        icone: str | None = None,
        **kwargs,
    ) -> None:
        self._texto = texto
        self._comando = comando
        self._estilo = estilo
        self._cores = cores
        self._fonte = fonte
        self._fundo = fundo
        self._altura = altura
        self._raio = raio
        self._alinhamento = alinhamento
        self._padding = padding
        self._icone = icone
        self._estado = "normal"
        self._hover = False
        self._foco = False
        self._largura_fixa = largura is not None
        self._fonte_medida = tkfont.Font(
            family=fonte[0],
            size=fonte[1],
            weight=fonte[2] if len(fonte) > 2 else "normal",
        )
        self._largura = largura or self._medir(texto)
        super().__init__(
            master,
            width=self._largura,
            height=self._altura,
            bg=fundo,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            **kwargs,
        )
        self.bind("<Button-1>", self._clicar)
        self.bind("<Return>", self._clicar)
        self.bind("<space>", self._clicar)
        self.bind("<Enter>", self._entrar)
        self.bind("<Leave>", self._sair)
        self.bind("<FocusIn>", self._ganhar_foco)
        self.bind("<FocusOut>", self._perder_foco)
        self._desenhar()

    def _medir(self, texto: str) -> int:
        return max(
            54,
            self._fonte_medida.measure(texto) + 2 * self._padding,
        )

    def _paleta(self) -> tuple[str, str, str, str]:
        base, texto, borda, hover = self._ESTILOS.get(
            self._estilo, self._ESTILOS["secundario"]
        )
        cores = self._cores
        return (
            cores.get(base, cores["superficie"]),
            cores.get(texto, cores["texto"]),
            cores.get(borda, cores["borda"]),
            cores.get(hover, cores["superficie_2"]),
        )

    def _desenhar(self) -> None:
        self.delete("all")
        preenchimento, texto, borda, hover = self._paleta()
        if self._estado == "disabled":
            preenchimento = self._cores["superficie_2"]
            texto = self._cores["texto_suave"]
            borda = self._cores["borda"]
        elif self._hover:
            preenchimento = hover
            if self._estilo in ("nav", "nav_ativo", "chip", "chip_ativo"):
                texto = self._cores["sidebar_texto"]

        _poligono_arredondado(
            self,
            0,
            0,
            self._largura - 1,
            self._altura - 1,
            self._raio,
            fill=preenchimento,
            outline=borda,
            width=1,
        )
        if self._foco and self._estado != "disabled":
            _poligono_arredondado(
                self,
                2,
                2,
                self._largura - 3,
                self._altura - 3,
                max(1, self._raio - 2),
                fill="",
                outline=self._cores["acento"],
                width=2,
            )
        if self._alinhamento == "w":
            if self._icone:
                self._desenhar_icone(self._altura * 0.55, self._altura / 2, texto)
                x = self._altura
            else:
                x = 12
            anchor = "w"
        else:
            x = self._largura / 2
            anchor = "center"
        self.create_text(
            x,
            self._altura / 2,
            text=self._texto,
            fill=texto,
            font=self._fonte,
            anchor=anchor,
        )

    def _desenhar_icone(self, cx: float, cy: float, cor: str) -> None:
        """Ícones vetoriais simples, desenhados no próprio Canvas."""
        s = max(3.0, self._altura * 0.20)
        espessura = max(1, int(self._altura * 0.045))
        if self._icone == "busca":
            self.create_oval(
                cx - s, cy - s, cx + s, cy + s,
                outline=cor, width=espessura,
            )
            self.create_line(
                cx + s * 0.55, cy + s * 0.55,
                cx + s * 1.25, cy + s * 1.25,
                fill=cor, width=espessura, capstyle="round",
            )
        elif self._icone == "links":
            self.create_line(
                cx - s, cy + s, cx + s, cy - s,
                fill=cor, width=espessura, capstyle="round",
            )
            self.create_line(
                cx + s * 0.15, cy - s, cx + s, cy - s,
                cx + s, cy - s * 0.15,
                fill=cor, width=espessura,
                capstyle="round", joinstyle="round",
            )
        elif self._icone == "planilhas":
            self.create_rectangle(
                cx - s, cy - s * 0.8, cx + s, cy + s * 0.8,
                outline=cor, width=espessura,
            )
            self.create_line(
                cx, cy - s * 0.8, cx, cy + s * 0.8,
                fill=cor, width=espessura,
            )
            self.create_line(
                cx - s, cy - s * 0.15, cx + s, cy - s * 0.15,
                fill=cor, width=espessura,
            )
            self.create_line(
                cx - s, cy + s * 0.35, cx + s, cy + s * 0.35,
                fill=cor, width=espessura,
            )
        elif self._icone == "empresa":
            self.create_line(
                cx - s, cy, cx, cy - s * 0.9, cx + s, cy,
                fill=cor, width=espessura, joinstyle="round",
            )
            self.create_line(
                cx - s * 0.7, cy, cx - s * 0.7, cy + s * 0.8,
                cx + s * 0.7, cy + s * 0.8, cx + s * 0.7, cy,
                fill=cor, width=espessura, joinstyle="round",
            )
        elif self._icone == "detalhes":
            for deslocamento in (-1, 0, 1):
                yy = cy + deslocamento * s * 0.55
                self.create_oval(
                    cx - s * 0.95, yy - espessura,
                    cx - s * 0.95 + 2 * espessura, yy + espessura,
                    fill=cor, outline="",
                )
                self.create_line(
                    cx - s * 0.35, yy, cx + s, yy,
                    fill=cor, width=espessura, capstyle="round",
                )

    def _clicar(self, _evento: object = None) -> None:
        self.focus_set()
        if self._estado == "normal" and self._comando is not None:
            self._comando()

    def _entrar(self, _evento: object = None) -> None:
        self._hover = True
        self.configure(cursor="hand2")
        self._desenhar()

    def _sair(self, _evento: object = None) -> None:
        self._hover = False
        self.configure(cursor="")
        self._desenhar()

    def _ganhar_foco(self, _evento: object = None) -> None:
        self._foco = True
        self._desenhar()

    def _perder_foco(self, _evento: object = None) -> None:
        self._foco = False
        self._desenhar()

    def configure(self, cnf=None, **kwargs):  # noqa: ANN001
        redesenhar = False
        if "state" in kwargs:
            self._estado = kwargs.pop("state")
            redesenhar = True
        if "text" in kwargs:
            self._texto = kwargs.pop("text")
            if not self._largura_fixa:
                self._largura = self._medir(self._texto)
                super().configure(width=self._largura)
            redesenhar = True
        if "style" in kwargs:
            self._estilo = kwargs.pop("style")
            redesenhar = True
        resultado = super().configure(cnf, **kwargs)
        if redesenhar:
            self._desenhar()
        return resultado

    config = configure

    def cget(self, chave: str):  # noqa: ANN201
        if chave == "text":
            return self._texto
        if chave == "state":
            return self._estado
        return super().cget(chave)
