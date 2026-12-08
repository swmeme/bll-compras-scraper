"""Orquestração do acesso ao site da BLL Compras com Selenium."""

from __future__ import annotations

import logging
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    JavascriptException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .models import Lote, Processo
from .parsing import mesmo_numero, parse_info_gerais, parse_painel_lote

logger = logging.getLogger("bll_scraper")


class ScrapingError(RuntimeError):
    """Erro esperado durante a extração (URL inválida, página não carregou...)."""


DOMINIO_BLL = "bllcompras.com"


def url_de_processo(url: str) -> bool:
    """Diz se o link é de um processo da BLL Compras.

    Aceita o domínio e seus subdomínios, mas não endereços parecidos como
    ``bllcompras.com.outro-site`` ou ``outrabllcompras.com``.
    """
    partes = urlparse((url or "").strip())
    host = (partes.hostname or "").lower()
    return (
        partes.scheme in {"http", "https"}
        and (host == DOMINIO_BLL or host.endswith("." + DOMINIO_BLL))
        and "Process/ProcessView" in partes.path
    )


def validar_selenium() -> None:
    """Força o import dos drivers que o Selenium carrega sob demanda.

    O Selenium 4.5x resolve ``webdriver.Chrome`` por ``__getattr__`` +
    ``importlib``; o PyInstaller não enxerga esse caminho na análise estática.
    Se o módulo ficar de fora do executável, o erro só apareceria quando o
    usuário clicasse em "Buscar editais". O ``--autoteste`` chama esta função
    para falhar já na geração do instalador.
    """
    # Acessar os atributos dispara o mesmo import usado por abrir_navegador().
    for atributo in ("Chrome", "ChromeOptions", "ChromeService"):
        getattr(webdriver, atributo)


def abrir_navegador(timeout: int = 45, headless: bool = True) -> webdriver.Chrome:
    """Inicia o Chrome já configurado (segundo plano por padrão).

    Fica fora da classe porque a busca de editais usa exatamente o mesmo
    navegador da extração: mesmo User-Agent, sem console e com os ajustes
    que reduzem o bloqueio anti-robô do site.
    """
    opcoes = Options()
    # Não espera imagens/fontes/analytics: o conteúdo útil vem do DOM.
    opcoes.page_load_strategy = "eager"
    opcoes.add_experimental_option(
        "prefs",
        {
            "profile.managed_default_content_settings.images": 2,
            "profile.default_content_setting_values.notifications": 2,
        },
    )
    opcoes.add_argument("--lang=pt-BR")
    opcoes.add_argument("--disable-notifications")
    opcoes.add_argument("--disable-gpu")
    opcoes.add_argument("--window-size=1400,1000")
    opcoes.add_argument("--log-level=3")
    opcoes.add_experimental_option("excludeSwitches", ["enable-logging"])
    if headless:
        opcoes.add_argument("--headless=new")
        # Reduz as diferenças entre o Chrome normal e o headless, o que
        # ajuda a passar pela verificação anti-robô do site.
        opcoes.add_argument("--disable-blink-features=AutomationControlled")
        opcoes.add_argument("--no-first-run")
        opcoes.add_argument("--no-default-browser-check")

    logger.debug("Iniciando o Chrome (headless=%s)...", headless)
    # Sem CREATE_NO_WINDOW o chromedriver abre um console piscando na tela.
    servico = None
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        servico = Service(creation_flags=subprocess.CREATE_NO_WINDOW)

    driver = webdriver.Chrome(options=opcoes, service=servico)
    driver.set_page_load_timeout(max(timeout, 60))

    if headless:
        _ajustar_para_segundo_plano(driver)
    return driver


def _ajustar_para_segundo_plano(driver: webdriver.Chrome) -> None:
    """Evita sinais óbvios de automação que atrapalham o anti-robô do site."""
    try:
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": (
                    "Object.defineProperty(navigator, 'webdriver', "
                    "{get: () => undefined});"
                )
            },
        )
        agente = driver.execute_script("return navigator.userAgent;") or ""
        if "HeadlessChrome" in agente:
            driver.execute_cdp_cmd(
                "Network.setUserAgentOverride",
                {"userAgent": agente.replace("HeadlessChrome", "Chrome")},
            )
    except Exception:  # noqa: BLE001
        logger.debug(
            "Não foi possível aplicar os ajustes de segundo plano.", exc_info=True
        )


class BLLScraper:
    """Extrai informações gerais e os itens de cada lote de um processo BLL."""

    def __init__(
        self,
        timeout: int = 45,
        headless: bool = True,
        debug_dir: Path | None = None,
    ) -> None:
        self.timeout = timeout
        self.headless = headless
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self.driver: webdriver.Chrome | None = None

    # ------------------------------------------------------------------ API
    def scrape(self, url: str, manter_navegador: bool = False) -> Processo:
        """Abre o processo, extrai as informações gerais e todos os lotes.

        ``manter_navegador`` evita fechar o Chrome ao final, para reaproveitar
        o mesmo navegador nos próximos processos da fila.
        """
        self._validar_url(url)
        try:
            if self.driver is None:
                self._abrir_navegador()
            logger.info("Acessando a página do processo...")
            self.driver.get(url)  # type: ignore[union-attr]
            self._esperar_pagina_inicial()

            html_inicial = self._html_painel()
            campos = parse_info_gerais(html_inicial, url)
            processo = Processo(url=url, campos=campos)
            logger.info(
                "Processo: %s | Edital: %s | Fase: %s",
                processo.promotor or "(sem promotor)",
                processo.numero_edital or "(sem número)",
                campos.get("FASE", "") or "(sem fase)",
            )
            self._salvar_debug("processo", html_inicial, processo)

            if self._abrir_lotes():
                processo.lotes = self._coletar_lotes(processo)
            else:
                logger.warning("Este processo não apresenta a seção de lotes.")

            logger.info(
                "Extração concluída: %d lote(s), %d item(ns), total de referência R$ %.2f",
                len(processo.lotes),
                processo.total_itens,
                processo.total_referencia,
            )
            return processo
        finally:
            if not manter_navegador:
                self.fechar()

    def fechar(self) -> None:
        if self.driver is not None:
            try:
                self.driver.quit()
            except WebDriverException:
                pass
            finally:
                self.driver = None

    # ------------------------------------------------------------ navegador
    def _validar_url(self, url: str) -> None:
        if not url or not url.strip():
            raise ScrapingError("A URL não pode estar vazia.")
        if not url_de_processo(url):
            raise ScrapingError(
                "A URL precisa ser de um processo da BLL Compras "
                "(http(s)://bllcompras.com com 'Process/ProcessView')."
            )

    def _abrir_navegador(self) -> None:
        self.driver = abrir_navegador(timeout=self.timeout, headless=self.headless)

    # ------------------------------------------------------------ utilidades
    @property
    def _driver(self) -> webdriver.Chrome:
        if self.driver is None:
            raise ScrapingError("O navegador não foi iniciado.")
        return self.driver

    def _esperar(self, condicao, descricao: str, timeout: int | None = None):
        try:
            return WebDriverWait(
                self._driver, timeout or self.timeout, poll_frequency=0.1
            ).until(condicao)
        except TimeoutException as exc:
            raise ScrapingError(f"Tempo esgotado aguardando {descricao}.") from exc

    def _esperar_pagina_inicial(self) -> None:
        self._esperar(
            EC.presence_of_element_located((By.ID, "ProcessViewInfo")),
            "a página do processo carregar",
        )

    def _html_painel(self) -> str:
        elemento = self._driver.find_element(By.ID, "ProcessViewInfo")
        return elemento.get_attribute("outerHTML") or self._driver.page_source

    def _clicar(self, elemento: WebElement) -> None:
        """Clica com fallback via JavaScript (o site usa muitas ações inline)."""
        self._driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", elemento
        )
        try:
            elemento.click()
        except (ElementClickInterceptedException, StaleElementReferenceException, WebDriverException):
            try:
                self._driver.execute_script("arguments[0].click();", elemento)
            except (JavascriptException, StaleElementReferenceException) as exc:
                raise ScrapingError("Não foi possível clicar no elemento da página.") from exc

    def _salvar_debug(self, prefixo: str, html: str, processo: Processo | None = None) -> None:
        if self.debug_dir is None:
            return
        self.debug_dir.mkdir(parents=True, exist_ok=True)
        base = " ".join(
            parte
            for parte in (
                processo.promotor if processo else "",
                processo.numero_edital if processo else "",
            )
            if parte
        )
        nome = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_")[:50] or "processo"
        arquivo = self.debug_dir / f"{nome}_{prefixo}.html"
        arquivo.write_text(html, encoding="utf-8")
        logger.debug("HTML salvo para diagnóstico: %s", arquivo)

    # ----------------------------------------------------------------- lotes
    def _abrir_lotes(self) -> bool:
        """Clica no botão 'Lotes' e aguarda a lista de lotes aparecer."""
        botoes = self._driver.find_elements(By.CSS_SELECTOR, "button[onclick*='GetBatchesInfo']")
        if not botoes:
            botoes = self._driver.find_elements(
                By.XPATH, "//button[contains(translate(., 'LOTES', 'lotes'), 'lote')]"
            )
        if not botoes:
            logger.warning("Botão 'Lotes' não encontrado nesta página.")
            return False

        logger.info("Abrindo a seção de lotes...")
        self._clicar(botoes[0])
        try:
            self._esperar(
                EC.presence_of_element_located((By.CSS_SELECTOR, "#batchListRows tr[onclick]")),
                "a lista de lotes",
            )
            return True
        except ScrapingError:
            # Alguns processos abrem direto o painel de um lote único.
            if self._driver.find_elements(By.ID, "ProcessBatchItems"):
                logger.info("Processo com painel de lote único.")
                return True
            logger.warning(
                "Não foi possível carregar a lista de lotes. O site pode ter pedido "
                "verificação (captcha) ou a página demorou além do tempo limite."
            )
            return False

    def _linhas_lotes(self) -> list[WebElement]:
        return self._driver.find_elements(By.CSS_SELECTOR, "#batchListRows tr[onclick]")

    def _coletar_lotes(self, processo: Processo) -> list[Lote]:
        # Se o painel de um lote já estiver aberto (processo com lote único),
        # não existe lista para percorrer.
        if not self._linhas_lotes():
            if self._driver.find_elements(By.ID, "ProcessBatchItems"):
                html = self._html_painel()
                lote = parse_painel_lote(html)
                self._salvar_debug("lote_unico", html, processo)
                logger.info("Lote único extraído: %s item(ns).", len(lote.itens))
                return [lote]
            return []

        total = len(self._linhas_lotes())
        logger.info("Encontrados %d lote(s) para processar.", total)
        lotes: list[Lote] = []

        for indice in range(1, total + 1):
            linhas = self._linhas_lotes()
            if indice > len(linhas):
                logger.warning("A lista de lotes mudou durante a extração; parando.")
                break

            linha = linhas[indice - 1]
            # A célula pode vir vazia se a lista ainda estiver carregando.
            linhas_texto = (linha.text or "").strip().splitlines()
            numero_esperado = linhas_texto[0].strip() if linhas_texto else ""
            if not numero_esperado:
                numero_esperado = str(indice)

            logger.info("[%d/%d] Abrindo o lote %s...", indice, total, numero_esperado)
            try:
                self._clicar(linha)
                self._aguardar_painel_lote(numero_esperado)
            except ScrapingError as exc:
                logger.warning("%s Lote %s ignorado.", exc, numero_esperado)
                continue

            html_lote = self._html_painel()
            lote = parse_painel_lote(html_lote, numero_esperado)

            # Proteção contra painel antigo (caso o clique não tenha atualizado).
            if lote.numero and numero_esperado and not mesmo_numero(lote.numero, numero_esperado):
                logger.warning(
                    "O painel exibido é do lote %s, mas o esperado era %s; ignorando.",
                    lote.numero,
                    numero_esperado,
                )
                continue

            self._salvar_debug(f"lote_{numero_esperado}", html_lote, processo)
            lotes.append(lote)
            logger.info(
                "Lote %s%s: %d item(ns).",
                lote.numero or numero_esperado,
                f" - {lote.titulo}" if lote.titulo else "",
                len(lote.itens),
            )
        return lotes

    def _aguardar_painel_lote(self, numero: str) -> None:
        """Espera o painel do lote clicado substituir o painel anterior.

        O site troca todo o HTML do painel via AJAX. O campo ``#Number`` é o
        marcador confiável de que o lote correto terminou de carregar.
        """
        def condicao(driver: webdriver.Chrome) -> bool:
            try:
                campo = driver.find_element(By.CSS_SELECTOR, "#ProcessBatchItems #Number")
                return mesmo_numero(campo.get_attribute("value"), numero)
            except (NoSuchElementException, StaleElementReferenceException, WebDriverException):
                return False

        try:
            WebDriverWait(self._driver, self.timeout, poll_frequency=0.1).until(condicao)
        except TimeoutException as exc:
            raise ScrapingError(
                f"O lote {numero} não carregou dentro de {self.timeout}s."
            ) from exc

        # Pequena folga para o navegador terminar de aplicar o HTML recebido.
        time.sleep(0.1)
