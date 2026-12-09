"""Indicadores de atividade da interface (sem barra de progresso).

O anel é desenhado em um Canvas: gira enquanto a tarefa está em andamento,
preenche proporcionalmente quando há progresso e vira check/xis no fim. Também
fornece o texto de progresso e o cronômetro usados no rodapé.
"""

from __future__ import annotations

import tkinter as tk


def formatar_tempo(segundos: float) -> str:
    """Formata segundos como ``m:ss`` ou ``h:mm:ss``."""
    total = max(0, int(segundos))
    horas, resto = divmod(total, 3600)
    minutos, segundos = divmod(resto, 60)
    if horas:
        return f"{horas}:{minutos:02d}:{segundos:02d}"
    return f"{minutos}:{segundos:02d}"


def texto_progresso(feito: int, total: int) -> str:
    """Texto curto do progresso: ``12 de 117 · 10%``."""
    if total <= 0:
        return ""
    percentual = round(100 * feito / total)
    return f"{feito} de {total} · {percentual}%"


def fracao_progresso(feito: int, total: int) -> float:
    """Fração entre 0 e 1, protegida contra totais inválidos."""
    if total <= 0:
        return 0.0
    return max(0.0, min(1.0, feito / total))


class AnelAtividade(tk.Canvas):
    """Anel animado que indica que o aplicativo está trabalhando."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        tamanho: int = 22,
        fundo: str = "#ffffff",
        trilha: str = "#e3e8ef",
        acento: str = "#1f4e78",
        sucesso: str = "#16794a",
        erro: str = "#b42318",
    ) -> None:
        super().__init__(
            master,
            width=tamanho,
            height=tamanho,
            bg=fundo,
            highlightthickness=0,
        )
        self._tamanho = tamanho
        self._trilha = trilha
        self._acento = acento
        self._sucesso = sucesso
        self._erro = erro
        self._modo = "idle"
        self._angulo = 0
        self._fracao = 0.0
        self._apos: str | None = None

        margem = 3
        self._caixa = (margem, margem, tamanho - margem, tamanho - margem)
        self.create_oval(
            *self._caixa,
            outline=self._trilha,
            width=2,
            tags=("trilha",),
        )
        self._arco = self.create_arc(
            *self._caixa,
            start=90,
            extent=90,
            style="arc",
            outline=self._acento,
            width=3,
            state="hidden",
        )
        centro = tamanho / 2
        self._check = self.create_line(
            centro - 5,
            centro,
            centro - 1,
            centro + 4,
            centro + 6,
            centro - 5,
            fill=self._sucesso,
            width=2,
            capstyle="round",
            joinstyle="round",
            state="hidden",
        )
        self._xis = self.create_line(
            centro - 5,
            centro - 5,
            centro + 5,
            centro + 5,
            centro + 5,
            centro - 5,
            centro - 5,
            centro + 5,
            fill=self._erro,
            width=2,
            capstyle="round",
            state="hidden",
        )
        self._desenhar_idle()

    # ------------------------------------------------------------------ API
    def iniciar(self, total: int | None = None) -> None:
        """Começa a animar; com ``total`` vira progresso determinado."""
        self._cancelar()
        self._angulo = 0
        self.itemconfigure(self._check, state="hidden")
        self.itemconfigure(self._xis, state="hidden")
        self.itemconfigure(self._arco, state="normal")
        if total and total > 0:
            self._modo = "determinado"
            self._fracao = 0.0
            self._desenhar_arco(90, 0, self._acento)
        else:
            self._modo = "indeterminado"
            self._desenhar_arco(0, 90, self._acento)
            self._agendar()

    def progresso(self, feito: int, total: int) -> None:
        """Atualiza o preenchimento do anel."""
        self._cancelar()
        self._modo = "determinado"
        self._fracao = fracao_progresso(feito, total)
        self.itemconfigure(self._check, state="hidden")
        self.itemconfigure(self._xis, state="hidden")
        self.itemconfigure(self._arco, state="normal")
        self._desenhar_arco(90, max(0, int(360 * self._fracao)), self._acento)

    def concluir(self, estado: str = "ok") -> None:
        """Para a animação e mostra check (ok) ou xis (erro)."""
        self._cancelar()
        self._modo = estado
        self.itemconfigure(self._arco, state="hidden")
        self.itemconfigure(self._check, state="normal" if estado == "ok" else "hidden")
        self.itemconfigure(self._xis, state="normal" if estado == "erro" else "hidden")

    def parar(self) -> None:
        """Volta ao estado neutro (só a trilha)."""
        self._cancelar()
        self._modo = "idle"
        self._desenhar_idle()

    # -------------------------------------------------------------- interno
    def _desenhar_idle(self) -> None:
        self.itemconfigure(self._arco, state="hidden")
        self.itemconfigure(self._check, state="hidden")
        self.itemconfigure(self._xis, state="hidden")

    def _desenhar_arco(self, inicio: float, extensao: float, cor: str) -> None:
        self.itemconfigure(
            self._arco,
            start=inicio,
            extent=extensao,
            outline=cor,
            state="normal",
        )

    def _agendar(self) -> None:
        self._apos = self.after(70, self._animar)

    def _animar(self) -> None:
        self._apos = None
        if self._modo != "indeterminado":
            return
        self._angulo = (self._angulo - 24) % 360
        self._desenhar_arco(self._angulo, 90, self._acento)
        self._agendar()

    def _cancelar(self) -> None:
        if self._apos is None:
            return
        try:
            self.after_cancel(self._apos)
        except tk.TclError:
            pass
        self._apos = None
