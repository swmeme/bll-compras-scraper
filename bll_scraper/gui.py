"""Interface gráfica (Tkinter) do extrator de licitações da BLL Compras.

Feita para quem não usa terminal: cola-se o link, escolhe-se onde salvar e o
programa cria uma pasta por processo com a planilha dentro. Toda a extração
roda em uma thread separada para a janela não travar.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .atividade import AnelAtividade, formatar_tempo, texto_progresso
from .classificacao import resumo_rapido
from .editais import Edital, buscar_editais, chave_edital
from .empresa import Empresa, carregar as carregar_empresa, salvar as salvar_empresa
from .execucao import abrir_arquivo, normalizar_urls, processar_urls
from .historico import (
    SITUACAO_EXTRAIDO,
    SITUACAO_IGNORADO,
    SITUACAO_NOVO,
    SITUACAO_PENDENTE,
    carregar as carregar_historico,
    chave_processo,
    contar_situacoes,
    marcar_ignorado,
    preencher_datas,
    registrar_busca,
    registrar_datas,
    situacoes_editais,
)
from .http_extracao import data_fim_propostas, extrair as extrair_processo
from .limpeza import (
    DIAS_PADRAO,
    limpar_antigas,
    mover_para_lixeira,
    selecionar_antigas,
)
from .models import Processo, ResultadoExecucao
from .nomes import pasta_saida_padrao
from .opcoes import ATIVIDADES, ESTADOS
from .processos import carregar as carregar_processo
from .resumo import (
    formatar_moeda,
    formatar_quantidade,
    resumir as resumir_processo,
    texto_categorias,
)
from .scraper import url_de_processo, validar_selenium
from .temas import Tema, obter as obter_tema
from .widgets import Botao, Cartao, retangulo_arredondado
from .documentos_gui import JanelaDocumentos

logger = logging.getLogger("bll_scraper")

TITULO = "BLL Compras — Extrator de Licitações"
VERSAO = "2.8.2"
FAMILIA_TEXTO = "Segoe UI Variable Text"
FAMILIA_DISPLAY = "Segoe UI Variable Display"
FAMILIA_SEMIBOLD = "Segoe UI Semibold"
FAMILIA_PEQUENA = "Segoe UI Variable Small"
COR_FUNDO = "#eef2f7"
COR_CARTAO = "#ffffff"
COR_SUPERFICIE_2 = "#f7f9fc"
COR_BORDA = "#dfe6ef"
COR_TEXTO = "#17222d"
COR_TEXTO_SUAVE = "#65758a"
COR_PRIMARIA = "#1f5f99"
COR_PRIMARIA_ATIVA = "#184a77"
COR_ACENTO = "#1aa7c2"
COR_AVISO = "#a15c00"
COR_ERRO = "#b00020"
COR_SUCESSO = "#1b6b2a"
COR_NOVO = "#eaf7ef"
COR_ZEBRA = "#f7f9fc"
COR_SELECAO = "#dce9f7"
COR_LINHA_CONHECIDA = "#fff7e6"
COR_SITUACAO_NOVA = "#eaf7ef"
COR_SITUACAO_PENDENTE = "#fff7e6"
COR_SITUACAO_EXTRAIDA = "#f7f9fc"
COR_SIDEBAR = "#0e1a25"
COR_SIDEBAR_TEXTO = "#f3f7fb"
COR_SIDEBAR_SUAVE = "#93a6b7"
COR_SIDEBAR_ATIVO = "#17344d"
COR_SIDEBAR_BORDA = "#1b2a38"


def _aplicar_tokens(tema: Tema) -> None:
    """Copia o tema escolhido para os tokens usados na construção dos widgets."""
    global COR_FUNDO, COR_CARTAO, COR_SUPERFICIE_2, COR_BORDA, COR_TEXTO
    global COR_TEXTO_SUAVE, COR_PRIMARIA, COR_PRIMARIA_ATIVA, COR_ACENTO
    global COR_AVISO, COR_ERRO, COR_SUCESSO, COR_NOVO, COR_ZEBRA, COR_SELECAO
    global COR_LINHA_CONHECIDA, COR_SITUACAO_NOVA, COR_SITUACAO_PENDENTE
    global COR_SITUACAO_EXTRAIDA, COR_SIDEBAR, COR_SIDEBAR_TEXTO
    global COR_SIDEBAR_SUAVE, COR_SIDEBAR_ATIVO, COR_SIDEBAR_BORDA

    COR_FUNDO = tema.fundo
    COR_CARTAO = tema.superficie
    COR_SUPERFICIE_2 = tema.superficie_2
    COR_BORDA = tema.borda
    COR_TEXTO = tema.texto
    COR_TEXTO_SUAVE = tema.texto_suave
    COR_PRIMARIA = tema.primaria
    COR_PRIMARIA_ATIVA = tema.primaria_ativa
    COR_ACENTO = tema.acento
    COR_AVISO = tema.aviso
    COR_ERRO = tema.erro
    COR_SUCESSO = tema.sucesso
    COR_NOVO = tema.nova
    COR_ZEBRA = tema.zebra
    COR_SELECAO = tema.selecao
    COR_LINHA_CONHECIDA = tema.pendente
    COR_SITUACAO_NOVA = tema.nova
    COR_SITUACAO_PENDENTE = tema.pendente
    COR_SITUACAO_EXTRAIDA = tema.extraida
    COR_SIDEBAR = tema.sidebar
    COR_SIDEBAR_TEXTO = tema.sidebar_texto
    COR_SIDEBAR_SUAVE = tema.sidebar_suave
    COR_SIDEBAR_ATIVO = tema.sidebar_ativo
    COR_SIDEBAR_BORDA = tema.sidebar_borda

TODAS_ATIVIDADES = "Todas as atividades"
TODOS_ESTADOS = "Todos os estados"
_ID_ATIVIDADE_POR_NOME = {nome: ident for ident, nome in ATIVIDADES.items()}

_ARQUIVO_CONFIG = Path(
    os.getenv("APPDATA") or Path.home()
) / "BLLCompras" / "config.json"


class _HandlerFila(logging.Handler):
    """Envia as mensagens de log para a thread da interface."""

    def __init__(self, fila: "queue.Queue") -> None:
        super().__init__()
        self.fila = fila
        self.setFormatter(
            logging.Formatter("%(asctime)s  %(message)s", datefmt="%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.fila.put(("log", (record.levelno, self.format(record))))
        except Exception:  # noqa: BLE001
            self.handleError(record)


def _carregar_config() -> dict:
    try:
        dados = json.loads(_ARQUIVO_CONFIG.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def _habilitar_dpi() -> float:
    """Ativa o DPI awareness e devolve a escala do Windows (1.0 = 100%)."""
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # por monitor
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:  # noqa: BLE001
        return 1.0


def _caminho_recurso(nome: str) -> Path:
    """Localiza arquivos empacotados junto do executável (ícone etc.)."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "recursos" / nome


class _Navegacao:
    """Fachada mínima para manter a API usada pelo restante da interface."""

    def __init__(self, app: "AplicativoGUI") -> None:
        self.app = app
        self.rotulos: dict[object, str] = {}

    def tab(self, frame: object, text: str) -> None:
        self.rotulos[frame] = text
        self.app._atualizar_nav()

    def select(self, frame: object) -> None:
        self.app._mostrar_aba(frame)


class AplicativoGUI(tk.Tk):
    def __init__(self) -> None:
        self._escala = _habilitar_dpi()
        super().__init__()
        self.tk.call("tk", "scaling", 96.0 * self._escala / 72.0)
        self.title(TITULO)
        self.minsize(self._px(1000), self._px(540))
        self._definir_icone()
        self._config = _carregar_config()
        self._tema = obter_tema(self._config.get("tema"))
        _aplicar_tokens(self._tema)
        self._empresa = carregar_empresa()
        self._fila: "queue.Queue" = queue.Queue()
        self._cancelar = threading.Event()
        self._thread: threading.Thread | None = None
        self._em_execucao = False
        self._editais: list[Edital] = []
        self._novos_iids: list[str] = []
        self._pasta_atual: Path | None = None
        self._tempo_inicio: float | None = None
        self._tempo_apos: str | None = None
        self._status_texto = "Pronto para começar."
        self._status_detalhe = "Escolha atividade e estado para buscar."
        self._status_estado = "pronto"
        self._situacoes: dict[str, str] = {}
        self._categorias: dict[str, str] = {}
        self._resumos: dict[str, Processo] = {}
        self._marcados: set[str] = set()
        self._aba_atual: object | None = None
        self._nav_botoes: dict[object, Botao] = {}
        self._log_linhas: list[tuple[str, str | None]] = []
        self._resultados: list[ResultadoExecucao] = []
        self._cancelar_datas = threading.Event()
        self._geracao_busca = 0
        self._datas_tentadas: set[int] = set()
        self._extraidos_busca: set[str] = set()

        self._configurar_estilo()
        self._construir()
        self._aplicar_config()
        self._centralizar()
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self.after(150, self._processar_fila)
        self.after(350, self._carregar_planilhas_existentes)

    # ------------------------------------------------------------- aparência
    def _definir_icone(self) -> None:
        try:
            self.iconbitmap(default=str(_caminho_recurso("bll.ico")))
        except Exception:  # noqa: BLE001
            pass

    def _configurar_estilo(self) -> None:
        estilo = ttk.Style(self)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        self.configure(bg=COR_FUNDO)

        try:
            familias = set(tkfont.families(self))
        except tk.TclError:
            familias = set()

        def escolher(*opcoes: str) -> str:
            for opcao in opcoes:
                if opcao in familias:
                    return opcao
            return "Segoe UI"

        self._f_texto = escolher(FAMILIA_TEXTO, "Segoe UI")
        self._f_display = escolher(FAMILIA_DISPLAY, "Segoe UI")
        self._f_semibold = escolher(FAMILIA_SEMIBOLD, "Segoe UI Semibold", "Segoe UI")
        self._f_pequena = escolher(FAMILIA_PEQUENA, self._f_texto)
        fonte = self._f_texto
        estilo.configure("TFrame", background=COR_CARTAO)
        estilo.configure("Conteudo.TFrame", background=COR_FUNDO)
        estilo.configure("Cartao.TFrame", background=COR_CARTAO)
        estilo.configure("Sidebar.TFrame", background=COR_SIDEBAR)

        estilo.configure(
            "TLabel", background=COR_CARTAO, foreground=COR_TEXTO, font=(self._f_texto, 9)
        )
        estilo.configure(
            "Conteudo.TLabel",
            background=COR_FUNDO,
            foreground=COR_TEXTO,
            font=(self._f_texto, 9),
        )
        estilo.configure(
            "Pagina.TLabel",
            background=COR_FUNDO,
            foreground=COR_TEXTO,
            font=(self._f_display, 16, "bold"),
        )
        estilo.configure(
            "PaginaSub.TLabel",
            background=COR_FUNDO,
            foreground=COR_TEXTO_SUAVE,
            font=(self._f_texto, 9),
        )
        estilo.configure(
            "Dica.TLabel",
            background=COR_CARTAO,
            foreground=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
        )
        estilo.configure(
            "DicaConteudo.TLabel",
            background=COR_FUNDO,
            foreground=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
        )
        estilo.configure(
            "Status.TLabel",
            background=COR_CARTAO,
            foreground=COR_TEXTO,
            font=(self._f_semibold, 9),
        )
        estilo.configure(
            "Versao.TLabel",
            background=COR_CARTAO,
            foreground=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
        )
        estilo.configure(
            "Sidebar.TLabel",
            background=COR_SIDEBAR,
            foreground=COR_SIDEBAR_TEXTO,
            font=(self._f_texto, 9),
        )
        estilo.configure(
            "SidebarTitulo.TLabel",
            background=COR_SIDEBAR,
            foreground=COR_SIDEBAR_TEXTO,
            font=(self._f_display, 10, "bold"),
        )
        estilo.configure(
            "SidebarDica.TLabel",
            background=COR_SIDEBAR,
            foreground=COR_SIDEBAR_SUAVE,
            font=(self._f_pequena, 8),
        )

        estilo.configure(
            "Cartao.TLabelframe",
            background=COR_CARTAO,
            bordercolor=COR_BORDA,
            lightcolor=COR_BORDA,
            darkcolor=COR_BORDA,
            relief="solid",
            borderwidth=1,
        )
        estilo.configure(
            "Cartao.TLabelframe.Label",
            background=COR_CARTAO,
            foreground=COR_TEXTO,
            font=(self._f_semibold, 9),
        )

        estilo.configure(
            "Nav.TButton",
            background=COR_SIDEBAR,
            foreground=COR_SIDEBAR_SUAVE,
            borderwidth=0,
            relief="flat",
            padding=(10, 8),
            anchor="w",
            font=(self._f_texto, 9),
        )
        estilo.map(
            "Nav.TButton",
            background=[("active", COR_SIDEBAR_ATIVO)],
            foreground=[("active", COR_SIDEBAR_TEXTO)],
        )
        estilo.configure(
            "NavAtivo.TButton",
            background=COR_SIDEBAR_ATIVO,
            foreground=COR_SIDEBAR_TEXTO,
            borderwidth=0,
            relief="flat",
            padding=(10, 8),
            anchor="w",
            font=(self._f_semibold, 9),
        )

        estilo.configure(
            "Primario.TButton",
            background=COR_PRIMARIA,
            foreground="white",
            bordercolor=COR_PRIMARIA,
            lightcolor=COR_PRIMARIA,
            darkcolor=COR_PRIMARIA,
            relief="flat",
            padding=(16, 8),
            font=(self._f_semibold, 9),
        )
        estilo.map(
            "Primario.TButton",
            background=[("active", COR_PRIMARIA_ATIVA), ("disabled", "#8d99a8")],
            foreground=[("disabled", "#eef2f6")],
        )
        estilo.configure(
            "Secundario.TButton",
            background=COR_CARTAO,
            foreground=COR_TEXTO,
            bordercolor=COR_BORDA,
            lightcolor=COR_BORDA,
            darkcolor=COR_BORDA,
            relief="solid",
            borderwidth=1,
            padding=(12, 6),
        )
        estilo.map(
            "Secundario.TButton",
            background=[("active", COR_SUPERFICIE_2), ("disabled", COR_SUPERFICIE_2)],
            foreground=[("disabled", COR_TEXTO_SUAVE)],
        )
        estilo.configure(
            "Link.TButton",
            background=COR_CARTAO,
            foreground=COR_PRIMARIA,
            borderwidth=0,
            relief="flat",
            padding=(6, 2),
            font=(self._f_texto, 9),
        )
        estilo.map("Link.TButton", background=[("active", COR_SUPERFICIE_2)])

        estilo.configure(
            "Treeview",
            background=COR_CARTAO,
            fieldbackground=COR_CARTAO,
            foreground=COR_TEXTO,
            rowheight=self._altura_linha_tabela() + 8,
            borderwidth=0,
            font=(self._f_texto, 9),
        )
        estilo.configure(
            "Treeview.Heading",
            background=COR_SUPERFICIE_2,
            foreground=COR_TEXTO_SUAVE,
            font=(self._f_semibold, 8),
            relief="flat",
            borderwidth=0,
            padding=(8, 7),
        )
        estilo.map("Treeview.Heading", background=[("active", COR_BORDA)])
        estilo.map(
            "Treeview",
            background=[("selected", COR_SELECAO)],
            foreground=[("selected", COR_TEXTO)],
        )

        estilo.configure(
            "TEntry",
            fieldbackground=COR_SUPERFICIE_2,
            bordercolor=COR_BORDA,
            lightcolor=COR_BORDA,
            darkcolor=COR_BORDA,
            padding=5,
            font=(self._f_texto, 9),
        )
        estilo.configure(
            "TCombobox",
            fieldbackground=COR_SUPERFICIE_2,
            background=COR_CARTAO,
            bordercolor=COR_BORDA,
            arrowcolor=COR_TEXTO_SUAVE,
            padding=5,
            font=(self._f_texto, 9),
        )
        estilo.map(
            "TCombobox",
            fieldbackground=[("readonly", COR_SUPERFICIE_2)],
            bordercolor=[("focus", COR_PRIMARIA)],
        )
        estilo.configure(
            "TSpinbox",
            fieldbackground=COR_SUPERFICIE_2,
            bordercolor=COR_BORDA,
            arrowcolor=COR_TEXTO_SUAVE,
            padding=5,
            font=(self._f_texto, 9),
        )
        estilo.configure(
            "TCheckbutton", background=COR_CARTAO, font=(self._f_texto, 9)
        )
        estilo.map("TCheckbutton", background=[("active", COR_CARTAO)])

    def _px(self, valor: int) -> int:
        """Converte uma medida pensada para 100% na escala atual do Windows."""
        return int(round(valor * self._escala))

    def _paleta_widgets(self) -> dict[str, str]:
        return {
            "branco": "#ffffff",
            "fundo": COR_FUNDO,
            "superficie": COR_CARTAO,
            "superficie_2": COR_SUPERFICIE_2,
            "borda": COR_BORDA,
            "texto": COR_TEXTO,
            "texto_suave": COR_TEXTO_SUAVE,
            "primaria": COR_PRIMARIA,
            "primaria_ativa": COR_PRIMARIA_ATIVA,
            "acento": COR_ACENTO,
            "aviso": COR_AVISO,
            "erro": COR_ERRO,
            "sucesso": COR_SUCESSO,
            "sidebar": COR_SIDEBAR,
            "sidebar_texto": COR_SIDEBAR_TEXTO,
            "sidebar_suave": COR_SIDEBAR_SUAVE,
            "sidebar_ativo": COR_SIDEBAR_ATIVO,
        }

    def _cartao(
        self,
        master: tk.Misc,
        *,
        altura: int | None = None,
        padding: int = 12,
        raio: int = 14,
        superficie: str | None = None,
        fundo: str | None = None,
        borda: str | None = None,
        **kwargs,
    ) -> Cartao:
        return Cartao(
            master,
            fundo=fundo or COR_FUNDO,
            superficie=superficie or COR_CARTAO,
            borda=borda or COR_BORDA,
            raio=self._px(raio),
            padding=self._px(padding),
            altura=self._px(altura) if altura else None,
            **kwargs,
        )

    def _botao(
        self,
        master: tk.Misc,
        texto: str,
        comando=None,
        *,
        estilo: str = "secundario",
        fundo: str | None = None,
        largura: int | None = None,
        altura: int = 34,
        raio: int = 9,
        alinhamento: str = "center",
        fonte: tuple | None = None,
        padding: int = 14,
        icone: str | None = None,
        **kwargs,
    ) -> Botao:
        return Botao(
            master,
            texto,
            comando,
            estilo=estilo,
            cores=self._paleta_widgets(),
            fonte=fonte or (self._f_semibold, 9),
            fundo=fundo or COR_CARTAO,
            largura=self._px(largura) if largura else None,
            altura=self._px(altura),
            raio=self._px(raio),
            alinhamento=alinhamento,
            padding=self._px(padding),
            icone=icone,
            **kwargs,
        )

    def _altura_linha_tabela(self) -> int:
        """Altura da linha conforme a fonte real (a escala do Windows varia)."""
        fonte = tkfont.Font(self, family=self._f_texto, size=9)
        return max(24, fonte.metrics("linespace") + 8)

    def _centralizar(self) -> None:
        # A janela se ajusta à tela e à escala do Windows.
        largura = min(self._px(1280), self.winfo_screenwidth() - self._px(40))
        altura = min(self._px(820), self.winfo_screenheight() - self._px(60))
        tela_l = self.winfo_screenwidth()
        tela_a = self.winfo_screenheight()
        x = max((tela_l - largura) // 2, 0)
        y = max((tela_a - altura) // 2 - 20, 0)
        self.geometry(f"{largura}x{altura}+{x}+{y}")

    def _construir(self) -> None:
        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._criar_sidebar()
        self._criar_principal()

    def _criar_sidebar(self) -> None:
        largura = self._px(224)
        self.sidebar = tk.Frame(self, bg=COR_SIDEBAR, width=largura)
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(1, weight=1)

        marca = tk.Frame(self.sidebar, bg=COR_SIDEBAR)
        marca.grid(row=0, column=0, sticky="ew", padx=16, pady=(18, 24))
        logo = tk.Canvas(
            marca,
            width=self._px(34),
            height=self._px(34),
            bg=COR_SIDEBAR,
            highlightthickness=0,
        )
        logo.pack(side="left")
        lado = self._px(34)
        retangulo_arredondado(
            logo,
            0,
            0,
            lado,
            lado,
            self._px(8),
            fill=COR_PRIMARIA,
            outline="",
        )
        logo.create_text(
            lado / 2,
            lado / 2,
            text="B",
            fill="white",
            font=(self._f_display, 12, "bold"),
        )
        textos = tk.Frame(marca, bg=COR_SIDEBAR)
        textos.pack(side="left", padx=(10, 0))
        tk.Label(
            textos,
            text="BLL Compras",
            bg=COR_SIDEBAR,
            fg=COR_SIDEBAR_TEXTO,
            font=(self._f_semibold, 11),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            textos,
            text="Extrator de licitações",
            bg=COR_SIDEBAR,
            fg=COR_SIDEBAR_SUAVE,
            font=(self._f_pequena, 8),
            anchor="w",
        ).pack(anchor="w")

        self.nav_frame = tk.Frame(self.sidebar, bg=COR_SIDEBAR)
        self.nav_frame.grid(row=1, column=0, sticky="new", padx=10)
        tk.Label(
            self.nav_frame,
            text="NAVEGAÇÃO",
            bg=COR_SIDEBAR,
            fg=COR_SIDEBAR_SUAVE,
            font=(self._f_semibold, 8),
            anchor="w",
        ).pack(fill="x", padx=8, pady=(0, 8))

        rodape = tk.Frame(self.sidebar, bg=COR_SIDEBAR)
        rodape.grid(row=2, column=0, sticky="sew", padx=14, pady=14)
        tk.Label(
            rodape,
            text="TEMA",
            bg=COR_SIDEBAR,
            fg=COR_SIDEBAR_SUAVE,
            font=(self._f_semibold, 8),
            anchor="w",
        ).pack(anchor="w", pady=(0, 6))
        chips = tk.Frame(rodape, bg=COR_SIDEBAR)
        chips.pack(anchor="w")
        self.botoes_tema: dict[str, Botao] = {}
        for nome in ("hibrido", "light", "glass"):
            botao = self._botao(
                chips,
                obter_tema(nome).rotulo,
                lambda n=nome: self._trocar_tema(n),
                estilo="chip",
                fundo=COR_SIDEBAR,
                largura=58,
                altura=24,
                raio=12,
                fonte=(self._f_semibold, 8),
                padding=6,
            )
            botao.pack(side="left", padx=(0, 4))
            self.botoes_tema[nome] = botao
        self._atualizar_chips_tema()
        tk.Label(
            rodape,
            text=f"v{VERSAO}",
            bg=COR_SIDEBAR,
            fg=COR_SIDEBAR_SUAVE,
            font=(self._f_pequena, 8),
            anchor="w",
        ).pack(anchor="w", pady=(16, 0))

    def _criar_principal(self) -> None:
        self.principal = tk.Frame(self, bg=COR_FUNDO)
        self.principal.grid(row=0, column=1, sticky="nsew")
        self.principal.columnconfigure(0, weight=1)
        self.principal.rowconfigure(1, weight=1)

        self._criar_cabecalho()
        self._criar_abas()
        self._criar_configuracoes()
        self._criar_rodape()

    def _criar_cabecalho(self) -> None:
        cabecalho = tk.Frame(self.principal, bg=COR_FUNDO)
        cabecalho.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=self._px(20),
            pady=(self._px(16), self._px(8)),
        )
        cabecalho.columnconfigure(0, weight=1)

        self.lbl_pagina = tk.Label(
            cabecalho,
            text="Buscar editais",
            bg=COR_FUNDO,
            fg=COR_TEXTO,
            font=(self._f_display, 16, "bold"),
            anchor="w",
        )
        self.lbl_pagina.grid(row=0, column=0, sticky="w")
        self.lbl_pagina_sub = tk.Label(
            cabecalho,
            text="",
            bg=COR_FUNDO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_texto, 9),
            anchor="w",
        )
        self.lbl_pagina_sub.grid(row=1, column=0, sticky="w", pady=(3, 0))

        self.pill = self._cartao(
            cabecalho,
            altura=28,
            padding=6,
            raio=14,
            superficie=COR_SUPERFICIE_2,
            fundo=COR_FUNDO,
            width=self._px(120),
        )
        self.pill.grid(row=0, column=1, rowspan=2, sticky="e")
        self.pill_dot = tk.Canvas(
            self.pill.corpo,
            width=self._px(8),
            height=self._px(8),
            bg=COR_SUPERFICIE_2,
            highlightthickness=0,
        )
        self.pill_dot.pack(side="left", padx=(4, 6), pady=2)
        lado = self._px(8)
        self._ponto_pill = self.pill_dot.create_oval(
            1, 1, lado - 1, lado - 1, fill=COR_TEXTO_SUAVE, outline=""
        )
        self.lbl_pill = tk.Label(
            self.pill.corpo,
            text="Pronto",
            bg=COR_SUPERFICIE_2,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_semibold, 8),
        )
        self.lbl_pill.pack(side="left", padx=(0, 6), pady=2)

    def _criar_abas(self) -> None:
        """Pilha de páginas controlada pela navegação lateral."""
        self.conteudo = tk.Frame(self.principal, bg=COR_FUNDO)
        self.conteudo.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=self._px(20),
            pady=0,
        )
        self.conteudo.columnconfigure(0, weight=1)
        self.conteudo.rowconfigure(0, weight=1)

        self.aba_busca = ttk.Frame(self.conteudo, style="Conteudo.TFrame")
        self.aba_links = self._cartao(self.conteudo, padding=16, raio=14)
        self.aba_planilhas = self._cartao(self.conteudo, padding=16, raio=14)
        self.aba_empresa = self._cartao(self.conteudo, padding=16, raio=14)
        self.aba_log = self._cartao(self.conteudo, padding=16, raio=14)
        self._titulos_pagina = {
            self.aba_busca: (
                "Buscar editais",
                "Filtre por atividade e estado, selecione os processos e extraia as planilhas.",
            ),
            self.aba_links: (
                "Links manuais",
                "Cole os links dos processos para extrair diretamente.",
            ),
            self.aba_planilhas: (
                "Planilhas geradas",
                "Abra, gere documentos ou limpe processos antigos.",
            ),
            self.aba_empresa: (
                "Empresa",
                "Dados fixos usados na proposta e nas declarações.",
            ),
            self.aba_log: (
                "Detalhes",
                "Acompanhe o log da busca e da extração.",
            ),
        }
        for aba in self._titulos_pagina:
            aba.grid(row=0, column=0, sticky="nsew")

        self.abas = _Navegacao(self)
        self._aba_atual = self.aba_busca
        self._criar_navegacao()

        self._montar_aba_busca()
        self._montar_aba_links()
        self._montar_aba_planilhas()
        self._montar_aba_empresa()
        self._montar_aba_log()
        self._mostrar_aba(self.aba_busca)

    def _criar_navegacao(self) -> None:
        for frame, titulo, icone in (
            (self.aba_busca, "Buscar editais", "busca"),
            (self.aba_links, "Links manuais", "links"),
            (self.aba_planilhas, "Planilhas geradas", "planilhas"),
            (self.aba_empresa, "Empresa", "empresa"),
            (self.aba_log, "Detalhes", "detalhes"),
        ):
            botao = self._botao(
                self.nav_frame,
                titulo,
                lambda f=frame: self._mostrar_aba(f),
                estilo="nav",
                fundo=COR_SIDEBAR,
                largura=190,
                altura=34,
                raio=9,
                alinhamento="w",
                fonte=(self._f_texto, 9),
                padding=10,
                icone=icone,
            )
            botao.pack(anchor="w", pady=1)
            self._nav_botoes[frame] = botao
            self.abas.rotulos[frame] = titulo

    def _atualizar_nav(self) -> None:
        if not self._nav_botoes:
            return
        for frame, botao in self._nav_botoes.items():
            botao.configure(
                text=self.abas.rotulos.get(frame, botao.cget("text")),
                style=(
                    "nav_ativo"
                    if frame is self._aba_atual
                    else "nav"
                ),
            )

    def _mostrar_aba(self, frame: object) -> None:
        self._aba_atual = frame
        # Em um Canvas, tkraise() sobe itens do desenho, não a página.
        # O comando Tk "raise" funciona para qualquer widget-filho.
        frame.tk.call("raise", frame._w)
        self._atualizar_nav()
        titulo, subtitulo = self._titulos_pagina.get(
            frame, ("BLL Compras", "")
        )
        self.lbl_pagina.configure(text=titulo)
        self.lbl_pagina_sub.configure(text=subtitulo)

    def _atualizar_chips_tema(self) -> None:
        for nome, botao in self.botoes_tema.items():
            ativo = nome == self._tema.nome
            botao.configure(style="chip_ativo" if ativo else "chip")

    def _trocar_tema(self, nome: str) -> None:
        tema = obter_tema(nome)
        if tema.nome == self._tema.nome:
            return
        if self._em_execucao:
            messagebox.showwarning(
                "Tema",
                "Termine ou pare a execução atual antes de trocar o tema.",
            )
            return
        if not messagebox.askyesno(
            "Tema",
            f"Aplicar o tema {tema.rotulo}?\n\n"
            "O aplicativo será reiniciado para aplicar as novas cores.",
        ):
            return
        self._tema = tema
        self._config["tema"] = tema.nome
        self._salvar_config()
        self._reiniciar()

    def _reiniciar(self) -> None:
        self._cancelar.set()
        self._cancelar_datas.set()
        try:
            if getattr(sys, "frozen", False):
                args = [sys.executable]
                pasta = Path(sys.executable).resolve().parent
            else:
                args = [sys.executable, *sys.argv]
                pasta = Path(sys.argv[0]).resolve().parent
            subprocess.Popen(args, cwd=str(pasta))
        except OSError as exc:
            messagebox.showerror(
                "Tema", f"Não foi possível reiniciar o aplicativo:\n\n{exc}"
            )
            return
        self.destroy()

    def _definir_status_geral(self, estado: str, texto: str | None = None) -> None:
        cores = {
            "pronto": (COR_TEXTO_SUAVE, "Pronto"),
            "trabalhando": (COR_ACENTO, "Trabalhando"),
            "ok": (COR_SUCESSO, "Concluído"),
            "erro": (COR_ERRO, "Erro"),
        }
        cor, rotulo = cores.get(estado, cores["pronto"])
        if hasattr(self, "pill_dot"):
            self.pill_dot.itemconfigure(self._ponto_pill, fill=cor)
            self.lbl_pill.configure(text=texto or rotulo, fg=cor)

    def _montar_aba_busca(self) -> None:
        """Filtros, cartões de resumo, ações e lista de editais."""
        aba = self.aba_busca
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(3, weight=1)

        self.cartao_filtros = self._cartao(
            aba, altura=82, padding=12, raio=14
        )
        self.cartao_filtros.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        filtros = self.cartao_filtros.corpo
        filtros.columnconfigure(0, weight=1)

        self.var_atividade = tk.StringVar(value=TODAS_ATIVIDADES)
        self.var_estado = tk.StringVar(value=TODOS_ESTADOS)
        self.var_filtro_situacao = tk.StringVar(value="Todas")

        ttk.Label(filtros, text="ATIVIDADE", style="Dica.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )
        self.cmb_atividade = ttk.Combobox(
            filtros,
            textvariable=self.var_atividade,
            state="readonly",
            values=[TODAS_ATIVIDADES, *ATIVIDADES.values()],
        )
        self.cmb_atividade.grid(
            row=1, column=0, sticky="ew", padx=(0, 12), pady=(2, 0)
        )

        ttk.Label(filtros, text="ESTADO", style="Dica.TLabel").grid(
            row=0, column=1, sticky="w"
        )
        self.cmb_estado = ttk.Combobox(
            filtros,
            textvariable=self.var_estado,
            state="readonly",
            width=12,
            values=[TODOS_ESTADOS, *ESTADOS],
        )
        self.cmb_estado.grid(
            row=1, column=1, sticky="w", padx=(0, 12), pady=(2, 0)
        )

        ttk.Label(filtros, text="SITUAÇÃO", style="Dica.TLabel").grid(
            row=0, column=2, sticky="w"
        )
        self.cmb_situacao = ttk.Combobox(
            filtros,
            textvariable=self.var_filtro_situacao,
            state="readonly",
            width=13,
            values=["Todas", "Novas", "Pendentes", "Extraídas", "Descartadas"],
        )
        self.cmb_situacao.grid(
            row=1, column=2, sticky="w", padx=(0, 12), pady=(2, 0)
        )
        self.cmb_situacao.bind(
            "<<ComboboxSelected>>", lambda _evento: self._render_editais()
        )

        self._botao(
            filtros,
            "Limpar filtros",
            self._limpar_filtros,
            estilo="link",
            fundo=COR_CARTAO,
            altura=26,
            padding=4,
            fonte=(self._f_texto, 9),
        ).grid(row=0, column=3, rowspan=2, sticky="e", padx=(0, 8))

        self.btn_buscar = self._botao(
            filtros,
            "Buscar editais",
            self._iniciar_busca,
            estilo="primario",
            fundo=COR_CARTAO,
            altura=34,
        )
        self.btn_buscar.grid(
            row=0, column=4, rowspan=2, sticky="e", pady=(6, 0)
        )

        # Cards de resumo, no lugar do banner antigo.
        self.cards_resumo = tk.Frame(aba, bg=COR_FUNDO)
        self.cards_resumo.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        for indice in range(4):
            self.cards_resumo.columnconfigure(indice, weight=1)

        self.card_valores: dict[str, tk.Label] = {}
        for indice, (chave, rotulo, cor) in enumerate(
            (
                ("encontrados", "EDITAIS ENCONTRADOS", COR_PRIMARIA),
                ("novos", "NOVOS NESTA BUSCA", COR_SUCESSO),
                ("pendentes", "SEM PLANILHA", COR_AVISO),
                ("extraidos", "EXTRAÍDOS", COR_ACENTO),
            )
        ):
            card = self._cartao(
                self.cards_resumo,
                altura=64,
                padding=10,
                raio=12,
            )
            card.grid(
                row=0,
                column=indice,
                sticky="ew",
                padx=(0 if indice == 0 else 8, 0),
            )
            corpo = card.corpo
            topo = tk.Frame(corpo, bg=COR_CARTAO)
            topo.pack(fill="x")
            tk.Label(
                topo,
                text="●",
                bg=COR_CARTAO,
                fg=cor,
                font=(self._f_texto, 9),
            ).pack(side="left")
            tk.Label(
                topo,
                text=rotulo,
                bg=COR_CARTAO,
                fg=COR_TEXTO_SUAVE,
                font=(self._f_semibold, 8),
                anchor="w",
            ).pack(side="left", padx=(4, 0))
            valor = tk.Label(
                corpo,
                text="0",
                bg=COR_CARTAO,
                fg=COR_TEXTO,
                font=(self._f_display, 16, "bold"),
                anchor="w",
            )
            valor.pack(anchor="w", pady=(1, 0))
            self.card_valores[chave] = valor

        # Barra enxuta de seleção e ações.
        barra = tk.Frame(aba, bg=COR_FUNDO)
        barra.grid(row=2, column=0, sticky="ew", pady=(0, 6))

        self.btn_selecionar_todos = self._botao(
            barra,
            "Marcar todos",
            self._selecionar_todos_editais,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_selecionar_todos.pack(side="left")

        self.btn_limpar_selecao = self._botao(
            barra,
            "Desmarcar",
            self._limpar_selecao_editais,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_limpar_selecao.pack(side="left", padx=(6, 0))

        self.btn_selecionar_pendentes = self._botao(
            barra,
            "Marcar não extraídos",
            self._selecionar_pendentes,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_selecionar_pendentes.pack(side="left", padx=(6, 0))

        self.btn_novos = self._botao(
            barra,
            "Marcar novas",
            self._selecionar_novos,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_novos.pack(side="left", padx=(6, 0))

        self.btn_resumo = self._botao(
            barra,
            "Ver resumo…",
            self._abrir_resumo,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_resumo.pack(side="right")

        self.btn_extrair_editais = self._botao(
            barra,
            "Extrair marcados",
            self._extrair_selecionados,
            estilo="primario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_extrair_editais.configure(state="disabled")
        self.btn_extrair_editais.pack(side="right", padx=(0, 6))

        self.btn_retirar_marcados = self._botao(
            barra,
            "Retirar marcados",
            self._retirar_marcados,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=28,
            padding=10,
            fonte=(self._f_semibold, 8),
        )
        self.btn_retirar_marcados.configure(state="disabled")
        self.btn_retirar_marcados.pack(side="right", padx=(0, 6))

        self.quadro_editais = self._cartao(
            aba,
            padding=10,
            raio=14,
        )
        self.quadro_editais.grid(row=3, column=0, sticky="nsew")
        quadro = self.quadro_editais.corpo
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(1, weight=1)

        cabecalho_tabela = tk.Frame(quadro, bg=COR_CARTAO)
        cabecalho_tabela.grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6)
        )
        tk.Label(
            cabecalho_tabela,
            text="Licitações disponíveis",
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            font=(self._f_semibold, 10),
            anchor="w",
        ).pack(side="left")
        self.lbl_editais = tk.Label(
            cabecalho_tabela,
            text="",
            bg=COR_CARTAO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
            anchor="e",
        )
        self.lbl_editais.pack(side="right")

        colunas = (
            "marcado",
            "promotor",
            "numero",
            "modalidade",
            "lotes",
            "disputa",
            "fim",
            "situacao",
            "categorias",
            "objeto",
        )
        self.tree_editais = ttk.Treeview(
            quadro,
            columns=colunas,
            show="headings",
            height=8,
            selectmode="extended",
        )
        titulos = {
            "marcado": ("☐", 28),
            "promotor": ("PROMOTOR", 160),
            "numero": ("Nº DO PROCESSO", 92),
            "modalidade": ("MODALIDADE", 82),
            "lotes": ("LOTES", 34),
            "disputa": ("DISPUTA", 90),
            "fim": ("FIM PROPOSTAS", 92),
            "situacao": ("SITUAÇÃO", 66),
            "categorias": ("CATEGORIAS", 105),
            "objeto": ("OBJETO", 175),
        }
        for coluna, (titulo, largura) in titulos.items():
            self.tree_editais.heading(
                coluna,
                text=titulo,
                anchor="center" if coluna == "marcado" else "w",
            )
            self.tree_editais.column(
                coluna,
                width=self._px(largura),
                anchor="center" if coluna == "marcado" else "w",
                stretch=coluna == "objeto",
            )
        self.tree_editais.tag_configure("novo", background=COR_SITUACAO_NOVA)
        self.tree_editais.tag_configure(
            "pendente", background=COR_SITUACAO_PENDENTE
        )
        self.tree_editais.tag_configure(
            "extraido", background=COR_SITUACAO_EXTRAIDA
        )
        self.tree_editais.tag_configure(
            "ignorado", background=COR_SUPERFICIE_2, foreground=COR_TEXTO_SUAVE
        )
        self.tree_editais.grid(row=1, column=0, sticky="nsew")
        self.tree_editais.bind("<Button-1>", self._ao_clicar_linha)
        self.tree_editais.bind("<Double-1>", self._abrir_edital)
        self.tree_editais.bind(
            "<<TreeviewSelect>>", self._atualizar_botoes_selecao
        )

        rolagem = ttk.Scrollbar(
            quadro, orient="vertical", command=self.tree_editais.yview
        )
        rolagem.grid(row=1, column=1, sticky="ns")
        rolagem_h = ttk.Scrollbar(
            quadro,
            orient="horizontal",
            command=self.tree_editais.xview,
        )
        rolagem_h.grid(row=2, column=0, sticky="ew")
        self.tree_editais.configure(
            yscrollcommand=rolagem.set, xscrollcommand=rolagem_h.set
        )

        self.vazio_editais = self._criar_estado_vazio(
            quadro,
            "Nenhuma busca ainda",
            "Escolha atividade e estado e clique em Buscar editais.",
        )
        self._mostrar_vazio_editais(True)

    def _limpar_filtros(self) -> None:
        self.var_atividade.set(TODAS_ATIVIDADES)
        self.var_estado.set(TODOS_ESTADOS)
        self.var_filtro_situacao.set("Todas")
        self._render_editais()

    def _criar_estado_vazio(
        self, pai: tk.Misc, titulo: str, detalhe: str
    ) -> tk.Frame:
        """Bloco central para quando a tabela está vazia."""
        quadro = tk.Frame(pai, bg=COR_CARTAO)
        tk.Label(
            quadro,
            text="○",
            bg=COR_CARTAO,
            fg=COR_BORDA,
            font=(self._f_display, 24),
        ).pack()
        titulo_lbl = tk.Label(
            quadro,
            text=titulo,
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            font=(self._f_semibold, 10),
        )
        titulo_lbl.pack(pady=(2, 2))
        detalhe_lbl = tk.Label(
            quadro,
            text=detalhe,
            bg=COR_CARTAO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
            wraplength=self._px(340),
            justify="center",
        )
        detalhe_lbl.pack()
        quadro.titulo = titulo_lbl  # type: ignore[attr-defined]
        quadro.detalhe = detalhe_lbl  # type: ignore[attr-defined]
        return quadro

    def _mostrar_vazio_editais(
        self, mostrar: bool, titulo: str | None = None, detalhe: str | None = None
    ) -> None:
        if not hasattr(self, "vazio_editais"):
            return
        if titulo:
            self.vazio_editais.titulo.configure(text=titulo)  # type: ignore[attr-defined]
        if detalhe:
            self.vazio_editais.detalhe.configure(text=detalhe)  # type: ignore[attr-defined]
        if mostrar:
            self.vazio_editais.place(relx=0.5, rely=0.5, anchor="center")
            self.vazio_editais.lift()
        else:
            self.vazio_editais.place_forget()

    def _montar_aba_links(self) -> None:
        """Alternativa à busca: colar os links manualmente."""
        aba = self.aba_links.corpo
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(1, weight=1)

        topo = ttk.Frame(aba)
        topo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        topo.columnconfigure(0, weight=1)
        ttk.Label(
            topo,
            text="Cole um link por linha (Process/ProcessView).",
            style="Dica.TLabel",
        ).grid(row=0, column=0, sticky="w")
        self._botao(
            topo,
            "Colar",
            self._colar_links,
            estilo="secundario",
            fundo=COR_CARTAO,
            altura=30,
        ).grid(row=0, column=1, padx=(6, 0))
        self._botao(
            topo,
            "Limpar",
            self._limpar_links,
            estilo="secundario",
            fundo=COR_CARTAO,
            altura=30,
        ).grid(row=0, column=2, padx=(6, 0))

        self.txt_links = tk.Text(
            aba,
            height=8,
            wrap="word",
            font=("Consolas", 10),
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            insertbackground=COR_TEXTO,
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            undo=True,
            padx=8,
            pady=6,
        )
        self.txt_links.grid(row=1, column=0, sticky="nsew")

        rolagem = ttk.Scrollbar(aba, orient="vertical", command=self.txt_links.yview)
        rolagem.grid(row=1, column=1, sticky="ns")
        self.txt_links.configure(yscrollcommand=rolagem.set)

        acoes = ttk.Frame(aba)
        acoes.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.btn_extrair = self._botao(
            acoes,
            "Extrair links colados",
            self._iniciar,
            estilo="primario",
            fundo=COR_CARTAO,
            altura=34,
        )
        self.btn_extrair.pack(side="left")

    def _criar_configuracoes(self) -> None:
        self.cartao_config = self._cartao(
            self.principal,
            altura=64,
            padding=10,
            raio=14,
        )
        self.cartao_config.grid(
            row=2,
            column=0,
            sticky="ew",
            padx=self._px(20),
            pady=self._px(4),
        )
        quadro = self.cartao_config.corpo
        quadro.columnconfigure(1, weight=1)

        ttk.Label(quadro, text="Pasta:").grid(row=0, column=0, sticky="w")
        self.var_pasta = tk.StringVar(value=str(pasta_saida_padrao()))
        self.entry_pasta = ttk.Entry(quadro, textvariable=self.var_pasta)
        self.entry_pasta.grid(row=0, column=1, sticky="ew", padx=(6, 8))
        self.btn_pasta = self._botao(
            quadro,
            "Escolher…",
            self._escolher_pasta,
            estilo="secundario",
            fundo=COR_CARTAO,
            altura=30,
        )
        self.btn_pasta.grid(row=0, column=2)
        self.btn_config = self._botao(
            quadro,
            "Opções",
            self._alternar_config,
            estilo="link",
            fundo=COR_CARTAO,
            altura=26,
            padding=6,
        )
        self.btn_config.grid(row=0, column=3, padx=(8, 0))

        self.config_expandido = False
        self.var_segundo_plano = tk.BooleanVar(value=True)
        self.var_debug = tk.BooleanVar(value=False)
        self.var_timeout = tk.StringVar(value="45")

        self.config_detalhes = ttk.Frame(quadro)
        self.config_detalhes.grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(6, 0)
        )

        self.chk_segundo_plano = ttk.Checkbutton(
            self.config_detalhes,
            text="Executar em segundo plano",
            variable=self.var_segundo_plano,
        )
        self.chk_segundo_plano.pack(side="left")

        self.chk_debug = ttk.Checkbutton(
            self.config_detalhes,
            text="Salvar HTMLs para diagnóstico",
            variable=self.var_debug,
        )
        self.chk_debug.pack(side="left", padx=(18, 0))

        ttk.Label(self.config_detalhes, text="Tempo limite:").pack(
            side="left", padx=(18, 4)
        )
        self.spin_timeout = ttk.Spinbox(
            self.config_detalhes,
            from_=15,
            to=300,
            increment=5,
            width=5,
            textvariable=self.var_timeout,
        )
        self.spin_timeout.pack(side="left")
        ttk.Label(self.config_detalhes, text="s").pack(
            side="left", padx=(4, 0)
        )
        self.config_detalhes.grid_remove()

    def _alternar_config(self) -> None:
        self.config_expandido = not self.config_expandido
        if self.config_expandido:
            self.config_detalhes.grid()
            self.cartao_config.configure(height=self._px(118))
            self.btn_config.configure(text="Fechar")
        else:
            self.config_detalhes.grid_remove()
            self.cartao_config.configure(height=self._px(64))
            self.btn_config.configure(text="Opções")
        self.cartao_config.redesenhar()

    def _criar_rodape(self) -> None:
        rodape = self._cartao(
            self.principal,
            altura=60,
            padding=8,
            raio=14,
        )
        rodape.grid(
            row=3,
            column=0,
            sticky="ew",
            padx=self._px(20),
            pady=(self._px(6), self._px(12)),
        )
        conteudo = rodape.corpo
        conteudo.columnconfigure(1, weight=1)

        self.anel = AnelAtividade(
            conteudo,
            tamanho=self._px(22),
            fundo=COR_CARTAO,
            trilha=COR_BORDA,
            acento=COR_ACENTO,
            sucesso=COR_SUCESSO,
            erro=COR_ERRO,
        )
        self.anel.grid(row=0, column=0, padx=(6, 10), pady=4)

        status = tk.Frame(conteudo, bg=COR_CARTAO)
        status.grid(row=0, column=1, sticky="w")
        self.lbl_status = tk.Label(
            status,
            text=self._status_texto,
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            font=(self._f_semibold, 9),
            anchor="w",
            justify="left",
        )
        self.lbl_status.pack(anchor="w")
        self.lbl_detalhe = tk.Label(
            status,
            text=self._status_detalhe,
            bg=COR_CARTAO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
            anchor="w",
            justify="left",
        )
        self.lbl_detalhe.pack(anchor="w")

        self.lbl_tempo = tk.Label(
            conteudo,
            text="",
            bg=COR_CARTAO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
        )
        self.lbl_tempo.grid(row=0, column=2, padx=(8, 12))

        self.btn_parar = self._botao(
            conteudo,
            "Parar",
            self._parar,
            estilo="secundario",
            fundo=COR_CARTAO,
            altura=26,
            padding=8,
        )
        self.btn_parar.configure(state="disabled")
        self.btn_parar.grid(row=0, column=3, padx=(8, 4))

        self.btn_abrir_pasta = self._botao(
            conteudo,
            "Abrir pasta de saída",
            self._abrir_pasta,
            estilo="link",
            fundo=COR_CARTAO,
            altura=26,
            padding=6,
        )
        self.btn_abrir_pasta.grid(row=0, column=4, sticky="e", padx=(0, 4))

        # Atalhos de teclado: F5 busca e Esc interrompe o que estiver rodando.
        self.bind("<F5>", lambda _evento: self._iniciar_busca())
        self.bind("<Escape>", self._atalho_parar)

    def _iniciar_indicador(self, texto: str, total: int | None = None) -> None:
        """Liga o anel e o cronômetro; sem total, o anel gira indefinidamente."""
        self._status_texto = texto
        self._status_estado = "trabalhando"
        self._status_detalhe = (
            texto_progresso(0, total) if total else "Trabalhando…"
        )
        self.lbl_status.configure(text=texto)
        self.lbl_detalhe.configure(text=self._status_detalhe)
        self.lbl_tempo.configure(text="0:00")
        self._iniciar_tempo()
        self.anel.iniciar(total)
        self._definir_status_geral("trabalhando")

    def _iniciar_tempo(self) -> None:
        self._cancelar_tempo()
        self._tempo_inicio = time.monotonic()
        self._atualizar_tempo()

    def _atualizar_tempo(self) -> None:
        if self._tempo_inicio is None:
            return
        decorrido = time.monotonic() - self._tempo_inicio
        self.lbl_tempo.configure(text=formatar_tempo(decorrido))
        self._tempo_apos = self.after(1000, self._atualizar_tempo)

    def _cancelar_tempo(self) -> None:
        if self._tempo_apos is not None:
            try:
                self.after_cancel(self._tempo_apos)
            except tk.TclError:
                pass
            self._tempo_apos = None

    def _parar_indicador(self) -> None:
        """Desliga o anel e o cronômetro e volta o status para pronto."""
        self._cancelar_tempo()
        self._tempo_inicio = None
        self.lbl_tempo.configure(text="")
        self.anel.parar()
        self._status_estado = "pronto"
        self._definir_status_geral("pronto")

    def _concluir_indicador(
        self, texto: str, estado: str = "ok", detalhe: str | None = None
    ) -> None:
        decorrido = ""
        if self._tempo_inicio is not None:
            decorrido = formatar_tempo(time.monotonic() - self._tempo_inicio)
        self._cancelar_tempo()
        self._tempo_inicio = None
        self.lbl_tempo.configure(text="")
        self._status_texto = texto
        self._status_estado = estado
        self._status_detalhe = detalhe or (
            f"Concluído em {decorrido}" if decorrido else ""
        )
        self.lbl_status.configure(text=texto)
        self.lbl_detalhe.configure(text=self._status_detalhe)
        self.anel.concluir(estado)
        self._definir_status_geral(estado)

    def _falhar_indicador(self, texto: str) -> None:
        self._concluir_indicador(texto, estado="erro", detalhe="Veja a aba Detalhes.")

    def _mostrar_progresso(self, feito: int, total: int, texto: str) -> None:
        self._status_texto = texto
        self._status_detalhe = texto_progresso(feito, total)
        self.lbl_status.configure(text=texto)
        self.lbl_detalhe.configure(text=self._status_detalhe)
        self.anel.progresso(feito, total)
        self._definir_status_geral("trabalhando")

    def _atalho_parar(self, _evento: object = None) -> None:
        if self._em_execucao:
            self._parar()

    def _montar_aba_planilhas(self) -> None:
        """Aba com as planilhas geradas (duplo clique abre o arquivo)."""
        aba = self.aba_planilhas.corpo
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(1, weight=1)

        topo = ttk.Frame(aba)
        topo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(
            topo,
            text="Selecione a planilha do processo para gerar proposta e declarações.",
            style="Dica.TLabel",
        ).pack(side="left")
        self.btn_documentos = self._botao(
            topo,
            "Gerar documentos…",
            self._gerar_documentos,
            estilo="primario",
            fundo=COR_CARTAO,
            altura=32,
        )
        self.btn_documentos.configure(state="disabled")
        self.btn_documentos.pack(side="right")

        self.btn_limpar_antigas = self._botao(
            topo,
            f"Limpar antigas ({DIAS_PADRAO} dias)",
            self._limpar_antigas,
            estilo="secundario",
            fundo=COR_CARTAO,
            altura=32,
        )
        self.btn_limpar_antigas.pack(side="right", padx=(0, 8))

        self.btn_remover_planilha = self._botao(
            topo,
            "Remover planilha",
            self._remover_planilha_selecionada,
            estilo="secundario",
            fundo=COR_CARTAO,
            altura=32,
        )
        self.btn_remover_planilha.configure(state="disabled")
        self.btn_remover_planilha.pack(side="right", padx=(0, 8))

        self.btn_atualizar_planilhas = self._botao(
            topo,
            "Atualizar",
            self._carregar_planilhas_existentes,
            estilo="link",
            fundo=COR_CARTAO,
            altura=26,
            padding=6,
        )
        self.btn_atualizar_planilhas.pack(side="right", padx=(0, 8))

        colunas = ("arquivo", "detalhe")
        self.arvore = ttk.Treeview(aba, columns=colunas, show="headings")
        self.arvore.heading("arquivo", text="Arquivo")
        self.arvore.heading("detalhe", text="Conteúdo / situação")
        self.arvore.column("arquivo", width=self._px(430), anchor="w")
        self.arvore.column("detalhe", width=self._px(380), anchor="w")
        self.arvore.grid(row=1, column=0, sticky="nsew")
        self.arvore.tag_configure("zebra", background=COR_ZEBRA)
        self.arvore.bind("<Double-1>", self._abrir_selecionado)
        self.arvore.bind("<<TreeviewSelect>>", self._atualizar_botoes_selecao)

        rolagem = ttk.Scrollbar(aba, orient="vertical", command=self.arvore.yview)
        rolagem.grid(row=1, column=1, sticky="ns")
        self.arvore.configure(yscrollcommand=rolagem.set)

    def _montar_aba_empresa(self) -> None:
        """Dados fixos que entram na proposta e nas declarações."""
        aba = self.aba_empresa.corpo
        aba.columnconfigure(1, weight=1)
        aba.columnconfigure(3, weight=1)

        campos = [
            ("razao_social", "Razão social"),
            ("cnpj", "CNPJ"),
            ("endereco", "Endereço"),
            ("cidade", "Cidade"),
            ("uf", "UF"),
            ("cep", "CEP"),
            ("inscricao_municipal", "Inscrição municipal"),
            ("telefone_1", "Telefone 1"),
            ("telefone_2", "Telefone 2"),
            ("telefone_3", "Telefone 3"),
            ("email", "E-mail"),
            ("banco", "Banco"),
            ("agencia", "Agência"),
            ("conta", "Conta corrente"),
            ("representante_nome", "Representante"),
            ("representante_cpf", "CPF do representante"),
            ("representante_rg", "RG do representante"),
            ("representante_cargo", "Cargo"),
            ("representante_nacionalidade", "Nacionalidade"),
            ("representante_estado_civil", "Estado civil"),
            ("representante_endereco", "Endereço do representante"),
            ("validade_dias", "Validade da proposta (dias)"),
        ]
        self._campos_empresa: dict[str, tk.StringVar] = {}
        for indice, (atributo, rotulo) in enumerate(campos):
            linha, coluna = divmod(indice, 2)
            base = coluna * 2
            ttk.Label(aba, text=rotulo + ":").grid(
                row=linha, column=base, sticky="e", padx=(0, 6), pady=3
            )
            variavel = tk.StringVar(value=str(getattr(self._empresa, atributo)))
            ttk.Entry(aba, textvariable=variavel).grid(
                row=linha, column=base + 1, sticky="ew", pady=3
            )
            self._campos_empresa[atributo] = variavel

        self._botao(
            aba,
            "Salvar dados da empresa",
            self._salvar_empresa,
            estilo="primario",
            fundo=COR_CARTAO,
            altura=34,
        ).grid(
            row=(len(campos) + 1) // 2 + 1,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(12, 0),
        )

    def _montar_aba_log(self) -> None:
        """Aba com o log da busca/extração."""
        aba = self.aba_log.corpo
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(0, weight=1)

        self.txt_log = tk.Text(
            aba,
            height=8,
            wrap="word",
            font=("Consolas", 9),
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            state="disabled",
            background=COR_SUPERFICIE_2,
            foreground=COR_TEXTO,
            insertbackground=COR_TEXTO,
            selectbackground=COR_SELECAO,
        )
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        self.txt_log.tag_configure("aviso", foreground=COR_AVISO)
        self.txt_log.tag_configure("erro", foreground=COR_ERRO)
        self.txt_log.tag_configure("sucesso", foreground=COR_SUCESSO)

        rolagem = ttk.Scrollbar(aba, orient="vertical", command=self.txt_log.yview)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.txt_log.configure(yscrollcommand=rolagem.set)

    # ------------------------------------------------------------- utilidades
    def _aplicar_config(self) -> None:
        pasta = self._config.get("pasta")
        if isinstance(pasta, str) and pasta.strip():
            self.var_pasta.set(pasta)

        # A busca guarda o texto escolhido; valores antigos/inválidos caem no
        # padrão ("todas"/"todos").
        atividade = self._config.get("atividade")
        if atividade in self.cmb_atividade.cget("values"):
            self.var_atividade.set(atividade)
        estado = self._config.get("estado")
        if estado in self.cmb_estado.cget("values"):
            self.var_estado.set(estado)

        # O segundo plano é o padrão do programa; configurações antigas que
        # guardavam "mostrar o navegador" não são reaproveitadas.
        self.var_segundo_plano.set(bool(self._config.get("segundo_plano", True)))
        self.var_debug.set(bool(self._config.get("debug", False)))

        try:
            timeout = int(self._config.get("timeout", 45))
        except (TypeError, ValueError):
            timeout = 45
        self.var_timeout.set(str(min(max(timeout, 15), 300)))

    def _salvar_config(self) -> None:
        dados = {
            "pasta": self.var_pasta.get().strip(),
            "atividade": self.var_atividade.get(),
            "estado": self.var_estado.get(),
            "segundo_plano": self.var_segundo_plano.get(),
            "debug": self.var_debug.get(),
            "timeout": self._timeout(),
            "tema": self._tema.nome,
        }
        try:
            _ARQUIVO_CONFIG.parent.mkdir(parents=True, exist_ok=True)
            _ARQUIVO_CONFIG.write_text(
                json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            logger.debug("Não foi possível salvar as preferências.", exc_info=True)

    def _timeout(self) -> int:
        try:
            valor = int(self.var_timeout.get())
        except (TypeError, ValueError):
            return 45
        return min(max(valor, 15), 300)

    def _atividade_escolhida(self) -> str | None:
        """Id da atividade selecionada; ``None`` quando for "todas"."""
        nome = self.var_atividade.get().strip()
        return _ID_ATIVIDADE_POR_NOME.get(nome)

    def _estado_escolhido(self) -> str | None:
        """Id do estado selecionado; ``None`` quando for "todos"."""
        return ESTADOS.get(self.var_estado.get().strip())

    def _opcoes_execucao(self) -> dict:
        return {
            "headless": self.var_segundo_plano.get(),
            "timeout": self._timeout(),
            "debug": self.var_debug.get(),
        }

    def _pasta_de_saida(self) -> Path | None:
        """Valida/cria a pasta-base escolhida e devolve o caminho."""
        texto = self.var_pasta.get().strip()
        pasta = Path(texto).expanduser() if texto else pasta_saida_padrao()
        try:
            pasta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(
                "Pasta inválida", f"Não foi possível usar a pasta:\n{pasta}\n\n{exc}"
            )
            return None
        self.var_pasta.set(str(pasta))
        self._pasta_atual = pasta
        return pasta

    def _registrar(self, texto: str, tag: str | None = None) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", texto + "\n", tag or ())
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _limpar_links(self) -> None:
        self.txt_links.delete("1.0", "end")

    def _colar_links(self) -> None:
        try:
            texto = self.clipboard_get()
        except tk.TclError:
            return
        if self.txt_links.get("1.0", "end").strip():
            self.txt_links.insert("end", "\n")
        self.txt_links.insert("end", texto.strip())

    def _escolher_pasta(self) -> None:
        escolhida = filedialog.askdirectory(
            title="Escolha a pasta-base para as planilhas",
            initialdir=self.var_pasta.get() or str(pasta_saida_padrao()),
        )
        if escolhida:
            self.var_pasta.set(escolhida)
            self._carregar_planilhas_existentes()

    def _abrir_pasta(self) -> None:
        pasta = Path(self.var_pasta.get().strip() or pasta_saida_padrao())
        if not pasta.is_dir():
            messagebox.showinfo(
                "BLL Compras", f"A pasta ainda não existe:\n{pasta}"
            )
            return
        try:
            abrir_arquivo(pasta)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("BLL Compras", f"Não foi possível abrir a pasta.\n\n{exc}")

    def _abrir_selecionado(self, _evento: object = None) -> None:
        selecionado = self.arvore.selection()
        if not selecionado:
            return
        caminho = Path(selecionado[0])
        if not caminho.exists():
            messagebox.showwarning("BLL Compras", "O arquivo não foi encontrado.")
            return
        try:
            abrir_arquivo(caminho)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("BLL Compras", f"Não foi possível abrir o arquivo.\n\n{exc}")

    def _carregar_planilhas_existentes(self) -> None:
        """Lista na aba Planilhas todas as planilhas já gravadas na pasta."""
        if self._em_execucao:
            return
        pasta = Path(
            self.var_pasta.get().strip() or pasta_saida_padrao()
        )
        for item in self.arvore.get_children():
            self.arvore.delete(item)
        if not pasta.is_dir():
            self.abas.tab(self.aba_planilhas, text="Planilhas geradas")
            return

        arquivos = list(pasta.glob("*/Licitacao_*.xlsx"))
        arquivos.extend(pasta.glob("Licitacao_*.xlsx"))
        linhas: list[tuple[float, Path, str]] = []
        vistos: set[Path] = set()
        for arquivo in arquivos:
            try:
                chave = arquivo.resolve()
                if chave in vistos or not arquivo.is_file():
                    continue
                vistos.add(chave)
                info = arquivo.stat()
            except OSError:
                continue
            detalhe = (
                f"{info.st_size / 1024:.0f} KB · "
                f"{datetime.fromtimestamp(info.st_mtime):%d/%m/%Y %H:%M}"
            )
            linhas.append((info.st_mtime, arquivo, detalhe))

        linhas.sort(key=lambda linha: linha[0], reverse=True)
        for indice, (_mtime, arquivo, detalhe) in enumerate(linhas):
            self.arvore.insert(
                "",
                "end",
                iid=str(arquivo),
                values=(arquivo.name, detalhe),
                tags=("zebra",) if indice % 2 else (),
            )
        self.abas.tab(
            self.aba_planilhas,
            text=f"Planilhas geradas ({len(linhas)})"
            if linhas
            else "Planilhas geradas",
        )
        self._atualizar_botoes_selecao()

    def _remover_planilha_selecionada(self) -> None:
        """Move para a Lixeira a pasta do processo da planilha selecionada."""
        selecionado = self.arvore.selection()
        if not selecionado:
            return
        iid = selecionado[0]
        if iid.startswith("erro-"):
            messagebox.showwarning(
                "BLL Compras", "Selecione uma planilha gerada, não uma linha de erro."
            )
            return
        caminho = Path(iid)
        pasta_base = Path(
            self.var_pasta.get().strip() or pasta_saida_padrao()
        )
        pasta_processo = caminho.parent
        if (
            pasta_processo.resolve() == pasta_base.resolve()
            or pasta_base.resolve() not in pasta_processo.resolve().parents
            or not caminho.is_file()
        ):
            messagebox.showwarning(
                "BLL Compras",
                "Esta planilha não está dentro de uma pasta de processo.",
            )
            return
        if not messagebox.askyesno(
            "Remover planilha",
            "Mover a pasta deste processo para a Lixeira?\n\n"
            f"{pasta_processo.name}\n\n"
            "A planilha e os documentos gerados nessa pasta também serão removidos.",
            icon="warning",
        ):
            return
        try:
            mover_para_lixeira(pasta_processo)
        except OSError as exc:
            messagebox.showerror(
                "BLL Compras", f"Não foi possível remover a pasta:\n\n{exc}"
            )
            return
        self.arvore.delete(iid)
        self.abas.tab(
            self.aba_planilhas,
            text=f"Planilhas geradas ({len(self.arvore.get_children())})",
        )
        if self._editais:
            self._situacoes = situacoes_editais(pasta_base, self._editais)
            self._render_editais()
            self._atualizar_resumo()
            self._notificar()
        self._registrar(
            f"Planilha removida para a Lixeira: {caminho.name}", "aviso"
        )
        self._concluir_indicador(
            "Planilha movida para a Lixeira.",
            detalhe="Ela pode ser restaurada pela Lixeira do Windows.",
        )

    def _limpar_antigas(self) -> None:
        """Move para a Lixeira os processos encerrados há mais de 15 dias."""
        if self._em_execucao:
            return
        pasta = self._pasta_de_saida()
        if pasta is None:
            return

        antigas = selecionar_antigas(pasta, DIAS_PADRAO)
        if not antigas:
            messagebox.showinfo(
                "BLL Compras",
                f"Nenhum processo com mais de {DIAS_PADRAO} dias foi "
                f"encontrado em:\n{pasta}",
            )
            return

        amostra = "\n".join(
            f"• {item.pasta.name} (fim em {item.data:%d/%m/%Y})"
            for item in antigas[:8]
        )
        if len(antigas) > 8:
            amostra += f"\n… e mais {len(antigas) - 8} processo(s)."

        if not messagebox.askyesno(
            "BLL Compras",
            f"{len(antigas)} processo(s) com mais de {DIAS_PADRAO} dias "
            "serão movidos para a Lixeira:\n\n"
            f"{amostra}\n\n"
            "As planilhas e documentos poderão ser recuperados pela Lixeira "
            "do Windows.\n\nDeseja continuar?",
            icon="warning",
        ):
            return

        self.config(cursor="watch")
        self.update_idletasks()
        try:
            resultado = limpar_antigas(pasta, DIAS_PADRAO)
        finally:
            self.config(cursor="")

        self._remover_planilhas(resultado.movidos)
        if self._editais:
            self._situacoes = situacoes_editais(pasta, self._editais)
            self._render_editais()
            self._atualizar_resumo()
            self._notificar()

        if resultado.movidos:
            self._concluir_indicador(
                f"{len(resultado.movidos)} processo(s) antigo(s) movido(s) "
                "para a Lixeira.",
                detalhe="As planilhas foram preservadas em Documentos.",
            )
            self._registrar(
                f"Limpeza: {len(resultado.movidos)} processo(s) movido(s) "
                "para a Lixeira.",
                "sucesso",
            )
        elif resultado.falhas:
            self._falhar_indicador("A limpeza não moveu nenhum processo.")
        if resultado.falhas:
            detalhe = "\n".join(
                f"• {caminho.name}: {erro}"
                for caminho, erro in resultado.falhas[:5]
            )
            messagebox.showwarning(
                "BLL Compras",
                f"{len(resultado.falhas)} pasta(s) não puderam ser "
                f"movidas:\n\n{detalhe}",
            )
        else:
            messagebox.showinfo(
                "BLL Compras",
                f"{len(resultado.movidos)} processo(s) movido(s) para a Lixeira.",
            )

    def _remover_planilhas(self, movidas: list[Path]) -> None:
        """Tira da lista as planilhas que estavam nas pastas removidas."""
        if not movidas:
            return
        raizes = {pasta.resolve() for pasta in movidas}
        restantes = 0
        for iid in self.arvore.get_children():
            if iid.startswith("erro-"):
                restantes += 1
                continue
            caminho = Path(iid)
            if any(caminho == raiz or raiz in caminho.parents for raiz in raizes):
                self.arvore.delete(iid)
            else:
                restantes += 1
        self.abas.tab(self.aba_planilhas, text=f"Planilhas geradas ({restantes})")
        self._atualizar_botoes_selecao()

    def _gerar_documentos(self) -> None:
        """Abre a escolha de lotes/preços para a planilha selecionada."""
        selecionado = self.arvore.selection()
        if not selecionado:
            messagebox.showwarning(
                "BLL Compras", "Selecione uma planilha na lista para gerar os documentos."
            )
            return

        caminho = Path(selecionado[0])
        processo = carregar_processo(caminho.parent) if caminho.exists() else None
        if processo is None:
            messagebox.showwarning(
                "BLL Compras",
                "Os dados do processo não foram encontrados.\n\n"
                "Extraia a licitação novamente para gerar os documentos.",
            )
            return

        JanelaDocumentos(self, processo, self._empresa, caminho.parent)

    def _salvar_empresa(self) -> None:
        for atributo, variavel in self._campos_empresa.items():
            texto = variavel.get().strip()
            if atributo == "validade_dias":
                try:
                    setattr(self._empresa, atributo, int(texto))
                except ValueError:
                    messagebox.showerror(
                        "BLL Compras", "A validade da proposta deve ser um número de dias."
                    )
                    return
            else:
                setattr(self._empresa, atributo, texto)

        try:
            salvar_empresa(self._empresa)
        except OSError as exc:
            messagebox.showerror(
                "BLL Compras", f"Não foi possível salvar os dados da empresa.\n\n{exc}"
            )
            return
        messagebox.showinfo("BLL Compras", "Dados da empresa salvos.")

    # -------------------------------------------------------------- execução
    def _iniciar(self) -> None:
        if self._em_execucao:
            return

        urls = normalizar_urls(self.txt_links.get("1.0", "end").splitlines())
        if not urls:
            messagebox.showwarning(
                "BLL Compras", "Cole o link da licitação antes de extrair."
            )
            return

        invalidas = [url for url in urls if not url_de_processo(url)]
        if invalidas:
            lista = "\n".join(f"• {url}" for url in invalidas[:5])
            messagebox.showerror(
                "Link inválido",
                "Estes links não parecem ser de um processo da BLL Compras:\n\n"
                f"{lista}\n\nO link deve conter bllcompras.com e Process/ProcessView.",
            )
            return

        self._extrair_urls(urls)

    def _iniciar_busca(self) -> None:
        """Consulta os editais no site conforme atividade/estado escolhidos."""
        if self._em_execucao:
            return

        atividade = self._atividade_escolhida()
        estado = self._estado_escolhido()
        if atividade is None and estado is None and not messagebox.askyesno(
            "BLL Compras",
            "Buscar em todas as atividades e em todos os estados?\n\n"
            "São centenas de combinações e a consulta pode levar vários "
            "minutos. Para ir mais rápido, escolha uma atividade ou um estado.",
        ):
            return

        pasta = self._pasta_de_saida()
        if pasta is None:
            return

        self._salvar_config()
        self._cancelar.clear()
        self._cancelar_datas.set()
        self._geracao_busca += 1
        self._configurar_log(pasta, self.var_debug.get())
        self._definir_execucao(True)
        self._iniciar_indicador("Consultando os editais no site…")
        if not self._editais:
            self._mostrar_vazio_editais(
                True,
                "Consultando editais…",
                "Aguarde enquanto o site responde; os resultados aparecem aqui.",
            )
        self._registrar("")
        self._registrar(
            f"Busca: {self.var_atividade.get()} / {self.var_estado.get()}"
        )

        self._thread = threading.Thread(
            target=self._executar_busca,
            args=(atividade, estado, self._opcoes_execucao()),
            daemon=True,
        )
        self._thread.start()

    def _executar_busca(
        self, atividade: str | None, estado: str | None, opcoes: dict
    ) -> None:
        """Roda a busca fora da thread da interface."""
        try:
            editais = buscar_editais(
                atividade,
                estado,
                headless=opcoes["headless"],
                timeout=opcoes["timeout"],
                cancelado=self._cancelar,
                ao_progresso=lambda feito, total: self._fila.put(
                    ("progresso_busca", (feito, total))
                ),
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha na busca de editais.")
            self._fila.put(("busca_falhou", str(exc)))
        else:
            self._fila.put(("editais", editais))

    def _valores_edital(self, indice: int, edital: Edital) -> tuple:
        """Colunas da lista de editais, na mesma ordem do cabeçalho."""
        if edital.fim_propostas_texto:
            fim = edital.fim_propostas_texto
        elif indice in self._datas_tentadas:
            fim = "—"
        else:
            fim = "…"
        chave = chave_edital(edital)
        situacao = self._situacoes.get(chave, SITUACAO_NOVO)
        rotulo = {
            SITUACAO_NOVO: "Nova",
            SITUACAO_PENDENTE: "Pendente",
            SITUACAO_EXTRAIDO: "Extraída",
            SITUACAO_IGNORADO: "Descartada",
        }.get(situacao, "Nova")
        return (
            "☑" if chave in self._marcados else "☐",
            edital.promotor,
            edital.numero,
            edital.modalidade,
            edital.lotes,
            edital.disputa_texto,
            fim,
            rotulo,
            self._categorias.get(chave, "Sem categoria"),
            edital.objeto,
        )

    def _mostrar_editais(self, editais: list[Edital]) -> None:
        """Preenche a aba de resultados com situação e resumo por categoria."""
        self._definir_execucao(False)
        self._cancelar_datas.set()
        self._geracao_busca += 1
        geracao = self._geracao_busca
        self._cancelar_datas = threading.Event()
        self._datas_tentadas.clear()
        self._extraidos_busca.clear()
        self._marcados.clear()

        pasta = self._pasta_atual or pasta_saida_padrao()
        # Reaproveita as datas já carregadas em buscas anteriores.
        self._editais = preencher_datas(pasta, list(editais))
        # A situação é calculada ANTES de registrar a busca; senão todo mundo
        # viraria "já visto" imediatamente.
        self._situacoes = situacoes_editais(pasta, self._editais)
        registrar_busca(pasta, self._editais)
        self._categorias = {
            chave_edital(edital): resumo_rapido(edital.objeto)
            for edital in self._editais
        }
        self._render_editais()
        self._atualizar_resumo()

        self.abas.tab(
            self.aba_busca, text=f"Buscar editais ({len(self._editais)})"
        )
        self.abas.select(self.aba_busca)
        self._atualizar_botoes_selecao()

        if self._editais:
            self._concluir_indicador(
                f"{len(self._editais)} edital(is) encontrado(s).",
                detalhe="Selecione os processos e clique em Extrair selecionados.",
            )
            self._registrar(
                f"{len(self._editais)} edital(is) encontrados.",
                "sucesso",
            )
            self._notificar()
            self._iniciar_carga_datas(pasta, geracao)
        else:
            self._concluir_indicador(
                "Nenhum edital encontrado.",
                detalhe="Tente outra combinação de atividade e estado.",
            )
            self._registrar("Nenhum edital encontrado nesta busca.", "aviso")
            self._mostrar_vazio_editais(
                True,
                "Nenhum edital encontrado",
                "Tente outra combinação de atividade e estado.",
            )
            messagebox.showinfo(
                "BLL Compras",
                "Nenhum edital encontrado para esta atividade e estado.\n\n"
                "Tente outra combinação ou escolha 'Todas as atividades'.",
            )

    def _atualizar_resumo(self) -> None:
        contagem = contar_situacoes(self._situacoes)
        ignorados = contagem.get(SITUACAO_IGNORADO, 0)
        valores = {
            "encontrados": max(0, len(self._editais) - ignorados),
            "novos": contagem.get(SITUACAO_NOVO, 0),
            "pendentes": contagem.get(SITUACAO_PENDENTE, 0),
            "extraidos": contagem.get(SITUACAO_EXTRAIDO, 0),
        }
        for chave, valor in valores.items():
            if chave in self.card_valores:
                self.card_valores[chave].configure(text=str(valor))
        if hasattr(self, "btn_novos"):
            self.btn_novos.configure(
                state="normal" if valores["novos"] else "disabled"
            )

    def _render_editais(self) -> None:
        filtro = self.var_filtro_situacao.get()
        alvo = {
            "Novas": SITUACAO_NOVO,
            "Pendentes": SITUACAO_PENDENTE,
            "Extraídas": SITUACAO_EXTRAIDO,
            "Descartadas": SITUACAO_IGNORADO,
        }.get(filtro)

        for item in self.tree_editais.get_children():
            self.tree_editais.delete(item)
        self._novos_iids = []
        visiveis = 0
        for indice, edital in enumerate(self._editais):
            chave = chave_edital(edital)
            situacao = self._situacoes.get(chave, SITUACAO_NOVO)
            if alvo is None and situacao == SITUACAO_IGNORADO:
                continue
            if alvo is not None and situacao != alvo:
                continue
            if situacao == SITUACAO_NOVO:
                self._novos_iids.append(str(indice))
            self.tree_editais.insert(
                "",
                "end",
                iid=str(indice),
                tags=(situacao,),
                values=self._valores_edital(indice, edital),
            )
            visiveis += 1

        total = len(self._editais)
        ignorados = sum(
            1
            for situacao in self._situacoes.values()
            if situacao == SITUACAO_IGNORADO
        )
        if total and visiveis:
            self._mostrar_vazio_editais(False)
            self.lbl_editais.configure(
                text=(
                    f"{total} processo(s) · {visiveis} exibido(s) · "
                    f"{ignorados} descartado(s)"
                )
            )
        elif total:
            self._mostrar_vazio_editais(
                True,
                "Nenhum processo nesta situação",
                "Mude o filtro de situação para ver os demais processos.",
            )
            self.lbl_editais.configure(
                text=f"{total} processo(s) · {ignorados} descartado(s)"
            )
        else:
            self.lbl_editais.configure(text="Nenhuma busca realizada.")
        self._atualizar_botoes_selecao()

    def _iniciar_carga_datas(self, pasta: Path, geracao: int) -> None:
        """Busca em segundo plano o fim das propostas que ainda não têm data."""
        pendentes = [
            indice
            for indice, edital in enumerate(self._editais)
            if edital.fim_propostas is None
        ]
        if not pendentes:
            return
        threading.Thread(
            target=self._carregar_datas,
            args=(pasta, geracao, self._timeout(), list(self._editais), pendentes),
            daemon=True,
        ).start()

    def _carregar_datas(
        self,
        pasta: Path,
        geracao: int,
        timeout: int,
        editais: list[Edital],
        pendentes: list[int],
    ) -> None:
        """Consulta o ProcessInformation em paralelo e atualiza a lista."""
        total = len(pendentes)
        datas = {}
        self._fila.put(("datas_total", (geracao, total)))

        with ThreadPoolExecutor(max_workers=4) as executor:
            futuros = {
                executor.submit(
                    data_fim_propostas, editais[indice].url, timeout
                ): indice
                for indice in pendentes
            }
            for feito, futuro in enumerate(as_completed(futuros), 1):
                if self._cancelar_datas.is_set() or geracao != self._geracao_busca:
                    for pendente in futuros:
                        pendente.cancel()
                    break
                indice = futuros[futuro]
                try:
                    data = futuro.result()
                except Exception as exc:  # noqa: BLE001
                    logger.debug(
                        "Fim das propostas indisponível para %s: %s",
                        editais[indice].url,
                        exc,
                    )
                    data = None
                if data is not None:
                    datas[chave_edital(editais[indice])] = data
                self._fila.put(("data_edital", (geracao, indice, data)))
                self._fila.put(("datas_progresso", (geracao, feito, total)))

        if (
            datas
            and not self._cancelar_datas.is_set()
            and geracao == self._geracao_busca
        ):
            registrar_datas(pasta, datas)
        self._fila.put(("datas_fim", (geracao, len(datas))))

    def _notificar(self) -> None:
        """Atualiza o estado do botão de novas (os cards mostram os números)."""
        contagem = contar_situacoes(self._situacoes)
        if hasattr(self, "btn_novos"):
            self.btn_novos.configure(
                state=(
                    "normal"
                    if contagem.get(SITUACAO_NOVO, 0)
                    else "disabled"
                )
            )

    def _ao_clicar_linha(self, evento) -> str | None:
        """Clique na coluna de marcação alterna o checkbox da linha."""
        if self.tree_editais.identify_region(evento.x, evento.y) == "heading":
            if self.tree_editais.identify_column(evento.x) == "#1":
                self._alternar_todos_marcados()
                return "break"
            return None
        iid = self.tree_editais.identify_row(evento.y)
        coluna = self.tree_editais.identify_column(evento.x)
        if iid and coluna == "#1":
            self._alternar_marcado(iid)
            self.tree_editais.selection_set(iid)
            self.tree_editais.focus(iid)
            self._atualizar_botoes_selecao()
            return "break"
        return None

    def _alternar_marcado(self, iid: str) -> None:
        try:
            indice = int(iid)
        except (TypeError, ValueError):
            return
        if not 0 <= indice < len(self._editais):
            return
        chave = chave_edital(self._editais[indice])
        if chave in self._marcados:
            self._marcados.discard(chave)
        else:
            self._marcados.add(chave)
        if self.tree_editais.exists(iid):
            self.tree_editais.item(
                iid, values=self._valores_edital(indice, self._editais[indice])
            )

    def _atualizar_linhas_marcadas(self) -> None:
        for iid in self.tree_editais.get_children():
            try:
                indice = int(iid)
            except (TypeError, ValueError):
                continue
            if 0 <= indice < len(self._editais):
                self.tree_editais.item(
                    iid,
                    values=self._valores_edital(
                        indice, self._editais[indice]
                    ),
                )

    def _alternar_todos_marcados(self) -> None:
        visiveis = {
            chave_edital(self._editais[int(iid)])
            for iid in self.tree_editais.get_children()
        }
        if not visiveis:
            return
        if visiveis <= self._marcados:
            self._marcados -= visiveis
        else:
            self._marcados |= visiveis
        self._atualizar_linhas_marcadas()
        self._atualizar_botoes_selecao()

    def _selecionar_novos(self) -> None:
        """Marca as licitações que nunca apareceram antes."""
        chaves = {
            chave_edital(edital)
            for edital in self._editais
            if self._situacoes.get(chave_edital(edital)) == SITUACAO_NOVO
        }
        if not chaves:
            messagebox.showinfo(
                "BLL Compras", "Nenhuma licitação nova nesta busca."
            )
            return
        self._marcados |= chaves
        if self.var_filtro_situacao.get() not in ("Todas", "Novas"):
            self.var_filtro_situacao.set("Novas")
            self._render_editais()
        else:
            self._atualizar_linhas_marcadas()
        self._atualizar_botoes_selecao()

    def _selecionar_pendentes(self) -> None:
        """Marca os processos que ainda não têm planilha (novos ou pendentes)."""
        chaves = {
            chave_edital(edital)
            for edital in self._editais
            if self._situacoes.get(chave_edital(edital))
            in (SITUACAO_NOVO, SITUACAO_PENDENTE)
        }
        if not chaves:
            messagebox.showinfo(
                "BLL Compras",
                "Todos os processos desta busca já têm planilha gerada.",
            )
            return
        self._marcados |= chaves
        if self.var_filtro_situacao.get() == "Extraídas":
            self.var_filtro_situacao.set("Todas")
            self._render_editais()
        else:
            self._atualizar_linhas_marcadas()
        self._atualizar_botoes_selecao()

    def _selecionar_todos_editais(self) -> None:
        """Marca todas as linhas visíveis."""
        for iid in self.tree_editais.get_children():
            try:
                self._marcados.add(
                    chave_edital(self._editais[int(iid)])
                )
            except (TypeError, ValueError, IndexError):
                continue
        self._atualizar_linhas_marcadas()
        self._atualizar_botoes_selecao()

    def _limpar_selecao_editais(self) -> None:
        """Desmarca todas as linhas."""
        self._marcados.clear()
        self._atualizar_linhas_marcadas()
        self._atualizar_botoes_selecao()

    def _atualizar_botoes_selecao(self, _evento: object = None) -> None:
        """Habilita as ações que dependem das marcações/seleção."""
        if self._em_execucao:
            return
        self.btn_extrair_editais.configure(
            state="normal" if self._marcados else "disabled"
        )
        self.btn_retirar_marcados.configure(
            state="normal" if self._marcados else "disabled"
        )
        self.btn_resumo.configure(
            state="normal" if self.tree_editais.selection() else "disabled"
        )
        tem_planilha = any(
            not iid.startswith("erro-") for iid in self.arvore.selection()
        )
        self.btn_documentos.configure(
            state="normal" if tem_planilha else "disabled"
        )
        self.btn_remover_planilha.configure(
            state="normal" if tem_planilha else "disabled"
        )

    def _pasta_da_licitacao(self, chave: str) -> Path | None:
        """Pasta do processo extraído, se o histórico apontar para um arquivo existente."""
        pasta = Path(
            self._pasta_atual or pasta_saida_padrao()
        ).resolve()
        registro = carregar_historico(pasta).get(chave) or {}
        arquivo = registro.get("arquivo")
        if not isinstance(arquivo, str) or not arquivo:
            return None
        caminho = Path(arquivo).resolve()
        if caminho.is_file() and pasta in caminho.parents:
            return caminho.parent
        return None

    def _retirar_marcados(self) -> None:
        """Remove da lista as licitações marcadas e apaga pastas extraídas."""
        if not self._marcados:
            return
        chaves = list(self._marcados)
        pastas = [self._pasta_da_licitacao(chave) for chave in chaves]
        pastas = [pasta for pasta in pastas if pasta is not None]
        texto = f"{len(chaves)} licitação(ões) sairão da lista e não voltarão nas próximas buscas."
        if pastas:
            texto += (
                f"\n\n{len(pastas)} pasta(s) de processos já extraídos serão "
                "movidas para a Lixeira (planilhas e documentos)."
            )
        if not messagebox.askyesno(
            "Retirar licitações",
            texto + "\n\nDeseja continuar?",
            icon="warning",
        ):
            return

        pasta_base = self._pasta_atual or pasta_saida_padrao()
        movidas = 0
        falhas: list[tuple[str, str]] = []
        restantes: set[str] = set()
        for chave in chaves:
            pasta_processo = self._pasta_da_licitacao(chave)
            if pasta_processo is not None:
                try:
                    mover_para_lixeira(pasta_processo)
                    movidas += 1
                except OSError as exc:
                    falhas.append((pasta_processo.name, str(exc)))
                    restantes.add(chave)
                    continue
            marcar_ignorado(pasta_base, chave, True)

        self._marcados = restantes
        self._situacoes = situacoes_editais(pasta_base, self._editais)
        self._render_editais()
        self._atualizar_resumo()
        self._notificar()
        self._carregar_planilhas_existentes()
        self._registrar(
            f"{len(chaves) - len(falhas)} licitação(ões) retirada(s) da lista; "
            f"{movidas} pasta(s) movida(s) para a Lixeira.",
            "sucesso" if not falhas else "aviso",
        )
        if falhas:
            detalhe = "\n".join(
                f"• {nome}: {erro}" for nome, erro in falhas[:5]
            )
            self._falhar_indicador(
                f"{len(falhas)} pasta(s) não puderam ser movidas."
            )
            messagebox.showwarning(
                "Retirar licitações",
                f"{len(falhas)} pasta(s) não puderam ser movidas:\n\n{detalhe}",
            )
        else:
            self._concluir_indicador(
                f"{len(chaves)} licitação(ões) retirada(s) da lista.",
                detalhe="Use o filtro Descartadas para reativar.",
            )

    def _descartar_indice(self, indice: int, janela=None) -> None:
        """Marca a licitação como descartada e remove a pasta, se existir."""
        if not 0 <= indice < len(self._editais):
            return
        edital = self._editais[indice]
        chave = chave_edital(edital)
        pasta = self._pasta_atual or pasta_saida_padrao()
        pasta_processo = self._pasta_da_licitacao(chave)
        if pasta_processo is not None and not messagebox.askyesno(
            "Descartar da lista",
            "Esta licitação já tem planilha gerada.\n\n"
            f"A pasta {pasta_processo.name} será movida para a Lixeira.\n\n"
            "Deseja continuar?",
            icon="warning",
        ):
            return
        if pasta_processo is not None:
            try:
                mover_para_lixeira(pasta_processo)
            except OSError as exc:
                messagebox.showerror(
                    "Descartar da lista",
                    f"Não foi possível mover a pasta para a Lixeira:\n\n{exc}",
                )
                return
        marcar_ignorado(pasta, chave, True)
        self._marcados.discard(chave)
        self._situacoes = situacoes_editais(pasta, self._editais)
        self._render_editais()
        self._atualizar_resumo()
        self._notificar()
        self._carregar_planilhas_existentes()
        self._registrar(
            f"Licitação descartada: {edital.promotor} — {edital.numero}",
            "aviso",
        )
        self._concluir_indicador(
            "Licitação descartada da lista.",
            detalhe="Use o filtro Descartadas para reativar depois.",
        )
        if janela is not None:
            janela.destroy()

    def _reativar_indice(self, indice: int, janela=None) -> None:
        """Devolve uma licitação descartada para a lista ativa."""
        if not 0 <= indice < len(self._editais):
            return
        edital = self._editais[indice]
        chave = chave_edital(edital)
        pasta = self._pasta_atual or pasta_saida_padrao()
        marcar_ignorado(pasta, chave, False)
        self._situacoes = situacoes_editais(pasta, self._editais)
        self._render_editais()
        self._atualizar_resumo()
        self._notificar()
        self._registrar(
            f"Licitação reativada: {edital.promotor} — {edital.numero}",
            "sucesso",
        )
        self._concluir_indicador("Licitação reativada na lista.")
        if janela is not None:
            janela.destroy()

    def _abrir_resumo(self) -> None:
        """Abre o resumo dos itens; busca no site se ainda não estiver salvo."""
        selecionado = self.tree_editais.selection()
        if not selecionado:
            messagebox.showwarning(
                "BLL Compras", "Selecione um edital para ver o resumo."
            )
            return
        indice = int(selecionado[0])
        edital = self._editais[indice]
        chave = chave_edital(edital)

        processo = self._resumos.get(chave)
        if processo is None:
            processo = self._processo_salvo(chave)
        if processo is not None:
            self._resumos[chave] = processo
            self._mostrar_resumo(indice, processo)
            return

        self._iniciar_indicador(f"Analisando os itens de {edital.numero}…")
        self.btn_resumo.configure(state="disabled")
        threading.Thread(
            target=self._carregar_resumo,
            args=(indice, edital.url, self._timeout()),
            daemon=True,
        ).start()

    def _processo_salvo(self, chave: str) -> Processo | None:
        """Carrega o processo.json de um edital já extraído, se existir."""
        pasta = self._pasta_atual or pasta_saida_padrao()
        registro = carregar_historico(pasta).get(chave) or {}
        arquivo = registro.get("arquivo")
        if not isinstance(arquivo, str) or not arquivo:
            return None
        caminho = Path(arquivo)
        if not caminho.is_file():
            return None
        return carregar_processo(caminho.parent)

    def _carregar_resumo(self, indice: int, url: str, timeout: int) -> None:
        try:
            processo = extrair_processo(url, timeout)
        except Exception as exc:  # noqa: BLE001
            self._fila.put(("resumo_erro", (indice, url, str(exc))))
        else:
            self._fila.put(("resumo", (indice, url, processo)))

    def _finalizar_resumo(
        self,
        indice: int,
        url: str,
        processo: Processo | None = None,
        erro: str | None = None,
    ) -> None:
        tem_selecao = bool(self.tree_editais.selection())
        self.btn_resumo.configure(state="normal" if tem_selecao else "disabled")
        if not 0 <= indice < len(self._editais):
            return
        if self._editais[indice].url != url:
            return
        if processo is None:
            self._falhar_indicador("Não foi possível analisar os itens.")
            messagebox.showwarning(
                "Resumo dos itens",
                "Não foi possível buscar os itens no site.\n\n"
                f"{erro or 'O site não respondeu.'}\n\n"
                "Você ainda pode usar 'Extrair selecionados' para tentar a extração completa.",
            )
            return

        chave = chave_edital(self._editais[indice])
        self._resumos[chave] = processo
        self._concluir_indicador("Resumo dos itens carregado.")
        self._mostrar_resumo(indice, processo)

    def _mostrar_resumo(self, indice: int, processo: Processo) -> None:
        edital = self._editais[indice]
        resumo = resumir_processo(processo)
        chave = chave_edital(edital)
        situacao = self._situacoes.get(chave, SITUACAO_NOVO)
        fim = processo.campos.get("FIM REC. PROPOSTA")
        if not isinstance(fim, datetime):
            fim = edital.fim_propostas
        fim_texto = (
            fim.strftime("%d/%m/%Y %H:%M")
            if isinstance(fim, datetime)
            else (edital.fim_propostas_texto or "não informado")
        )
        if resumo.categorias:
            self._categorias[chave] = " · ".join(
                nome for nome, _ in resumo.categorias[:3]
            )
            iid = str(indice)
            if self.tree_editais.exists(iid):
                self.tree_editais.item(
                    iid, values=self._valores_edital(indice, edital)
                )

        janela = tk.Toplevel(self)
        janela.title(f"Resumo — {edital.numero}")
        janela.configure(bg=COR_FUNDO)
        janela.geometry(f"{self._px(780)}x{self._px(640)}")
        janela.transient(self)
        janela.grab_set()

        topo = tk.Frame(
            janela,
            bg=COR_CARTAO,
            highlightbackground=COR_BORDA,
            highlightthickness=1,
        )
        topo.pack(fill="x", padx=14, pady=(14, 8))
        tk.Label(
            topo,
            text=edital.promotor,
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            font=(self._f_semibold, 11),
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(
            topo,
            text=(
                f"{edital.numero} · {edital.modalidade} · "
                f"{edital.lotes} lote(s) no site"
            ),
            bg=COR_CARTAO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_pequena, 8),
            anchor="w",
        ).pack(fill="x", padx=12)
        tk.Label(
            topo,
            text=edital.objeto or "Objeto não informado",
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            font=(self._f_pequena, 8),
            anchor="w",
            justify="left",
            wraplength=self._px(700),
        ).pack(fill="x", padx=12, pady=(4, 10))
        tk.Label(
            topo,
            text=f"FIM DAS PROPOSTAS  ·  {fim_texto}",
            bg=COR_CARTAO,
            fg=COR_PRIMARIA,
            font=(self._f_semibold, 10),
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 10))

        categorias = tk.Frame(
            janela,
            bg=COR_CARTAO,
            highlightbackground=COR_BORDA,
            highlightthickness=1,
        )
        categorias.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(
            categorias,
            text="CATEGORIAS DOS ITENS",
            bg=COR_CARTAO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_semibold, 8),
            anchor="w",
        ).pack(fill="x", padx=12, pady=(8, 2))
        tk.Label(
            categorias,
            text=texto_categorias(resumo.categorias),
            bg=COR_CARTAO,
            fg=COR_TEXTO,
            font=(self._f_texto, 9),
            anchor="w",
            justify="left",
            wraplength=self._px(700),
        ).pack(fill="x", padx=12, pady=(0, 8))

        quadro = tk.Frame(
            janela,
            bg=COR_CARTAO,
            highlightbackground=COR_BORDA,
            highlightthickness=1,
        )
        quadro.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(0, weight=1)

        if processo.lotes:
            arvore = ttk.Treeview(
                quadro,
                columns=("descricao", "un", "qtd", "valor"),
                show="tree headings",
                height=12,
            )
            arvore.heading("#0", text="LOTE / ITEM", anchor="w")
            arvore.column("#0", width=self._px(250), anchor="w")
            for coluna, titulo, largura in (
                ("descricao", "Descrição do item", 330),
                ("un", "Un", 50),
                ("qtd", "Qtd", 60),
                ("valor", "Valor unit.", 100),
            ):
                arvore.heading(coluna, text=titulo, anchor="w")
                arvore.column(
                    coluna, width=self._px(largura), anchor="w"
                )
            arvore.tag_configure(
                "lote",
                background=COR_SUPERFICIE_2,
                font=(self._f_semibold, 9),
            )
            for lote in processo.lotes:
                total_lote = sum(
                    item.valor_total for item in lote.itens
                )
                pai = arvore.insert(
                    "",
                    "end",
                    text=(
                        f"Lote {lote.numero} — "
                        f"{lote.titulo or 'Sem título'} "
                        f"({len(lote.itens)} item(ns))"
                    ),
                    open=True,
                    values=("", "", "", formatar_moeda(total_lote)),
                    tags=("lote",),
                )
                for item in lote.itens:
                    arvore.insert(
                        pai,
                        "end",
                        text=item.numero,
                        values=(
                            item.descricao,
                            item.unidade,
                            formatar_quantidade(item.quantidade),
                            formatar_moeda(item.valor_unitario),
                        ),
                    )
            arvore.grid(row=0, column=0, sticky="nsew")
            rolagem = ttk.Scrollbar(
                quadro, orient="vertical", command=arvore.yview
            )
            rolagem.grid(row=0, column=1, sticky="ns")
            arvore.configure(yscrollcommand=rolagem.set)
        else:
            tk.Label(
                quadro,
                text="O site não retornou itens para este processo.\n"
                "Use 'Baixar planilha' para tentar a extração completa.",
                bg=COR_CARTAO,
                fg=COR_TEXTO_SUAVE,
                font=(self._f_texto, 9),
                justify="center",
                wraplength=self._px(620),
            ).grid(row=0, column=0, pady=30)

        rodape = tk.Frame(janela, bg=COR_FUNDO)
        rodape.pack(fill="x", padx=14, pady=(0, 14))
        tk.Label(
            rodape,
            text=(
                f"{resumo.total_itens} item(ns) · "
                f"Total de referência: {formatar_moeda(resumo.total_referencia)}"
            ),
            bg=COR_FUNDO,
            fg=COR_TEXTO_SUAVE,
            font=(self._f_semibold, 8),
        ).pack(side="left")

        self._botao(
            rodape,
            "Fechar",
            janela.destroy,
            estilo="secundario",
            fundo=COR_FUNDO,
            altura=32,
        ).pack(side="right")

        self._botao(
            rodape,
            "Abrir no site",
            lambda: webbrowser.open(edital.url),
            estilo="link",
            fundo=COR_FUNDO,
            altura=32,
            padding=8,
        ).pack(side="right", padx=(0, 8))

        if situacao == SITUACAO_IGNORADO:
            self._botao(
                rodape,
                "Reativar na lista",
                lambda: self._reativar_indice(indice, janela),
                estilo="secundario",
                fundo=COR_FUNDO,
                altura=32,
            ).pack(side="right", padx=(0, 8))
        elif situacao != SITUACAO_EXTRAIDO:
            self._botao(
                rodape,
                "Descartar da lista",
                lambda: self._descartar_indice(indice, janela),
                estilo="secundario",
                fundo=COR_FUNDO,
                altura=32,
            ).pack(side="right", padx=(0, 8))

            def baixar_agora() -> None:
                janela.destroy()
                self._extrair_urls([edital.url])

            self._botao(
                rodape,
                "Baixar planilha",
                baixar_agora,
                estilo="primario",
                fundo=COR_FUNDO,
                altura=32,
            ).pack(side="right", padx=(0, 8))

    def _extrair_selecionados(self) -> None:
        """Extrai as planilhas das licitações marcadas com o checkbox."""
        if self._em_execucao:
            return
        if not self._marcados:
            messagebox.showwarning(
                "BLL Compras",
                "Marque pelo menos uma licitação na coluna da esquerda.\n\n"
                "Use os botões 'Marcar todos' ou 'Marcar não extraídos'.",
            )
            return

        por_chave = {
            chave_edital(edital): edital for edital in self._editais
        }
        urls: list[str] = []
        repetidos = 0
        for chave in list(self._marcados):
            edital = por_chave.get(chave)
            if edital is None:
                continue
            if (
                chave in self._extraidos_busca
                or self._situacoes.get(chave)
                in (SITUACAO_EXTRAIDO, SITUACAO_IGNORADO)
            ):
                repetidos += 1
                continue
            urls.append(edital.url)

        if not urls:
            messagebox.showinfo(
                "BLL Compras",
                "As licitações marcadas já foram extraídas ou descartadas.\n\n"
                "Use a aba Planilhas geradas ou marque outras licitações.",
            )
            return

        if repetidos:
            self._registrar(
                f"{repetidos} licitação(ões) já extraída(s) ou descartada(s) "
                "foram ignoradas.",
                "aviso",
            )

        if len(urls) > 20 and not messagebox.askyesno(
            "BLL Compras",
            f"Extrair {len(urls)} processo(s)?\n\n"
            "Cada processo abre a página e percorre todos os lotes; isso pode "
            "levar bastante tempo.",
        ):
            return

        self._marcados.clear()
        self._atualizar_linhas_marcadas()
        self._atualizar_botoes_selecao()
        self._extrair_urls(urls)

    def _abrir_edital(self, evento: object = None) -> None:
        """Duplo clique abre a página do processo no navegador padrão."""
        if (
            evento is not None
            and hasattr(evento, "x")
            and self.tree_editais.identify_column(evento.x) == "#1"
        ):
            return
        selecionado = self.tree_editais.selection()
        if not selecionado:
            return
        try:
            webbrowser.open(self._editais[int(selecionado[0])].url)
        except Exception as exc:  # noqa: BLE001
            messagebox.showwarning(
                "BLL Compras", f"Não foi possível abrir o link.\n\n{exc}"
            )

    def _extrair_urls(self, urls: list[str]) -> None:
        """Prepara a janela e inicia a extração das URLs informadas."""
        pasta = self._pasta_de_saida()
        if pasta is None:
            return

        self._salvar_config()
        self._cancelar.clear()
        self._cancelar_datas.set()
        self._geracao_busca += 1
        self._limpar_resultados()
        self._configurar_log(pasta, self.var_debug.get())
        self.abas.tab(self.aba_planilhas, text="Planilhas geradas")
        self._definir_execucao(True)
        self._iniciar_indicador(f"Extraindo 0 de {len(urls)} processo(s)…")

        self._thread = threading.Thread(
            target=self._executar,
            args=(urls, pasta, self._opcoes_execucao()),
            daemon=True,
        )
        self._thread.start()

    def _configurar_log(self, pasta: Path, debug: bool) -> None:
        try:
            arquivo = logging.FileHandler(
                pasta / "bll_scraper.log", encoding="utf-8", delay=True
            )
        except OSError:
            arquivo = None

        handlers: list[logging.Handler] = [_HandlerFila(self._fila)]
        if arquivo is not None:
            handlers.append(arquivo)

        logging.basicConfig(
            level=logging.DEBUG if debug else logging.INFO,
            format="%(asctime)s - %(levelname)s - %(message)s",
            datefmt="%H:%M:%S",
            handlers=handlers,
            force=True,
        )
        logging.getLogger("selenium").setLevel(logging.WARNING)
        logging.getLogger("urllib3").setLevel(logging.WARNING)

    def _executar(self, urls: list[str], pasta: Path, opcoes: dict) -> None:
        try:
            resultados = processar_urls(
                urls,
                pasta,
                headless=opcoes["headless"],
                timeout=opcoes["timeout"],
                debug=opcoes["debug"],
                cancelado=self._cancelar,
                ao_progresso=lambda feito, total: self._fila.put(
                    ("progresso", (feito, total))
                ),
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha inesperada na extração.")
            self._fila.put(("fatal", str(exc)))
        else:
            self._fila.put(("fim", resultados))

    def _parar(self) -> None:
        self._cancelar.set()
        self.btn_parar.configure(state="disabled")
        self.lbl_status.configure(
            text="Parando… a etapa atual será concluída e o restante ignorado."
        )
        self._registrar("Parada solicitada pelo usuário.", "aviso")

    def _definir_execucao(self, executando: bool) -> None:
        self._em_execucao = executando
        self.btn_extrair.configure(state="disabled" if executando else "normal")
        self.btn_parar.configure(state="normal" if executando else "disabled")
        self.btn_buscar.configure(state="disabled" if executando else "normal")
        self.cmb_atividade.configure(state="disabled" if executando else "readonly")
        self.cmb_estado.configure(state="disabled" if executando else "readonly")
        self.cmb_situacao.configure(state="disabled" if executando else "readonly")
        for botao in (
            self.btn_selecionar_todos,
            self.btn_limpar_selecao,
            self.btn_selecionar_pendentes,
        ):
            botao.configure(state="disabled" if executando else "normal")

        # Ações de seleção e limpeza ficam desabilitadas durante a execução.
        self.btn_extrair_editais.configure(state="disabled")
        self.btn_retirar_marcados.configure(state="disabled")
        self.btn_resumo.configure(state="disabled")
        self.btn_documentos.configure(state="disabled")
        self.btn_remover_planilha.configure(state="disabled")
        self.btn_limpar_antigas.configure(
            state="disabled" if executando else "normal"
        )
        self.btn_novos.configure(
            state="normal"
            if not executando and self._novos_iids
            else "disabled"
        )

        estado = "disabled" if executando else "normal"
        self.txt_links.configure(state=estado)
        self.entry_pasta.configure(state=estado)
        self.btn_pasta.configure(state=estado)
        self.spin_timeout.configure(state=estado)
        for caixa in (self.chk_segundo_plano, self.chk_debug):
            caixa.configure(state=estado)

        self._definir_status_geral("trabalhando" if executando else "pronto")
        if not executando:
            self._atualizar_botoes_selecao()

    def _limpar_resultados(self) -> None:
        for item in self.arvore.get_children():
            self.arvore.delete(item)
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _processar_fila(self) -> None:
        try:
            while True:
                tipo, conteudo = self._fila.get_nowait()
                if tipo == "log":
                    nivel, texto = conteudo
                    tag = (
                        "erro"
                        if nivel >= logging.ERROR
                        else "aviso"
                        if nivel >= logging.WARNING
                        else None
                    )
                    self._registrar(texto, tag)
                elif tipo == "progresso":
                    feito, total = conteudo
                    self._mostrar_progresso(
                        feito, total, f"Extraindo {feito} de {total} processo(s)…"
                    )
                elif tipo == "progresso_busca":
                    feito, total = conteudo
                    self._mostrar_progresso(
                        feito,
                        total,
                        f"Consultando editais: {feito} de {total} combinação(ões)…",
                    )
                elif tipo == "datas_total":
                    geracao, total = conteudo
                    if geracao == self._geracao_busca and not self._em_execucao:
                        self.lbl_status.configure(
                            text=f"Carregando fim das propostas (0 de {total})…"
                        )
                elif tipo == "data_edital":
                    geracao, indice, data = conteudo
                    if geracao != self._geracao_busca:
                        continue
                    if 0 <= indice < len(self._editais):
                        self._editais[indice] = replace(
                            self._editais[indice], fim_propostas=data
                        )
                        if data is None:
                            self._datas_tentadas.add(indice)
                        else:
                            self._datas_tentadas.discard(indice)
                        iid = str(indice)
                        if self.tree_editais.exists(iid):
                            self.tree_editais.item(
                                iid,
                                values=self._valores_edital(
                                    indice, self._editais[indice]
                                ),
                            )
                elif tipo == "datas_progresso":
                    geracao, feito, total = conteudo
                    if geracao == self._geracao_busca and not self._em_execucao:
                        self.lbl_status.configure(
                            text=f"Carregando fim das propostas "
                            f"({feito} de {total})…"
                        )
                elif tipo == "datas_fim":
                    geracao, carregadas = conteudo
                    if geracao == self._geracao_busca and not self._em_execucao:
                        if carregadas:
                            self.lbl_status.configure(
                                text=f"Fim de propostas carregado para "
                                f"{carregadas} processo(s)."
                            )
                        else:
                            self.lbl_status.configure(
                                text="Não foi possível carregar o fim das propostas."
                            )
                elif tipo == "resumo":
                    indice, url, processo = conteudo
                    self._finalizar_resumo(indice, url, processo=processo)
                elif tipo == "resumo_erro":
                    indice, url, erro = conteudo
                    self._finalizar_resumo(indice, url, erro=erro)
                elif tipo == "editais":
                    self._mostrar_editais(conteudo)
                elif tipo == "busca_falhou":
                    self._definir_execucao(False)
                    self._falhar_indicador("A busca falhou.")
                    self._mostrar_vazio_editais(
                        True,
                        "A busca falhou",
                        "Veja a aba Detalhes para o motivo e tente novamente.",
                    )
                    messagebox.showerror(
                        "BLL Compras",
                        f"Não foi possível buscar os editais:\n\n{conteudo}",
                    )
                elif tipo == "fim":
                    self._finalizar(conteudo)
                elif tipo == "fatal":
                    self._definir_execucao(False)
                    self._falhar_indicador("Falha inesperada.")
                    messagebox.showerror("BLL Compras", f"Falha inesperada:\n\n{conteudo}")
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao processar a fila da interface.")
        finally:
            self.after(150, self._processar_fila)

    def _finalizar(self, resultados: list[ResultadoExecucao]) -> None:
        self._definir_execucao(False)

        sucessos = [r for r in resultados if r.arquivo is not None]
        falhas = [r for r in resultados if r.erro is not None]

        # Dentro da mesma busca, não deixa o mesmo processo ser extraído de novo.
        for resultado in sucessos:
            if resultado.processo is not None:
                self._extraidos_busca.add(
                    chave_processo(
                        resultado.processo.promotor,
                        resultado.processo.numero_edital,
                        resultado.url,
                    )
                )

        for indice, resultado in enumerate(resultados):
            if resultado.arquivo is not None:
                processo = resultado.processo
                detalhe = ""
                if processo is not None:
                    detalhe = (
                        f"{len(processo.lotes)} lote(s), "
                        f"{processo.total_itens} item(ns)"
                    )
                self.arvore.insert(
                    "",
                    "end",
                    iid=str(resultado.arquivo),
                    values=(resultado.arquivo.name, detalhe),
                    tags=("zebra",) if indice % 2 else (),
                )
            else:
                self.arvore.insert(
                    "",
                    "end",
                    iid=f"erro-{indice}",
                    values=(resultado.url, f"Falhou: {resultado.erro or 'erro desconhecido'}"),
                    tags=("zebra",) if indice % 2 else (),
                )

        # Recalcula a situação dos editais (agora com as planilhas no disco).
        pasta = self._pasta_atual or pasta_saida_padrao()
        if self._editais:
            self._situacoes = situacoes_editais(pasta, self._editais)
            self._render_editais()
            self._atualizar_resumo()
            self._notificar()

        if self._cancelar.is_set():
            self._concluir_indicador(
                f"Interrompido: {len(sucessos)} planilha(s), {len(falhas)} falha(s).",
                detalhe="A execução foi interrompida.",
            )
        elif falhas and not sucessos:
            self._concluir_indicador(
                "Nenhuma planilha foi gerada.",
                estado="erro",
                detalhe="Veja a aba Detalhes para o motivo.",
            )
        else:
            self._concluir_indicador(
                f"Concluído: {len(sucessos)} planilha(s), {len(falhas)} falha(s).",
                detalhe="As planilhas aparecem na aba Planilhas geradas.",
            )

        # A aba de planilhas passa a mostrar a contagem e fica em primeiro plano.
        self.abas.tab(self.aba_planilhas, text=f"Planilhas geradas ({len(sucessos)})")
        self.abas.select(self.aba_planilhas)

        self._registrar("")
        if sucessos:
            self._registrar(
                f"Concluído: {len(sucessos)} planilha(s) gerada(s).", "sucesso"
            )
        if falhas:
            self._registrar(f"{len(falhas)} processo(s) com falha.", "aviso")

        if falhas and not sucessos:
            messagebox.showerror(
                "BLL Compras",
                "Nenhuma planilha foi gerada.\n\n"
                f"{falhas[0].erro}\n\n"
                "Confira o link e a conexão. Se o site pediu verificação "
                "(anti-robô), desmarque 'Executar em segundo plano' e tente de novo.",
            )
        elif falhas:
            messagebox.showwarning(
                "BLL Compras",
                f"{len(sucessos)} planilha(s) gerada(s), "
                f"{len(falhas)} processo(s) com falha.\n\n"
                "Veja os detalhes na lista de resultados.",
            )

    def _ao_fechar(self) -> None:
        if self._em_execucao and not messagebox.askyesno(
            "BLL Compras",
            "Há uma execução em andamento.\n\nDeseja realmente sair?",
        ):
            return
        self._cancelar_tempo()
        self._cancelar_datas.set()
        self._cancelar.set()
        self.destroy()


def main(autoteste: bool = False) -> int:
    """Abre a janela. ``autoteste`` só é usado na validação do executável."""
    if autoteste:
        try:
            validar_selenium()
        except Exception:
            logger.exception(
                "Autoteste falhou: módulos do Selenium ausentes no executável."
            )
            return 1
    aplicativo = AplicativoGUI()
    if autoteste:
        aplicativo.after(800, aplicativo.destroy)
    aplicativo.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
