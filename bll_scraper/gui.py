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
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import urlparse

from .execucao import abrir_arquivo, normalizar_urls, processar_urls
from .models import ResultadoExecucao
from .nomes import pasta_saida_padrao

logger = logging.getLogger("bll_scraper")

TITULO = "BLL Compras — Extrator de Licitações"
VERSAO = "2.2"
COR_PRIMARIA = "#1f4e78"
COR_PRIMARIA_ATIVA = "#173d5e"
COR_TEXTO_CLARO = "#dbe5f1"
COR_AVISO = "#a15c00"
COR_ERRO = "#b00020"
COR_SUCESSO = "#1b6b2a"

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


def _habilitar_dpi() -> None:
    """Deixa a janela nítida em monitores com escala (Windows)."""
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def _caminho_recurso(nome: str) -> Path:
    """Localiza arquivos empacotados junto do executável (ícone etc.)."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "recursos" / nome


class AplicativoGUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITULO)
        self.minsize(820, 660)
        self._definir_icone()
        self._config = _carregar_config()
        self._fila: "queue.Queue" = queue.Queue()
        self._cancelar = threading.Event()
        self._thread: threading.Thread | None = None
        self._em_execucao = False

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
        if "vista" in estilo.theme_names():
            estilo.theme_use("vista")
        estilo.configure("TLabel", font=("Segoe UI", 9))
        estilo.configure("TButton", font=("Segoe UI", 9), padding=(10, 4))
        estilo.configure("TCheckbutton", font=("Segoe UI", 9))
        estilo.configure("Dica.TLabel", foreground="#5b6b7c", font=("Segoe UI", 8))
        estilo.configure(
            "Titulo.TLabelframe.Label", font=("Segoe UI", 9, "bold")
        )
        estilo.configure("Treeview", font=("Segoe UI", 9), rowheight=22)
        estilo.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _centralizar(self) -> None:
        largura, altura = 1000, 780
        tela_l = self.winfo_screenwidth()
        tela_a = self.winfo_screenheight()
        x = max((tela_l - largura) // 2, 0)
        y = max((tela_a - altura) // 2 - 20, 0)
        self.geometry(f"{largura}x{altura}+{x}+{y}")

    def _construir(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(6, weight=1)
        self.rowconfigure(7, weight=2)

        self._criar_cabecalho()
        self._criar_links()
        self._criar_pasta()
        self._criar_opcoes()
        self._criar_acoes()
        self._criar_progresso()
        self._criar_resultados()
        self._criar_log()

    def _criar_cabecalho(self) -> None:
        cabecalho = tk.Frame(self, bg=COR_PRIMARIA)
        cabecalho.grid(row=0, column=0, sticky="ew")
        cabecalho.columnconfigure(0, weight=1)

        tk.Label(
            cabecalho,
            text="BLL Compras",
            bg=COR_PRIMARIA,
            fg="white",
            font=("Segoe UI", 16, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(12, 0))

        tk.Label(
            cabecalho,
            text="Extrator de licitações → planilha Excel",
            bg=COR_PRIMARIA,
            fg=COR_TEXTO_CLARO,
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 12))

        tk.Label(
            cabecalho,
            text=f"v{VERSAO}",
            bg=COR_PRIMARIA,
            fg=COR_TEXTO_CLARO,
            font=("Segoe UI", 8),
        ).grid(row=0, column=1, rowspan=2, sticky="e", padx=18)

    def _criar_links(self) -> None:
        quadro = ttk.LabelFrame(
            self, text="1. Links das licitações", style="Titulo.TLabelframe", padding=10
        )
        quadro.grid(row=1, column=0, sticky="ew", padx=12, pady=(12, 6))
        quadro.columnconfigure(0, weight=1)

        topo = ttk.Frame(quadro)
        topo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        topo.columnconfigure(0, weight=1)
        ttk.Label(
            topo,
            text="Cole um link por linha (Process/ProcessView).",
            style="Dica.TLabel",
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(topo, text="Colar", command=self._colar_links).grid(
            row=0, column=1, padx=(6, 0)
        )
        ttk.Button(topo, text="Limpar", command=self._limpar_links).grid(
            row=0, column=2, padx=(6, 0)
        )

        self.txt_links = tk.Text(
            quadro,
            height=4,
            wrap="word",
            font=("Consolas", 10),
            relief="solid",
            borderwidth=1,
            highlightthickness=0,
            undo=True,
        )
        self.txt_links.grid(row=1, column=0, sticky="ew")

        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.txt_links.yview)
        rolagem.grid(row=1, column=1, sticky="ns")
        self.txt_links.configure(yscrollcommand=rolagem.set)

    def _criar_pasta(self) -> None:
        quadro = ttk.LabelFrame(
            self, text="2. Onde salvar as planilhas", style="Titulo.TLabelframe", padding=10
        )
        quadro.grid(row=2, column=0, sticky="ew", padx=12, pady=6)
        quadro.columnconfigure(0, weight=1)

        self.var_pasta = tk.StringVar(value=str(pasta_saida_padrao()))
        self.entry_pasta = ttk.Entry(quadro, textvariable=self.var_pasta)
        self.entry_pasta.grid(row=0, column=0, sticky="ew")
        self.btn_pasta = ttk.Button(quadro, text="Escolher…", command=self._escolher_pasta)
        self.btn_pasta.grid(row=0, column=1, padx=(6, 0))

        ttk.Label(
            quadro,
            text=(
                "Será criada uma subpasta por processo, "
                "ex.: MUNICÍPIO - Nº DO PROCESSO - AAAA-MM-DD"
            ),
            style="Dica.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _criar_opcoes(self) -> None:
        quadro = ttk.LabelFrame(
            self, text="3. Opções", style="Titulo.TLabelframe", padding=10
        )
        quadro.grid(row=3, column=0, sticky="ew", padx=12, pady=6)

        self.var_abrir = tk.BooleanVar(value=True)
        self.var_segundo_plano = tk.BooleanVar(value=True)
        self.var_debug = tk.BooleanVar(value=False)
        self.var_timeout = tk.StringVar(value="45")

        self.chk_abrir = ttk.Checkbutton(
            quadro,
            text="Abrir a planilha automaticamente ao terminar",
            variable=self.var_abrir,
        )
        self.chk_abrir.grid(row=0, column=0, sticky="w", padx=(0, 18))

        self.chk_segundo_plano = ttk.Checkbutton(
            quadro,
            text="Executar em segundo plano (sem mostrar o Chrome)",
            variable=self.var_segundo_plano,
        )
        self.chk_segundo_plano.grid(row=0, column=1, sticky="w", padx=(0, 18))

        self.chk_debug = ttk.Checkbutton(
            quadro,
            text="Salvar HTMLs para diagnóstico",
            variable=self.var_debug,
        )
        self.chk_debug.grid(row=0, column=2, sticky="w", padx=(0, 18))

        tempo = ttk.Frame(quadro)
        tempo.grid(row=0, column=3, sticky="w")
        ttk.Label(tempo, text="Tempo limite por etapa:").grid(row=0, column=0)
        self.spin_timeout = ttk.Spinbox(
            tempo,
            from_=15,
            to=300,
            increment=5,
            width=5,
            textvariable=self.var_timeout,
        )
        self.spin_timeout.grid(row=0, column=1, padx=(6, 4))
        ttk.Label(tempo, text="s").grid(row=0, column=2)

        ttk.Label(
            quadro,
            text=(
                "Em segundo plano o Chrome não aparece. Se o site pedir "
                "verificação, desmarque a opção e tente de novo."
            ),
            style="Dica.TLabel",
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))

    def _criar_acoes(self) -> None:
        quadro = ttk.Frame(self)
        quadro.grid(row=4, column=0, sticky="ew", padx=12, pady=(6, 0))

        self.btn_extrair = tk.Button(
            quadro,
            text="Extrair planilha",
            command=self._iniciar,
            bg=COR_PRIMARIA,
            fg="white",
            activebackground=COR_PRIMARIA_ATIVA,
            activeforeground="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            cursor="hand2",
            padx=18,
            pady=7,
        )
        self.btn_extrair.pack(side="left")

        self.btn_parar = ttk.Button(
            quadro, text="Parar", command=self._parar, state="disabled"
        )
        self.btn_parar.pack(side="left", padx=(8, 0))

        self.btn_abrir_pasta = ttk.Button(
            quadro, text="Abrir pasta de saída", command=self._abrir_pasta
        )
        self.btn_abrir_pasta.pack(side="right")

    def _criar_progresso(self) -> None:
        quadro = ttk.Frame(self)
        quadro.grid(row=5, column=0, sticky="sew", padx=12, pady=(10, 0))
        quadro.columnconfigure(0, weight=1)

        self.lbl_status = ttk.Label(quadro, text="Pronto para começar.")
        self.lbl_status.grid(row=0, column=0, sticky="w")

        self.progresso = ttk.Progressbar(quadro, mode="determinate", maximum=1, value=0)
        self.progresso.grid(row=1, column=0, sticky="ew", pady=(4, 0))

    def _criar_resultados(self) -> None:
        quadro = ttk.LabelFrame(
            self,
            text="Planilhas geradas (dê um duplo clique para abrir)",
            style="Titulo.TLabelframe",
            padding=8,
        )
        quadro.grid(row=6, column=0, sticky="nsew", padx=12, pady=(10, 6))
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(0, weight=1)

        colunas = ("arquivo", "detalhe")
        self.arvore = ttk.Treeview(quadro, columns=colunas, show="headings", height=5)
        self.arvore.heading("arquivo", text="Arquivo")
        self.arvore.heading("detalhe", text="Conteúdo / situação")
        self.arvore.column("arquivo", width=430, anchor="w")
        self.arvore.column("detalhe", width=380, anchor="w")
        self.arvore.grid(row=0, column=0, sticky="nsew")
        self.arvore.bind("<Double-1>", self._abrir_selecionado)

        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.arvore.yview)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.arvore.configure(yscrollcommand=rolagem.set)

    def _criar_log(self) -> None:
        quadro = ttk.LabelFrame(
            self, text="Detalhes da execução", style="Titulo.TLabelframe", padding=8
        )
        quadro.grid(row=7, column=0, sticky="nsew", padx=12, pady=(0, 12))
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(0, weight=1)

        self.txt_log = tk.Text(
            quadro,
            height=9,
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

        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.txt_log.yview)
        rolagem.grid(row=0, column=1, sticky="ns")
        self.txt_log.configure(yscrollcommand=rolagem.set)

        self.rowconfigure(7, weight=2)

    # ------------------------------------------------------------- utilidades
    def _aplicar_config(self) -> None:
        pasta = self._config.get("pasta")
        if isinstance(pasta, str) and pasta.strip():
            self.var_pasta.set(pasta)

        self.var_abrir.set(bool(self._config.get("abrir", True)))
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
            "abrir": self.var_abrir.get(),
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

    # -------------------------------------------------------------- execução
    @staticmethod
    def _url_valida(url: str) -> bool:
        partes = urlparse(url)
        return (
            partes.scheme in {"http", "https"}
            and "bllcompras.com" in partes.netloc.lower()
            and "ProcessView" in partes.path
        )

    def _iniciar(self) -> None:
        if self._em_execucao:
            return

        urls = normalizar_urls(self.txt_links.get("1.0", "end").splitlines())
        if not urls:
            messagebox.showwarning(
                "BLL Compras", "Cole o link da licitação antes de extrair."
            )
            return

        invalidas = [url for url in urls if not self._url_valida(url)]
        if invalidas:
            lista = "\n".join(f"• {url}" for url in invalidas[:5])
            messagebox.showerror(
                "Link inválido",
                "Estes links não parecem ser de um processo da BLL Compras:\n\n"
                f"{lista}\n\nO link deve conter bllcompras.com e Process/ProcessView.",
            )
            return

        texto_pasta = self.var_pasta.get().strip()
        pasta = Path(texto_pasta).expanduser() if texto_pasta else pasta_saida_padrao()
        try:
            pasta.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(
                "Pasta inválida", f"Não foi possível usar a pasta:\n{pasta}\n\n{exc}"
            )
            return
        self.var_pasta.set(str(pasta))

        self._salvar_config()
        self._cancelar.clear()
        self._limpar_resultados()
        self._configurar_log(pasta, self.var_debug.get())
        self._definir_execucao(True)
        self.progresso.configure(maximum=len(urls), value=0)
        self.lbl_status.configure(
            text=f"Extraindo 0 de {len(urls)} processo(s)…"
        )

        opcoes = {
            "headless": self.var_segundo_plano.get(),
            "timeout": self._timeout(),
            "debug": self.var_debug.get(),
            "abrir": self.var_abrir.get(),
        }
        self._thread = threading.Thread(
            target=self._executar,
            args=(urls, pasta, opcoes),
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
                abrir=opcoes["abrir"],
                cancelado=self._cancelar,
                ao_progresso=lambda feito, total: self._fila.put(
                    ("progresso", (feito, total))
                ),
            )
        except BaseException as exc:  # noqa: BLE001
            logger.exception("Falha inesperada na extração.")
            self._fila.put(("fatal", str(exc)))
        else:
            self._fila.put(("fim", resultados))

    def _parar(self) -> None:
        self._cancelar.set()
        self.btn_parar.configure(state="disabled")
        self.lbl_status.configure(
            text="Parando… o processo atual será concluído e os demais ignorados."
        )
        self._registrar("Parada solicitada pelo usuário.", "aviso")

    def _definir_execucao(self, executando: bool) -> None:
        self._em_execucao = executando
        self.btn_extrair.configure(state="disabled" if executando else "normal")
        self.btn_parar.configure(state="normal" if executando else "disabled")
        estado = "disabled" if executando else "normal"
        self.txt_links.configure(state=estado)
        self.entry_pasta.configure(state=estado)
        self.btn_pasta.configure(state=estado)
        self.spin_timeout.configure(state=estado)
        for caixa in (self.chk_abrir, self.chk_segundo_plano, self.chk_debug):
            caixa.configure(state=estado)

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
                    self.progresso.configure(maximum=total, value=feito)
                    self.lbl_status.configure(
                        text=f"Extraindo {feito} de {total} processo(s)…"
                    )
                elif tipo == "fim":
                    self._finalizar(conteudo)
                elif tipo == "fatal":
                    self._definir_execucao(False)
                    self.lbl_status.configure(text="Falha inesperada.")
                    messagebox.showerror("BLL Compras", f"Falha inesperada:\n\n{conteudo}")
        except queue.Empty:
            pass

        self.after(150, self._processar_fila)

    def _finalizar(self, resultados: list[ResultadoExecucao]) -> None:
        self._definir_execucao(False)

        sucessos = [r for r in resultados if r.arquivo is not None]
        falhas = [r for r in resultados if r.erro is not None]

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
                )
            else:
                self.arvore.insert(
                    "",
                    "end",
                    iid=f"erro-{indice}",
                    values=(resultado.url, f"Falhou: {resultado.erro or 'erro desconhecido'}"),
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

        if sucessos:
            self.progresso.configure(value=len(resultados))

    def _ao_fechar(self) -> None:
        if self._em_execucao and not messagebox.askyesno(
            "BLL Compras",
            "A extração está em andamento.\n\nDeseja realmente sair?",
        ):
            return
        self._cancelar.set()
        self.destroy()


def main(autoteste: bool = False) -> int:
    """Abre a janela. ``autoteste`` só é usado na validação do executável."""
    _habilitar_dpi()
    aplicativo = AplicativoGUI()
    if autoteste:
        aplicativo.after(800, aplicativo.destroy)
    aplicativo.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
