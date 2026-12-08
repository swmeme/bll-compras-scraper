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
import sys
import threading
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .editais import Edital, buscar_editais, chave_edital
from .empresa import Empresa, carregar as carregar_empresa, salvar as salvar_empresa
from .execucao import abrir_arquivo, normalizar_urls, processar_urls
from .historico import (
    chave_processo,
    preencher_datas,
    registrar_busca,
    registrar_datas,
)
from .http_extracao import data_fim_propostas
from .limpeza import DIAS_PADRAO, limpar_antigas, selecionar_antigas
from .models import ResultadoExecucao
from .nomes import pasta_saida_padrao
from .opcoes import ATIVIDADES, ESTADOS
from .processos import carregar as carregar_processo
from .scraper import url_de_processo, validar_selenium
from .documentos_gui import JanelaDocumentos

logger = logging.getLogger("bll_scraper")

TITULO = "BLL Compras — Extrator de Licitações"
VERSAO = "2.7.1"
COR_FUNDO = "#eef2f6"
COR_CARTAO = "#ffffff"
COR_BORDA = "#d9dee5"
COR_TEXTO = "#1f2933"
COR_TEXTO_SUAVE = "#5b6b7c"
COR_PRIMARIA = "#1f4e78"
COR_PRIMARIA_ATIVA = "#173d5e"
COR_AVISO = "#a15c00"
COR_ERRO = "#b00020"
COR_SUCESSO = "#1b6b2a"
COR_NOVO = "#eaf5ee"
COR_ZEBRA = "#f7f9fb"
COR_LINHA_CONHECIDA = "#fdf1f1"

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


class AplicativoGUI(tk.Tk):
    def __init__(self) -> None:
        self._escala = _habilitar_dpi()
        super().__init__()
        self.tk.call("tk", "scaling", 96.0 * self._escala / 72.0)
        self.title(TITULO)
        self.minsize(self._px(900), self._px(560))
        self._definir_icone()
        self._config = _carregar_config()
        self._empresa = carregar_empresa()
        self._fila: "queue.Queue" = queue.Queue()
        self._cancelar = threading.Event()
        self._thread: threading.Thread | None = None
        self._em_execucao = False
        self._editais: list[Edital] = []
        self._novos_iids: list[str] = []
        self._pasta_atual: Path | None = None
        self._spinner_apos: str | None = None
        self._angulo_spinner = 0
        self._barra_indeterminada = False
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

        estilo.configure("TFrame", background=COR_CARTAO)
        estilo.configure(
            "TLabel", background=COR_CARTAO, foreground=COR_TEXTO, font=("Segoe UI", 9)
        )
        estilo.configure("Dica.TLabel", foreground=COR_TEXTO_SUAVE, font=("Segoe UI", 8))
        estilo.configure(
            "Titulo.TLabel",
            font=("Segoe UI", 15, "bold"),
            foreground="#12283d",
        )
        estilo.configure(
            "Subtitulo.TLabel", font=("Segoe UI", 9), foreground=COR_TEXTO_SUAVE
        )
        estilo.configure(
            "Versao.TLabel", font=("Segoe UI", 8), foreground=COR_TEXTO_SUAVE
        )
        estilo.configure(
            "Status.TLabel", font=("Segoe UI", 9), foreground=COR_TEXTO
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
            font=("Segoe UI", 9, "bold"),
        )

        estilo.configure(
            "TNotebook",
            background=COR_CARTAO,
            borderwidth=0,
            tabmargins=(0, self._px(4), 0, 0),
        )
        estilo.configure(
            "TNotebook.Tab",
            background=COR_FUNDO,
            foreground=COR_TEXTO_SUAVE,
            padding=(self._px(12), self._px(6)),
            font=("Segoe UI", 9),
        )
        estilo.map(
            "TNotebook.Tab",
            background=[("selected", COR_CARTAO)],
            foreground=[("selected", COR_PRIMARIA)],
        )

        estilo.configure(
            "Primario.TButton",
            background=COR_PRIMARIA,
            foreground="white",
            bordercolor=COR_PRIMARIA,
            lightcolor=COR_PRIMARIA,
            darkcolor=COR_PRIMARIA,
            relief="flat",
            padding=(self._px(16), self._px(8)),
            font=("Segoe UI", 9, "bold"),
        )
        estilo.map(
            "Primario.TButton",
            background=[("active", COR_PRIMARIA_ATIVA), ("disabled", "#a9b5c2")],
            foreground=[("disabled", "#f2f5f8")],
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
            padding=(self._px(12), self._px(6)),
        )
        estilo.map(
            "Secundario.TButton",
            background=[("active", "#f1f5f9"), ("disabled", "#f6f8fa")],
            foreground=[("disabled", "#9aa4b2")],
        )
        estilo.configure(
            "Link.TButton",
            background=COR_CARTAO,
            foreground=COR_PRIMARIA,
            borderwidth=0,
            relief="flat",
            padding=(6, 2),
            font=("Segoe UI", 9),
        )
        estilo.map("Link.TButton", background=[("active", "#eef4fa")])

        estilo.configure(
            "Treeview",
            background=COR_CARTAO,
            fieldbackground=COR_CARTAO,
            foreground=COR_TEXTO,
            rowheight=self._altura_linha_tabela(),
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        estilo.configure(
            "Treeview.Heading",
            background="#f4f7fa",
            foreground=COR_TEXTO_SUAVE,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            borderwidth=0,
            padding=(6, 6),
        )
        estilo.map("Treeview.Heading", background=[("active", "#e9eef4")])
        estilo.map(
            "Treeview",
            background=[("selected", "#dce9f7")],
            foreground=[("selected", COR_TEXTO)],
        )

        estilo.configure(
            "TEntry",
            fieldbackground=COR_CARTAO,
            bordercolor=COR_BORDA,
            lightcolor=COR_BORDA,
            darkcolor=COR_BORDA,
            padding=4,
        )
        estilo.configure(
            "TCombobox",
            fieldbackground=COR_CARTAO,
            background=COR_CARTAO,
            bordercolor=COR_BORDA,
            arrowcolor=COR_TEXTO_SUAVE,
            padding=4,
        )
        estilo.map(
            "TCombobox",
            fieldbackground=[("readonly", COR_CARTAO)],
            bordercolor=[("focus", COR_PRIMARIA)],
        )
        estilo.configure(
            "TSpinbox",
            fieldbackground=COR_CARTAO,
            bordercolor=COR_BORDA,
            arrowcolor=COR_TEXTO_SUAVE,
            padding=4,
        )
        estilo.configure("TCheckbutton", background=COR_CARTAO, font=("Segoe UI", 9))
        estilo.map("TCheckbutton", background=[("active", COR_CARTAO)])
        estilo.configure(
            "Barra.Horizontal.TProgressbar",
            troughcolor="#e6ebf1",
            background=COR_PRIMARIA,
            bordercolor="#e6ebf1",
            lightcolor=COR_PRIMARIA,
            darkcolor=COR_PRIMARIA,
        )

    def _px(self, valor: int) -> int:
        """Converte uma medida pensada para 100% na escala atual do Windows."""
        return int(round(valor * self._escala))

    def _altura_linha_tabela(self) -> int:
        """Altura da linha conforme a fonte real (a escala do Windows varia)."""
        fonte = tkfont.Font(self, family="Segoe UI", size=9)
        return max(24, fonte.metrics("linespace") + 8)

    def _centralizar(self) -> None:
        # A janela se ajusta à tela e à escala do Windows.
        largura = min(self._px(1040), self.winfo_screenwidth() - self._px(40))
        altura = min(self._px(820), self.winfo_screenheight() - self._px(60))
        tela_l = self.winfo_screenwidth()
        tela_a = self.winfo_screenheight()
        x = max((tela_l - largura) // 2, 0)
        y = max((tela_a - altura) // 2 - 20, 0)
        self.geometry(f"{largura}x{altura}+{x}+{y}")

    def _construir(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self._criar_cabecalho()
        self._criar_abas()
        self._criar_configuracoes()
        self._criar_acoes()
        self._criar_progresso()

    def _criar_cabecalho(self) -> None:
        cabecalho = tk.Frame(
            self, bg=COR_CARTAO, highlightbackground=COR_BORDA, highlightthickness=1
        )
        cabecalho.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=self._px(12),
            pady=(self._px(12), self._px(6)),
        )
        cabecalho.columnconfigure(2, weight=1)

        tk.Frame(cabecalho, bg=COR_PRIMARIA, width=4).grid(
            row=0, column=0, sticky="ns", padx=(12, 10), pady=8
        )
        ttk.Label(cabecalho, text="BLL Compras", style="Titulo.TLabel").grid(
            row=0, column=1, sticky="w", pady=8
        )
        ttk.Label(
            cabecalho,
            text="Extrator de licitações → planilha Excel",
            style="Subtitulo.TLabel",
        ).grid(row=0, column=2, sticky="w", padx=(12, 0))
        ttk.Label(cabecalho, text=f"v{VERSAO}", style="Versao.TLabel").grid(
            row=0, column=3, sticky="e", padx=14
        )

    def _criar_abas(self) -> None:
        """Abas principais: busca, links manuais, planilhas e detalhes."""
        cartao = tk.Frame(
            self, bg=COR_CARTAO, highlightbackground=COR_BORDA, highlightthickness=1
        )
        cartao.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=self._px(12),
            pady=(0, self._px(4)),
        )
        cartao.columnconfigure(0, weight=1)
        cartao.rowconfigure(0, weight=1)

        self.abas = ttk.Notebook(cartao)
        self.abas.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=self._px(8),
            pady=(self._px(4), self._px(8)),
        )

        self.aba_busca = ttk.Frame(self.abas, padding=8)
        self.aba_links = ttk.Frame(self.abas, padding=8)
        self.aba_planilhas = ttk.Frame(self.abas, padding=8)
        self.aba_empresa = ttk.Frame(self.abas, padding=8)
        self.aba_log = ttk.Frame(self.abas, padding=8)

        for aba, titulo in (
            (self.aba_busca, "Buscar editais"),
            (self.aba_links, "Links manuais"),
            (self.aba_planilhas, "Planilhas geradas"),
            (self.aba_empresa, "Empresa"),
            (self.aba_log, "Detalhes"),
        ):
            self.abas.add(aba, text=titulo)

        self._montar_aba_busca()
        self._montar_aba_links()
        self._montar_aba_planilhas()
        self._montar_aba_empresa()
        self._montar_aba_log()

    def _montar_aba_busca(self) -> None:
        """Filtros de atividade/estado e a lista de editais encontrados."""
        aba = self.aba_busca
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(4, weight=1)

        # Aviso interno de licitações novas; só aparece depois de uma busca.
        self.notificacao = tk.Frame(
            aba,
            bg=COR_NOVO,
            highlightbackground=COR_SUCESSO,
            highlightthickness=1,
        )
        self.notificacao.columnconfigure(0, weight=1)
        self.lbl_notificacao = tk.Label(
            self.notificacao,
            text="",
            bg=COR_NOVO,
            fg=COR_SUCESSO,
            anchor="w",
            justify="left",
            padx=8,
            pady=6,
        )
        self.lbl_notificacao.grid(row=0, column=0, sticky="ew")
        self.btn_novos = ttk.Button(
            self.notificacao,
            text="Selecionar novas",
            style="Secundario.TButton",
            command=self._selecionar_novos,
        )
        self.btn_novos.grid(row=0, column=1, padx=8, pady=4)
        self.notificacao.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        self.notificacao.grid_remove()

        filtros = ttk.Frame(aba)
        filtros.grid(row=1, column=0, columnspan=2, sticky="ew")
        filtros.columnconfigure(1, weight=1)

        self.var_atividade = tk.StringVar(value=TODAS_ATIVIDADES)
        self.var_estado = tk.StringVar(value=TODOS_ESTADOS)

        ttk.Label(filtros, text="Atividade:").grid(row=0, column=0, sticky="w")
        self.cmb_atividade = ttk.Combobox(
            filtros,
            textvariable=self.var_atividade,
            state="readonly",
            values=[TODAS_ATIVIDADES, *ATIVIDADES.values()],
        )
        self.cmb_atividade.grid(row=0, column=1, sticky="ew", padx=(6, 14))

        ttk.Label(filtros, text="Estado:").grid(row=0, column=2, sticky="w")
        self.cmb_estado = ttk.Combobox(
            filtros,
            textvariable=self.var_estado,
            state="readonly",
            width=16,
            values=[TODOS_ESTADOS, *ESTADOS],
        )
        self.cmb_estado.grid(row=0, column=3, sticky="w", padx=6)

        self.btn_buscar = ttk.Button(
            filtros,
            text="Buscar editais",
            style="Primario.TButton",
            command=self._iniciar_busca,
        )
        self.btn_buscar.grid(row=0, column=4, padx=(10, 0))

        ttk.Label(
            aba,
            text=(
                "O site exige atividade e estado. Em 'Todas as atividades' e "
                "'Todos os estados' o programa consulta todas as combinações "
                "e pode levar alguns minutos."
            ),
            style="Dica.TLabel",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 8))

        botoes = ttk.Frame(aba)
        botoes.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        self.btn_selecionar_todos = ttk.Button(
            botoes,
            text="Selecionar todos",
            style="Secundario.TButton",
            command=self._selecionar_todos_editais,
        )
        self.btn_selecionar_todos.pack(side="left")

        self.btn_limpar_selecao = ttk.Button(
            botoes,
            text="Limpar seleção",
            style="Secundario.TButton",
            command=self._limpar_selecao_editais,
        )
        self.btn_limpar_selecao.pack(side="left", padx=(6, 0))

        self.btn_extrair_editais = ttk.Button(
            botoes,
            text="Extrair selecionados",
            style="Primario.TButton",
            command=self._extrair_selecionados,
            state="disabled",
        )
        self.btn_extrair_editais.pack(side="left", padx=(6, 0))

        self.lbl_editais = ttk.Label(
            botoes, text="Nenhuma busca realizada.", style="Dica.TLabel"
        )
        self.lbl_editais.pack(side="left", padx=(12, 0))

        colunas = ("promotor", "numero", "modalidade", "lotes", "disputa", "fim", "objeto")
        self.tree_editais = ttk.Treeview(
            aba, columns=colunas, show="headings", height=7, selectmode="extended"
        )
        # Larguras somadas cabem na janela padrão; a coluna "objeto" estica
        # para ocupar a sobra e o restante rola na horizontal.
        titulos = {
            "promotor": ("Promotor", 220),
            "numero": ("Nº do processo", 120),
            "modalidade": ("Modalidade", 115),
            "lotes": ("Lotes", 50),
            "disputa": ("Disputa", 110),
            "fim": ("Fim propostas", 120),
            "objeto": ("Objeto", 300),
        }
        for coluna, (titulo, largura) in titulos.items():
            self.tree_editais.heading(coluna, text=titulo)
            self.tree_editais.column(
                coluna, width=self._px(largura), anchor="w", stretch=coluna == "objeto"
            )
        # Processos que já apareceram em buscas anteriores ficam em vermelho.
        self.tree_editais.tag_configure(
            "conhecido", foreground=COR_ERRO, background=COR_LINHA_CONHECIDA
        )
        self.tree_editais.tag_configure("zebra", background=COR_ZEBRA)
        self.tree_editais.grid(row=4, column=0, sticky="nsew")
        self.tree_editais.bind("<Double-1>", self._abrir_edital)
        self.tree_editais.bind("<<TreeviewSelect>>", self._atualizar_botoes_selecao)

        rolagem = ttk.Scrollbar(aba, orient="vertical", command=self.tree_editais.yview)
        rolagem.grid(row=4, column=1, sticky="ns")
        rolagem_h = ttk.Scrollbar(
            aba, orient="horizontal", command=self.tree_editais.xview
        )
        rolagem_h.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.tree_editais.configure(
            yscrollcommand=rolagem.set, xscrollcommand=rolagem_h.set
        )

    def _montar_aba_links(self) -> None:
        """Alternativa à busca: colar os links manualmente."""
        aba = self.aba_links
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
        ttk.Button(
            topo,
            text="Colar",
            style="Secundario.TButton",
            command=self._colar_links,
        ).grid(row=0, column=1, padx=(6, 0))
        ttk.Button(
            topo,
            text="Limpar",
            style="Secundario.TButton",
            command=self._limpar_links,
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

    def _criar_configuracoes(self) -> None:
        quadro = ttk.LabelFrame(
            self,
            text="Pasta de saída e opções",
            style="Cartao.TLabelframe",
            padding=self._px(8),
        )
        quadro.grid(
            row=2, column=0, sticky="ew", padx=self._px(12), pady=self._px(2)
        )
        quadro.columnconfigure(1, weight=1)

        ttk.Label(quadro, text="Pasta:").grid(row=0, column=0, sticky="w")
        self.var_pasta = tk.StringVar(value=str(pasta_saida_padrao()))
        self.entry_pasta = ttk.Entry(quadro, textvariable=self.var_pasta)
        self.entry_pasta.grid(row=0, column=1, sticky="ew", padx=(6, 8))
        self.btn_pasta = ttk.Button(
            quadro,
            text="Escolher…",
            style="Secundario.TButton",
            command=self._escolher_pasta,
        )
        self.btn_pasta.grid(row=0, column=2)

        self.var_segundo_plano = tk.BooleanVar(value=True)
        self.var_debug = tk.BooleanVar(value=False)
        self.var_timeout = tk.StringVar(value="45")

        opcoes = ttk.Frame(quadro)
        opcoes.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.chk_segundo_plano = ttk.Checkbutton(
            opcoes,
            text="Executar em segundo plano",
            variable=self.var_segundo_plano,
        )
        self.chk_segundo_plano.pack(side="left")

        self.chk_debug = ttk.Checkbutton(
            opcoes,
            text="Salvar HTMLs para diagnóstico",
            variable=self.var_debug,
        )
        self.chk_debug.pack(side="left", padx=(18, 0))

        ttk.Label(opcoes, text="Tempo limite:").pack(side="left", padx=(18, 4))
        self.spin_timeout = ttk.Spinbox(
            opcoes,
            from_=15,
            to=300,
            increment=5,
            width=5,
            textvariable=self.var_timeout,
        )
        self.spin_timeout.pack(side="left")
        ttk.Label(opcoes, text="s").pack(side="left", padx=(4, 0))

        ttk.Label(
            quadro,
            text=(
                "Uma subpasta por processo (MUNICÍPIO - Nº - AAAA-MM-DD). "
                "Em segundo plano o Chrome não aparece; se o site pedir "
                "verificação, desmarque a opção."
            ),
            style="Dica.TLabel",
            wraplength=self._px(940),
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))

    def _criar_acoes(self) -> None:
        quadro = tk.Frame(self, bg=COR_FUNDO)
        quadro.grid(
            row=3,
            column=0,
            sticky="ew",
            padx=self._px(12),
            pady=(self._px(4), 0),
        )

        self.btn_extrair = ttk.Button(
            quadro,
            text="Extrair links colados",
            style="Primario.TButton",
            command=self._iniciar,
        )
        self.btn_extrair.pack(side="left")

        self.btn_parar = ttk.Button(
            quadro,
            text="Parar",
            style="Secundario.TButton",
            command=self._parar,
            state="disabled",
        )
        self.btn_parar.pack(side="left", padx=(8, 0))

    def _criar_progresso(self) -> None:
        rodape = tk.Frame(
            self, bg=COR_CARTAO, highlightbackground=COR_BORDA, highlightthickness=1
        )
        rodape.grid(
            row=4,
            column=0,
            sticky="ew",
            padx=self._px(12),
            pady=(self._px(4), self._px(12)),
        )
        rodape.columnconfigure(2, weight=1)

        # Espiral desenhada em um Canvas: não depende da fonte nem de emoji.
        self.spinner = tk.Canvas(
            rodape,
            width=self._px(18),
            height=self._px(18),
            bg=COR_CARTAO,
            highlightthickness=0,
        )
        self.spinner.grid(row=0, column=0, padx=(12, 4), pady=8)
        lado = self._px(18)
        self._arco_spinner = self.spinner.create_arc(
            2,
            2,
            lado - 2,
            lado - 2,
            start=0,
            extent=100,
            style="arc",
            outline=COR_PRIMARIA,
            width=2,
            state="hidden",
        )

        self.lbl_status = ttk.Label(
            rodape, text="Pronto para começar.", style="Status.TLabel"
        )
        self.lbl_status.grid(row=0, column=1, sticky="w", padx=(0, 12), pady=8)

        self.progresso = ttk.Progressbar(
            rodape,
            mode="determinate",
            maximum=1,
            value=0,
            style="Barra.Horizontal.TProgressbar",
        )
        self.progresso.grid(row=0, column=2, sticky="ew")

        self.btn_abrir_pasta = ttk.Button(
            rodape,
            text="Abrir pasta de saída",
            style="Link.TButton",
            command=self._abrir_pasta,
        )
        self.btn_abrir_pasta.grid(row=0, column=3, sticky="e", padx=12)

        # Atalhos de teclado: F5 busca e Esc interrompe o que estiver rodando.
        self.bind("<F5>", lambda _evento: self._iniciar_busca())
        self.bind("<Escape>", self._atalho_parar)

    def _iniciar_indicador(self, texto: str) -> None:
        """Liga a barra indeterminada e a espiral até chegar progresso real."""
        self.lbl_status.configure(text=texto)
        self._cancelar_spinner()
        self.progresso.stop()
        self.progresso.configure(mode="indeterminate", maximum=1, value=0)
        # 50 ms é o passo normal do ttk; 12 ms piscava em telas com escala.
        self.progresso.start(50)
        self._barra_indeterminada = True
        self._angulo_spinner = 0
        self.spinner.itemconfigure(self._arco_spinner, state="normal", start=0)
        self._agendar_spinner()

    def _agendar_spinner(self) -> None:
        self._spinner_apos = self.after(60, self._animar_spinner)

    def _animar_spinner(self) -> None:
        # O item é reaproveitado: recriar o arco a cada quadro causava pisca.
        self._spinner_apos = None
        self.spinner.itemconfigure(self._arco_spinner, start=self._angulo_spinner)
        self._angulo_spinner = (self._angulo_spinner - 30) % 360
        self._agendar_spinner()

    def _cancelar_spinner(self) -> None:
        if self._spinner_apos is None:
            return
        try:
            self.after_cancel(self._spinner_apos)
        except tk.TclError:
            logger.debug("O temporizador do spinner já havia terminado.")
        self._spinner_apos = None

    def _parar_indicador(self) -> None:
        """Desliga a espiral e volta a barra para o modo determinado."""
        self._cancelar_spinner()
        self.spinner.itemconfigure(self._arco_spinner, state="hidden")
        if self._barra_indeterminada:
            self.progresso.stop()
            self.progresso.configure(mode="determinate")
            self._barra_indeterminada = False

    def _mostrar_progresso(self, feito: int, total: int, texto: str) -> None:
        if self._barra_indeterminada:
            self.progresso.stop()
            self.progresso.configure(mode="determinate")
            self._barra_indeterminada = False
        self.progresso.configure(maximum=max(int(total), 1), value=int(feito))
        self.lbl_status.configure(text=texto)

    def _atalho_parar(self, _evento: object = None) -> None:
        if self._em_execucao:
            self._parar()

    def _montar_aba_planilhas(self) -> None:
        """Aba com as planilhas geradas (duplo clique abre o arquivo)."""
        aba = self.aba_planilhas
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(1, weight=1)

        topo = ttk.Frame(aba)
        topo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(
            topo,
            text="Selecione a planilha do processo para gerar proposta e declarações.",
            style="Dica.TLabel",
        ).pack(side="left")
        self.btn_documentos = ttk.Button(
            topo,
            text="Gerar documentos…",
            style="Primario.TButton",
            command=self._gerar_documentos,
            state="disabled",
        )
        self.btn_documentos.pack(side="right")

        self.btn_limpar_antigas = ttk.Button(
            topo,
            text=f"Limpar antigas ({DIAS_PADRAO} dias)",
            style="Secundario.TButton",
            command=self._limpar_antigas,
        )
        self.btn_limpar_antigas.pack(side="right", padx=(0, 8))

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
        aba = self.aba_empresa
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

        ttk.Button(
            aba,
            text="Salvar dados da empresa",
            style="Primario.TButton",
            command=self._salvar_empresa,
        ).grid(
            row=(len(campos) + 1) // 2 + 1,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(12, 0),
        )

    def _montar_aba_log(self) -> None:
        """Aba com o log da busca/extração."""
        aba = self.aba_log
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
            background="#fbfcfd",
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

        if resultado.movidos:
            self.lbl_status.configure(
                text=f"{len(resultado.movidos)} processo(s) antigo(s) "
                "movido(s) para a Lixeira."
            )
            self._registrar(
                f"Limpeza: {len(resultado.movidos)} processo(s) movido(s) "
                "para a Lixeira.",
                "sucesso",
            )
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
        return (
            edital.promotor,
            edital.numero,
            edital.modalidade,
            edital.lotes,
            edital.disputa_texto,
            fim,
            edital.objeto,
        )

    def _mostrar_editais(self, editais: list[Edital]) -> None:
        """Preenche a aba de resultados marcando o que já foi visto antes."""
        self._parar_indicador()
        self._definir_execucao(False)
        self._cancelar_datas.set()
        self._geracao_busca += 1
        geracao = self._geracao_busca
        self._cancelar_datas = threading.Event()
        self._datas_tentadas.clear()
        self._extraidos_busca.clear()

        pasta = self._pasta_atual or pasta_saida_padrao()
        # Reaproveita as datas já carregadas em buscas anteriores.
        self._editais = preencher_datas(pasta, list(editais))
        novos, conhecidos = registrar_busca(pasta, self._editais)
        ids_novos = {id(edital) for edital in novos}

        for item in self.tree_editais.get_children():
            self.tree_editais.delete(item)
        self._novos_iids = []
        for indice, edital in enumerate(self._editais):
            novo = id(edital) in ids_novos
            if novo:
                self._novos_iids.append(str(indice))
                tags = ("zebra",) if indice % 2 else ()
            else:
                tags = ("conhecido",)
            self.tree_editais.insert(
                "",
                "end",
                iid=str(indice),
                tags=tags,
                values=self._valores_edital(indice, edital),
            )

        self.abas.tab(self.aba_busca, text=f"Buscar editais ({len(self._editais)})")
        self.abas.select(self.aba_busca)
        self.progresso.configure(maximum=1, value=1)
        self._atualizar_botoes_selecao()

        if self._editais:
            self.lbl_status.configure(
                text=f"{len(self._editais)} edital(is) encontrado(s)."
            )
            self.lbl_editais.configure(
                text=(
                    f"{len(novos)} nova(s) e {len(conhecidos)} já vista(s). "
                    "Selecione (Ctrl/Shift) e clique em 'Extrair selecionados'."
                )
            )
            self._registrar(
                f"{len(self._editais)} edital(is): {len(novos)} nova(s), "
                f"{len(conhecidos)} já vista(s) em buscas anteriores.",
                "sucesso" if novos else "aviso",
            )
            self._notificar(novos, conhecidos)
            self._iniciar_carga_datas(pasta, geracao)
        else:
            self.lbl_status.configure(text="Nenhum edital encontrado.")
            self.lbl_editais.configure(text="Nenhum edital encontrado nesta busca.")
            self.notificacao.grid_remove()
            self._registrar("Nenhum edital encontrado nesta busca.", "aviso")
            messagebox.showinfo(
                "BLL Compras",
                "Nenhum edital encontrado para esta atividade e estado.\n\n"
                "Tente outra combinação ou escolha 'Todas as atividades'.",
            )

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

    def _notificar(self, novos: list[Edital], conhecidos: list[Edital]) -> None:
        """Mostra o aviso interno de licitações novas (em vermelho ficam as antigas)."""
        if novos:
            texto = (
                f"{len(novos)} nova(s) licitação(ões) nesta busca — "
                "os processos em vermelho já foram vistos antes."
            )
            self.lbl_notificacao.configure(text=texto, fg=COR_SUCESSO)
            self.btn_novos.configure(state="normal")
        else:
            self.lbl_notificacao.configure(
                text="Nenhuma licitação nova: todas já apareceram em buscas anteriores.",
                fg=COR_AVISO,
            )
            self.btn_novos.configure(state="disabled")
        self.notificacao.grid()

    def _selecionar_novos(self) -> None:
        """Marca só as licitações novas (ignora as que já estavam em vermelho)."""
        if not self._novos_iids:
            return
        self.tree_editais.selection_set(self._novos_iids)
        self.tree_editais.see(self._novos_iids[0])
        self._atualizar_botoes_selecao()

    def _selecionar_todos_editais(self) -> None:
        self.tree_editais.selection_set(self.tree_editais.get_children())
        self._atualizar_botoes_selecao()

    def _limpar_selecao_editais(self) -> None:
        self.tree_editais.selection_remove(self.tree_editais.selection())
        self._atualizar_botoes_selecao()

    def _atualizar_botoes_selecao(self, _evento: object = None) -> None:
        """Habilita as ações que dependem de uma linha selecionada."""
        if self._em_execucao:
            return
        self.btn_extrair_editais.configure(
            state="normal" if self.tree_editais.selection() else "disabled"
        )
        tem_planilha = any(
            not iid.startswith("erro-") for iid in self.arvore.selection()
        )
        self.btn_documentos.configure(
            state="normal" if tem_planilha else "disabled"
        )

    def _extrair_selecionados(self) -> None:
        """Extrai as planilhas dos editais marcados na aba de resultados."""
        if self._em_execucao:
            return

        selecionados = self.tree_editais.selection()
        if not selecionados:
            messagebox.showwarning(
                "BLL Compras",
                "Selecione pelo menos um edital na lista.\n\n"
                "Use Ctrl/Shift para vários ou o botão 'Selecionar todos'.",
            )
            return

        urls: list[str] = []
        vistos: set[str] = set()
        repetidos = 0
        for item in selecionados:
            try:
                indice = int(item)
            except (TypeError, ValueError):
                continue
            if not 0 <= indice < len(self._editais):
                continue
            edital = self._editais[indice]
            chave = chave_edital(edital)
            if chave in vistos or chave in self._extraidos_busca:
                repetidos += 1
                continue
            vistos.add(chave)
            urls.append(edital.url)

        if not urls:
            messagebox.showinfo(
                "BLL Compras",
                "Os editais selecionados já foram extraídos nesta busca.\n\n"
                "Faça uma nova busca se quiser extrair novamente.",
            )
            return

        if repetidos:
            self._registrar(
                f"{repetidos} edital(is) repetido(s) ou já extraído(s) "
                "nesta busca foram ignorados.",
                "aviso",
            )

        if len(urls) > 20 and not messagebox.askyesno(
            "BLL Compras",
            f"Extrair {len(urls)} processo(s)?\n\n"
            "Cada processo abre a página e percorre todos os lotes; isso pode "
            "levar bastante tempo.",
        ):
            return

        self._extrair_urls(urls)

    def _abrir_edital(self, _evento: object = None) -> None:
        """Duplo clique abre a página do processo no navegador padrão."""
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
        for botao in (self.btn_selecionar_todos, self.btn_limpar_selecao):
            botao.configure(state="disabled" if executando else "normal")

        # Ações de seleção e limpeza ficam desabilitadas durante a execução.
        self.btn_extrair_editais.configure(state="disabled")
        self.btn_documentos.configure(state="disabled")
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
                elif tipo == "editais":
                    self._mostrar_editais(conteudo)
                elif tipo == "busca_falhou":
                    self._parar_indicador()
                    self._definir_execucao(False)
                    self.lbl_status.configure(text="A busca falhou.")
                    messagebox.showerror(
                        "BLL Compras",
                        f"Não foi possível buscar os editais:\n\n{conteudo}",
                    )
                elif tipo == "fim":
                    self._finalizar(conteudo)
                elif tipo == "fatal":
                    self._parar_indicador()
                    self._definir_execucao(False)
                    self.lbl_status.configure(text="Falha inesperada.")
                    messagebox.showerror("BLL Compras", f"Falha inesperada:\n\n{conteudo}")
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao processar a fila da interface.")
        finally:
            self.after(150, self._processar_fila)

    def _finalizar(self, resultados: list[ResultadoExecucao]) -> None:
        self._parar_indicador()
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

        if self._cancelar.is_set():
            self.lbl_status.configure(
                text=(
                    f"Interrompido: {len(sucessos)} planilha(s) gerada(s), "
                    f"{len(falhas)} falha(s)."
                )
            )
        else:
            self.lbl_status.configure(
                text=(
                    f"Concluído: {len(sucessos)} planilha(s) gerada(s), "
                    f"{len(falhas)} falha(s)."
                )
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

        self.progresso.configure(
            maximum=max(len(resultados), 1), value=len(resultados)
        )

    def _ao_fechar(self) -> None:
        if self._em_execucao and not messagebox.askyesno(
            "BLL Compras",
            "Há uma execução em andamento.\n\nDeseja realmente sair?",
        ):
            return
        if self._spinner_apos is not None:
            self._cancelar_spinner()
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
