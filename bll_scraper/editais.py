"""Busca de licitações na página de editais da BLL Compras.

https://bll.org.br/editais/ exibe um iframe com o formulário de busca da BLL
(``Process/ProcessSearchActivity``). O formulário exige uma atividade **e** um
estado; não existe opção "todos" no site. Para "todas as atividades" ou "todos
os estados" o programa consulta todas as combinações e junta os resultados,
removendo processos repetidos.

A leitura é feita pelo próprio navegador (Selenium): a resposta da busca passa
por um reCAPTCHA invisível e só existe depois que o JavaScript da página roda.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, Sequence
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .opcoes import id_atividade, id_estado
from .parsing import normalizar
from .scraper import ScrapingError, abrir_navegador

logger = logging.getLogger("bll_scraper")

# Página usada pelo iframe de https://bll.org.br/editais/.
PAGINA_BUSCA = "https://bllcompras.com/Process/ProcessSearchActivity"
SITE = "https://bllcompras.com"

# Quantas combinações são pedidas de uma vez e quantas requisições simultâneas.
# Valores altos demais podem ser barrados pelo site; 12 é rápido e estável.
TAMANHO_LOTE = 150
CONCORRENCIA = 12

AoProgresso = Callable[[int, int], None]

# Executado dentro da página: lê as opções dos selects e devolve os ids.
_JS_OPCOES = """
const atividade = document.getElementById('fkActivity');
const estado = document.getElementById('fkState');
if (!atividade || !estado) {
  return {erro: 'Formulário de busca não encontrado.'};
}
const valores = (select) => [...select.options].map((o) => o.value).filter(Boolean);
return {atividades: valores(atividade), estados: valores(estado)};
"""

# Executado dentro da página: obtém o token do reCAPTCHA e consulta cada
# combinação via fetch, respeitando o limite de requisições simultâneas.
_JS_CONSULTA = """
const done = arguments[arguments.length - 1];
const [combos, concorrencia] = arguments[0];
(async () => {
  const token = await ExecuteCaptcha('processActivitySearch');
  const resultados = [];
  const falhas = [];
  let proximo = 0;

  async function trabalhador() {
    while (proximo < combos.length) {
      const [atividade, estado] = combos[proximo++];
      const url = '/Process/GetProcessByActivity?idActivity=' + atividade +
                  '&idState=' + estado + '&token=' + encodeURIComponent(token);
      try {
        const resposta = await fetch(url, {
          method: 'POST',
          headers: {'Content-Type': 'application/json;charset=utf-8'}
        });
        const dados = await resposta.json();
        if (dados.modal === 'error') {
          const texto = (dados.html || '').replace(/<[^>]+>/g, ' ').replace(/\\s+/g, ' ');
          falhas.push([atividade, estado, texto.trim()]);
        } else {
          resultados.push([atividade, estado, dados.html || '']);
        }
      } catch (erro) {
        falhas.push([atividade, estado, String(erro)]);
      }
    }
  }

  await Promise.all(Array.from({length: concorrencia}, trabalhador));
  done({resultados, falhas});
})().catch((erro) => done({erro: String(erro)}));
"""


@dataclass(frozen=True)
class Edital:
    """Um edital listado na busca do site (resumo, sem os lotes)."""

    url: str
    promotor: str = ""
    numero: str = ""
    modalidade: str = ""
    objeto: str = ""
    lotes: int = 0
    disputa: datetime | None = None
    fim_propostas: datetime | None = None

    @property
    def disputa_texto(self) -> str:
        """Data da disputa no formato da interface (``dd/mm/aaaa hh:mm``)."""
        return self.disputa.strftime("%d/%m/%Y %H:%M") if self.disputa else ""

    @property
    def fim_propostas_texto(self) -> str:
        """Fim do recebimento de propostas no formato da interface."""
        if not self.fim_propostas:
            return ""
        return self.fim_propostas.strftime("%d/%m/%Y %H:%M")


def parse_editais(html: str) -> list[Edital]:
    """Lê o HTML devolvido pela busca (fragmento de ``<tr>``) e monta a lista.

    Função pura, usada também nos testes com HTML salvo.
    """
    if not html or not html.strip():
        return []

    sopa = BeautifulSoup(f"<table><tbody>{html}</tbody></table>", "html.parser")
    editais: list[Edital] = []

    for linha in sopa.find_all("tr"):
        celulas = linha.find_all("td")
        # Uma linha válida tem: link, promotor, nº, modalidade, objeto, lotes e data.
        if len(celulas) < 7:
            continue
        link = celulas[0].find("a", href=True)
        if link is None:
            continue

        url = urljoin(SITE, str(link.get("href", "")).strip())
        if "ProcessView" not in url:
            continue

        editais.append(
            Edital(
                url=url,
                promotor=_texto(celulas[1]),
                numero=_texto(celulas[2]),
                modalidade=_texto(celulas[3]),
                objeto=_texto(celulas[4]),
                lotes=_inteiro(_texto(celulas[5])),
                disputa=_data(_texto(celulas[6])),
            )
        )

    return editais


def chave_edital(edital: Edital) -> str:
    """Identidade do processo: promotor + número.

    O link de cada processo (``param1``) muda a cada consulta, então o mesmo
    edital aparece com URLs diferentes ao consultar várias atividades. Serve
    também para o histórico de buscas reconhecer processos já vistos.
    """
    numero = normalizar(edital.numero)
    return f"{normalizar(edital.promotor)}|{numero or normalizar(edital.url)}"


def juntar_editais(editais: Iterable[Edital]) -> list[Edital]:
    """Remove processos repetidos e ordena pela data da disputa."""
    unicos: dict[str, Edital] = {}
    for edital in editais:
        unicos.setdefault(chave_edital(edital), edital)

    return sorted(
        unicos.values(),
        key=lambda edital: (
            edital.disputa or datetime.max,
            edital.promotor,
            edital.numero,
        ),
    )


def combinacoes(
    atividades: Sequence[str], estados: Sequence[str]
) -> list[tuple[str, str]]:
    """Produto cartesiano atividade × estado, na ordem informada."""
    return [(atividade, estado) for atividade in atividades for estado in estados]


class BuscadorEditais:
    """Abre a página de busca uma vez e consulta as combinações pedidas."""

    def __init__(self, headless: bool = True, timeout: int = 45) -> None:
        self.headless = headless
        self.timeout = timeout
        self.driver = None

    def buscar(
        self,
        atividade: str | None = None,
        estado: str | None = None,
        *,
        cancelado: threading.Event | None = None,
        ao_progresso: AoProgresso | None = None,
    ) -> list[Edital]:
        """Consulta todas as combinações necessárias e devolve os editais.

        ``atividade``/``estado`` são ids do site; ``None`` significa "todos".
        """
        try:
            self._abrir()
            disponiveis = self._opcoes_da_pagina()
            atividades = [atividade] if atividade else disponiveis["atividades"]
            estados = [estado] if estado else disponiveis["estados"]
        except (TimeoutException, WebDriverException) as exc:
            raise ScrapingError(f"Não foi possível abrir a busca de editais: {exc}") from exc

        pedidos = combinacoes(atividades, estados)
        if not pedidos:
            raise ScrapingError("O site não informou nenhuma atividade/estado.")

        logger.info(
            "Consultando %d combinação(ões) de atividade e estado...",
            len(pedidos),
        )

        editais: list[Edital] = []
        consultados = 0
        falhas = 0

        for inicio in range(0, len(pedidos), TAMANHO_LOTE):
            if cancelado is not None and cancelado.is_set():
                logger.info("Busca interrompida pelo usuário.")
                break

            lote = pedidos[inicio : inicio + TAMANHO_LOTE]
            resposta = self._consultar(lote)
            consultados += len(lote)

            encontrados = []
            for _, _, html in resposta.get("resultados", []):
                encontrados.extend(parse_editais(html))
            editais.extend(encontrados)
            falhas += len(resposta.get("falhas", []))

            distintos = len({chave_edital(edital) for edital in editais})
            logger.info(
                "[%d/%d] combinações consultadas: %d edital(is) até agora.",
                consultados,
                len(pedidos),
                distintos,
            )
            if ao_progresso is not None:
                ao_progresso(consultados, len(pedidos))

        if falhas:
            logger.warning("%d combinação(ões) não puderam ser consultadas.", falhas)

        resultado = juntar_editais(editais)
        logger.info(
            "Busca concluída: %d processo(s) distinto(s) encontrado(s).",
            len(resultado),
        )
        return resultado

    def fechar(self) -> None:
        """Fecha o navegador, se estiver aberto."""
        if self.driver is not None:
            try:
                self.driver.quit()
            except WebDriverException:
                pass
            finally:
                self.driver = None

    # ------------------------------------------------------------ interno
    def _abrir(self) -> None:
        self.driver = abrir_navegador(timeout=self.timeout, headless=self.headless)
        self.driver.set_script_timeout(600)
        self.driver.get(PAGINA_BUSCA)

        WebDriverWait(self.driver, self.timeout).until(
            EC.presence_of_element_located((By.ID, "fkActivity"))
        )
        # O formulário só funciona depois que o script de captcha carrega.
        WebDriverWait(self.driver, self.timeout).until(
            lambda driver: driver.execute_script(
                "return typeof ExecuteCaptcha === 'function';"
            )
        )

    def _opcoes_da_pagina(self) -> dict[str, list[str]]:
        """Lê as atividades e estados direto dos selects da página."""
        resposta = self.driver.execute_script(_JS_OPCOES) or {}
        if resposta.get("erro"):
            raise ScrapingError(str(resposta["erro"]))
        return {
            "atividades": [str(valor) for valor in resposta.get("atividades", [])],
            "estados": [str(valor) for valor in resposta.get("estados", [])],
        }

    def _consultar(self, lote: Sequence[tuple[str, str]]) -> dict:
        """Consulta um lote de combinações, tentando de novo em caso de falha."""
        for tentativa in (1, 2):
            try:
                resposta = self.driver.execute_async_script(
                    _JS_CONSULTA, [list(lote), CONCORRENCIA]
                )
            except WebDriverException as exc:
                resposta = {"erro": str(exc)}

            if isinstance(resposta, dict) and not resposta.get("erro"):
                return resposta

            erro = resposta.get("erro") if isinstance(resposta, dict) else resposta
            logger.warning("Falha na consulta (tentativa %d): %s", tentativa, erro)
            if tentativa == 1:
                time.sleep(2)

        raise ScrapingError("Não foi possível consultar os editais no site.")


def buscar_editais(
    atividade: str | None = None,
    estado: str | None = None,
    *,
    headless: bool = True,
    timeout: int = 45,
    cancelado: threading.Event | None = None,
    ao_progresso: AoProgresso | None = None,
) -> list[Edital]:
    """Busca os editais no site.

    ``atividade`` aceita o id ou o nome (ex.: ``"45"`` ou ``"MOBILIÁRIO EM
    GERAL"``); ``estado`` aceita a sigla ou o id (ex.: ``"CE"`` ou ``"6"``).
    ``None`` significa todas as atividades/todos os estados.
    """
    buscador = BuscadorEditais(headless=headless, timeout=timeout)
    try:
        return buscador.buscar(
            id_atividade(atividade),
            id_estado(estado),
            cancelado=cancelado,
            ao_progresso=ao_progresso,
        )
    finally:
        buscador.fechar()


def _texto(celula) -> str:
    return " ".join(celula.get_text(" ", strip=True).split())


def _inteiro(texto: str) -> int:
    try:
        return int(texto)
    except (TypeError, ValueError):
        return 0


def _data(texto: str) -> datetime | None:
    """Converte a data da disputa (``dd/mm/aaaa hh:mm``), se estiver válida."""
    for formato in ("%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato)
        except (TypeError, ValueError):
            continue
    return None
