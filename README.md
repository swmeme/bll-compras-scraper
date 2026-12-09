# BLL Compras — extrator de licitações

Nova fase do projeto de scraping das páginas de licitação da
[BLL Compras](https://bllcompras.com). O objetivo é o mesmo da pasta antiga:
**ler um processo e gerar um Excel com os dados gerais e com os itens de cada
lote**, no formato usado para montar a proposta.

A diferença é que agora o código está organizado, testável e menos dependente
de XPaths absolutos (aqueles `/html/body/div[2]/...`, que quebravam a cada
pequena mudança de layout).

## Novidades das versões 2.6.0 a 2.8.0

- **Novo visual com três temas**: navegação lateral com ícones, cartões e
  botões arredondados, tipografia Segoe UI Variable. Escolha **Híbrido**,
  **Light** ou **Glass** na barra lateral; a preferência fica salva. A troca de
  tema reinicia o aplicativo para aplicar as cores em todos os widgets.
- **Layout mais próximo do painel**: cards de resumo no topo, filtros
  compactos, painel de opções recolhível, ações de seleção enxutas e menu com
  ícones. A tabela ganhou mais espaço e cabe sem rolagem horizontal na janela
  padrão.
- **Situação e legenda dos processos**: cada linha mostra **Nova** (nunca
  vista), **Pendente** (vista, mas sem planilha) ou **Extraída** (planilha no
  disco). Há contadores acima da tabela, legenda, filtro por situação e o botão
  **Selecionar não extraídos**.
- **Resumo dos itens antes de baixar**: a coluna **Categorias** resume o objeto
  (Informática, Mobiliário, Cozinha etc.). O botão **Ver resumo…** abre uma
  janela com lotes, total de referência e categorias dos itens; se o processo
  ainda não foi extraído, os itens são buscados no site sob demanda.
- **Marcação por linha**: cada licitação tem um checkbox à esquerda. Marque
  várias e use **Extrair marcados** ou **Retirar marcados**. Retirar remove a
  licitação da lista de forma persistente e, se ela já tiver planilha, move a
  pasta do processo para a Lixeira. O filtro **Descartadas** permite reativar.
- **Resumo antes de baixar**: o botão **Ver resumo…** abre os lotes com os
  **itens detalhados** (descrição, unidade, quantidade e valor unitário), o
  **fim do recebimento de propostas**, as categorias e o total de referência.
  Dá para **baixar a planilha**, **descartar a licitação** da lista (com filtro
  **Descartadas** para reativar) ou **abrir no site**. A coluna Categorias
  resume o objeto, e o filtro de situação mostra só novas, pendentes,
  extraídas ou descartadas.
- **Controle do disco**: a aba **Planilhas geradas** lista as planilhas já
  existentes na pasta ao abrir o app e permite **Remover planilha** (move a
  pasta do processo para a Lixeira). O botão **Limpar antigas (15 dias)**
  continua disponível.
- **Sem pastas repetidas**: ao extrair de novo, o programa reaproveita a pasta
  do mesmo processo (promotor + número), mesmo que a data da disputa tenha
  mudado. Dentro da mesma busca, um processo já extraído não é extraído outra
  vez.
- **Instalador limpa a versão anterior**: antes de copiar os arquivos novos,
  remove a instalação antiga em `%LOCALAPPDATA%\Programs\BLL Compras`. As
  planilhas em `Documentos\BLL Compras` são preservadas.
- **Anel de atividade**: a barra de progresso foi removida. Um anel gira
  enquanto o app trabalha, preenche quando há progresso e vira check/xis no
  fim, com cronômetro e status no cabeçalho.
- **Fim das propostas no painel**: a busca agora mostra a coluna
  **Fim propostas**. A data vem do `ProcessInformation` e é carregada em
  segundo plano (4 consultas por vez), com cache no `bll_historico.json` para
  as próximas buscas. Enquanto carrega aparece `…`; se o site não informar,
  fica `—`.
- **Indicador de carregamento**: o rodapé mostra o anel e o tempo decorrido
  enquanto a busca ou a extração ainda não informou o progresso real.
- **Limpeza de processos antigos**: na aba **Planilhas geradas**, o botão
  **Limpar antigas (15 dias)** move para a Lixeira as pastas cujo
  `FIM REC. PROPOSTA` passou de 15 dias. Sem `processo.json`, usa a data no fim
  do nome da pasta; pastas sem data são ignoradas. Sempre pede confirmação e
  mostra o que será removido.
- **Seleção mais clara**: **Extrair selecionados** e **Gerar documentos…** só
  ficam ativos quando há uma linha selecionada.
- **Atalhos**: `F5` busca editais; `Esc` interrompe a execução em andamento.

## O que o programa gera

Um arquivo `Licitacao_<PROMOTOR>_<Nº EDITAL>_<data>.xlsx` com três abas.

Ele fica guardado em uma **pasta própria de cada processo**, dentro da pasta de
saída (por padrão, `saida` ao lado do programa):

```
saida/
└── MUNICIPIO DE BARROQUINHA - 2024090901PE - 2024-09-09/
    └── Licitacao_MUNICIPIO DE BARROQUINHA_2024090901PE_20240909.xlsx
```

O nome da pasta usa o promotor, o número do processo (edital) e a data da
disputa (`INICIO DISPUTA`). Se o site não informar a data da disputa, o programa
usa o fim do recebimento de propostas e, em último caso, a data da extração.

Ao rodar o programa pelo código, a pasta-base é `saida/` ao lado do código. Na
versão instalada pelo `.exe`, a pasta-base é **`Documentos\BLL Compras`** (mais
fácil de achar e preservada ao desinstalar). A pasta pode ser trocada na
interface.

| Aba | Conteúdo |
| --- | --- |
| **Licitação** | Cabeçalho e dados gerais do processo + itens no formato da planilha-modelo (`LOTE`, `ITEM`, `DESCRIÇÃO`, `UND`, `QTD`, `MARCA`, `VALOR`, `TOTAL`) com lote mesclado e total geral. |
| **Itens (dados)** | Tabela plana, uma linha por item, pronta para filtro e tabela dinâmica. |
| **Lotes** | Resumo de cada lote: título, tipo, valor de referência, exclusividade ME/EPP, local de entrega, garantia, melhor oferta etc. |

Na aba **Licitação**:

- A coluna `MARCA` fica vazia para preenchimento manual.
- A `DESCRIÇÃO` do item tem o texto quebrado em várias linhas e a altura da
  linha é ajustada, para o texto completo ficar legível.
- `VALOR` recebe o valor de referência do site.
- `TOTAL` é uma fórmula (`=G*E`), então continua funcionando se o valor for alterado.
- A última linha tem `VALOR TOTAL:` com `=SUM(...)`.

## Estrutura da pasta

```
bll-compras-scraper/
├── interface.bat              # abre a interface gráfica (duplo clique)
├── interface.py               # programa da interface gráfica
├── scrape.py                  # programa principal (linha de comando)
├── executar.bat               # atalho de linha de comando para Windows
├── requirements.txt
├── bll_scraper/
│   ├── models.py              # Processo, Lote, Item
│   ├── parsing.py             # leitura do HTML, números BR, datas, tabelas
│   ├── scraper.py             # Selenium: abrir página, clicar em lotes/itens
│   ├── execucao.py            # fluxo de extração usado pela CLI e pela interface
│   ├── nomes.py               # nomes de pastas/arquivos e pasta de saída
│   ├── limpeza.py             # processos antigos e envio para a Lixeira
│   ├── atividade.py           # anel de atividade e cronômetro
│   ├── classificacao.py       # categorias do objeto/itens
│   ├── resumo.py              # resumo de lotes e categorias
│   ├── temas.py               # paletas Híbrido, Light e Glass
│   ├── widgets.py             # cartões e botões arredondados
│   ├── excel.py               # geração da planilha
│   ├── gui.py                 # janela em Tkinter
│   └── __init__.py
├── tests/
│   ├── test_parsing.py
│   ├── test_excel.py
│   ├── test_execucao.py
│   ├── test_nomes.py
│   ├── test_empacotamento.py
│   ├── test_limpeza.py
│   ├── test_atividade.py
│   ├── test_classificacao.py
│   ├── test_resumo.py
│   └── ... (demais testes)
├── recursos/
│   ├── bll.ico                # ícone do programa/instalador
│   ├── bll.png
│   └── versao_info.txt        # versão do executável (Windows)
├── bll_scraper.spec           # receita do PyInstaller
├── instalador.iss             # script do Inno Setup
├── gerar_instalador.bat       # gera .exe + instalador
└── saida/                     # criada automaticamente
```

## Gerar o instalador

Pré-requisitos: Python 3.10+ e
[Inno Setup 6](https://jrsoftware.org/isinfo.php) (instale com
`winget install JRSoftware.InnoSetup`).

```bat
setup.bat
gerar_instalador.bat
```

O script usa o Python do `.venv`, instala o PyInstaller dentro dele (sem mexer
no Python global), gera `dist\BLL Compras\BLL Compras.exe`, testa o executável e
compila o instalador em
`dist\Instalador BLL Compras 2.8.1.exe`.

O executável é **onedir** (pasta com `BLL Compras.exe` e `_internal`), o que
inicia mais rápido que um `.exe` único e facilita o instalador. O `selenium-manager`
vai junto, então não é preciso baixar o ChromeDriver à parte.

O script também grava `dist\Instalador BLL Compras <versão>.exe.sha256`, com o
SHA-256 usado nas Releases. O autoteste do executável verifica inclusive os
módulos do Selenium carregados sob demanda — se o PyInstaller deixar algum de
fora, o build falha antes de gerar o instalador.

Observações:

- O executável não é assinado digitalmente; o Windows pode exibir o aviso do
  SmartScreen ("Mais informações" → "Executar assim mesmo") na primeira vez.
- Ao publicar uma nova versão, ajuste `MeuAppVersao` em `instalador.iss`,
  `VERSAO` em `bll_scraper/gui.py`, `__version__` em `bll_scraper/__init__.py`
  e `recursos/versao_info.txt`.

## Instalação

### Instalador pronto (GitHub Releases)

Os instaladores publicados ficam na página de
[Releases](https://github.com/swmeme/bll-compras-scraper/releases). Baixe o
`Instalador BLL Compras <versão>.exe` mais recente e siga os passos da seção
abaixo.

### Programa instalável (`.exe`) — recomendado para uso normal

1. Rode **`Instalador BLL Compras 2.8.1.exe`**.
2. O programa é instalado em `%LOCALAPPDATA%\Programs\BLL Compras` (não pede
   senha de administrador) e cria atalhos na área de trabalho e no menu Iniciar.
3. Abra pelo atalho **BLL Compras**.
4. Para remover: Configurações → Aplicativos → BLL Compras → Desinstalar
   (as planilhas em `Documentos\BLL Compras` são mantidas).

O instalador também pode ser gerado a partir do código — veja
[Gerar o instalador](#gerar-o-instalador) no final.

### Rodando pelo código (desenvolvedor)

Requisitos: Git, Python 3.10+ e Google Chrome instalado.

```bat
git clone https://github.com/swmeme/bll-compras-scraper.git
cd bll-compras-scraper
setup.bat
```

O `setup.bat` cria o ambiente virtual `.venv`, instala as dependências do
`requirements.txt` e mostra as versões instaladas. Pode ser rodado de novo sem
problema: ele reaproveita o `.venv` que já existe.

Depois disso, use `interface.bat` (interface gráfica) ou `executar.bat` (linha
de comando) — os dois usam o Python do `.venv` automaticamente, sem precisar
ativar nada. Para rodar os testes:

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

O Selenium atual baixa e gerencia o ChromeDriver sozinho. Não é mais necessário
usar `webdriver_manager`.

### Gerar proposta e declarações

Depois de extrair a licitação (a planilha aparece na aba **Planilhas geradas**):

1. Selecione a planilha do processo e clique em **Gerar documentos…**.
2. Marque os lotes que a empresa vai disputar (Ctrl/Shift ou **Selecionar todos**).
3. Dê duplo clique em cada item para informar a **marca** e o **valor unitário**.
4. Confira o total e clique em **Gerar proposta e declarações**.

São criados, na pasta do processo, `Proposta_<município>_<edital>_<data>.docx` e
`Declaracoes_....docx`, a partir dos modelos em `recursos/modelos/` (cabeçalho,
rodapé e estilos preservados). Só os lotes marcados entram na proposta; o valor
total e o extenso são calculados automaticamente.

Os dados fixos da empresa (razão social, CNPJ, endereço, dados bancários e
representante legal) ficam na aba **Empresa** e são salvos em
`%APPDATA%\BLLCompras\empresa.json`. O número do edital e o do processo
administrativo são preenchidos separadamente; quando o site informa só um
deles, o outro usa o mesmo valor.

## Como usar

### Interface gráfica (recomendado para o dia a dia)

Dê dois cliques em **`interface.bat`** (ou rode `python interface.py`).

Na janela:

1. Escolha a **atividade** e o **estado** (ou deixe "Todas as atividades"/"Todos
   os estados") e clique em **Buscar editais**. A aba **Buscar editais** lista
   as licitações disponíveis em https://bll.org.br/editais/.
2. Selecione um ou mais editais (Ctrl/Shift ou **Selecionar todos**) e clique
   em **Extrair selecionados**. Também é possível colar links manualmente na
   aba **Links manuais** e clicar em **Extrair links colados**.
3. Confira a pasta de saída — cada processo ganha a sua própria subpasta.

Em cada nova busca, os processos que já apareceram antes ficam **em vermelho** e
um aviso no topo mostra quantas licitações são novas (com o botão **Selecionar
novas**). O histórico fica no arquivo `bll_historico.json` dentro da pasta de
saída. Se um processo for extraído de novo, a planilha antiga é substituída —
não ficam cópias repetidas.

A janela mostra o andamento, o log da extração e a lista das planilhas geradas
(duplo clique abre o arquivo; na lista de editais, duplo clique abre a página do
processo no navegador). A planilha **não abre sozinha** ao terminar. O Chrome
roda **em segundo plano**, sem janela; se o site pedir verificação, desmarque
"Executar em segundo plano" na aba de opções. As opções, a última pasta e a
última atividade/estado usados ficam salvos para a próxima vez. A interface usa
Tkinter, que já vem com o Python — não há dependência extra para instalar.

### Modo interativo

```bat
python scrape.py
```

O programa pede o link da licitação:

```
Insira o link da licitação BLL: https://bllcompras.com/Process/ProcessView?param1=...
```

### Passando o link direto

```bat
python scrape.py "https://bllcompras.com/Process/ProcessView?param1=..."
```

### Mais de um processo

```bat
python scrape.py "URL1" "URL2" --output-dir saida
```

Ou crie um `links.txt` com uma URL por linha (linhas com `#` são ignoradas):

```bat
python scrape.py --urls-file links.txt
```

### Buscando os editais do site

```bat
:: busca + extrai (uma planilha por processo)
python scrape.py --buscar --atividade "MOBILIÁRIO EM GERAL" --estado CE --extrair

:: só lista as URLs encontradas (uma por linha) em links.txt
python scrape.py --buscar --estado CE > links.txt

:: todas as atividades e todos os estados (pode levar vários minutos)
python scrape.py --buscar --extrair

:: mostra os nomes/ids aceitos em --atividade e --estado
python scrape.py --listar-opcoes
```

Sem `--atividade`/`--estado` a busca percorre todas as combinações — o site não
tem uma opção "todos", então o programa consulta cada par atividade × estado e
junta os resultados, sem repetir processos. Os logs vão para o `stderr`, por
isso a saída padrão (`stdout`) fica só com as URLs quando não se usa
`--extrair`.

### Opções

| Opção | Para que serve |
| --- | --- |
| `--output-dir PASTA` | Pasta-base de saída (padrão: `saida` ao lado do programa). Cada processo cria uma subpasta dentro dela. |
| `--mostrar-navegador` | Mostra a janela do Chrome (use só se o site pedir verificação). |
| `--timeout SEGUNDOS` | Tempo máximo por etapa (padrão: 45). |
| `--debug` | Salva os HTMLs recebidos em `saida/debug/` e mostra logs detalhados. |
| `--buscar` | Pesquisa os editais no site em vez de usar os links informados. |
| `--atividade NOME_OU_ID` | Atividade da busca (id ou nome). Sem ela, todas as atividades. |
| `--estado UF_OU_ID` | Estado da busca (sigla ou id). Sem ele, todos os estados. |
| `--extrair` | Com `--buscar`, extrai as planilhas dos editais encontrados. |
| `--listar-opcoes` | Lista as atividades e estados aceitos na busca. |

Também é possível dar duplo clique em `executar.bat` e colar o link.

## Como funciona

A **busca de editais** repete o que o formulário de https://bll.org.br/editais/
faz: abre `Process/ProcessSearchActivity`, resolve o reCAPTCHA invisível com o
`ExecuteCaptcha` da própria página e consulta `GetProcessByActivity` para cada
par atividade × estado. As linhas são lidas com BeautifulSoup, os processos
repetidos são removidos (promotor + número — o `param1` do link muda a cada
consulta) e o resultado é ordenado pela data da disputa.

Para extrair cada processo, o programa tenta primeiro os endpoints do próprio
site por HTTP (`ProcessInformation`, `ProcessBatches` e `ProcessBatchItems`),
com os lotes consultados em paralelo — é o caminho rápido. Se o site exigir
verificação (reCAPTCHA) ou mudar algo, cai automaticamente para o Chrome:

1. Abre a página do processo no Chrome em **segundo plano** (headless), via
   Selenium — nenhuma janela do navegador aparece.
2. Lê as informações gerais pelos **ids estáveis** do formulário
   (`Organization`, `Number`, `AdmNumber`, `Status`, `ProposalAnalysisStart`,
   `DisputeStart`, `DisputeKind`, `ClosingKind`, `ProductOrService`,
   `OrgPhone`, `OrgEmail`). Se um id mudar, tenta localizar pela `<label>`.
3. Clica no botão **Lotes**.
4. Para cada linha de `#batchListRows`, clica no lote e espera o campo
   `#ProcessBatchItems #Number` assumir o número esperado.
5. Lê o painel do lote com BeautifulSoup e identifica a tabela de itens pelos
   **cabeçalhos** (`Nº`, `Especificação`, `Unidade`, `Quant.`, `Val. Ref.`),
   não pela posição fixa das colunas.
6. Converte quantidade/valor no formato brasileiro para número de verdade,
   grava as fórmulas e salva o Excel.

## Problemas da versão antiga que foram corrigidos

- Arquivos duplicados/corrompidos (`bll-scraper-hybrid (2).py` tinha trechos
  colados fora de contexto e métodos repetidos). Agora há uma única
  implementação.
- **UND e QTD estavam trocados**: a tabela do site é
  `Nº | Especificação | Unidade | Quant. | Val. Ref.`, mas o código antigo
  lia a coluna 2 como quantidade. Isso aparece nas planilhas antigas com
  `UND = "2,00"` e `QTD = "UND"`.
- Valores gravados como texto (`"1.640,16"`) faziam as fórmulas darem
  `#VALUE!`. Agora são números com formato de moeda/quantidade.
- XPaths absolutos e limites fixos (30 lotes) foram substituídos por seletores
  por id/classe e leitura do cabeçalho.
- O `time.sleep()` fixo foi trocado por esperas explícitas (mais rápido e mais
  confiável).
- O programa substitui a planilha do processo em vez de criar `_2`, `_3`…
- Log em arquivo com UTF-8 (antes os acentos viravam `�`).
- URL validada de forma mais clara; erros por processo não derrubam os demais.

## Testes

Os testes não abrem navegador e não acessam o site:

```bat
python -m unittest discover -s tests -v
```

### Validação feita com processos reais

- **MUNICIPIO DE JUAZEIRO DO NORTE — edital 2026.10.26.1**: 2 lotes, 9 itens,
  total de referência R$ 1.733.300,00.
- **MUNICIPIO DE BARROQUINHA — edital 2024090901PE** (processo mais antigo,
  homologado): 12 lotes, 62 itens. Nas 25 linhas que também existem na
  planilha-modelo do usuário, unidade, quantidade e numeração do item
  coincidem; os valores unitários do lote 1 diferem porque o modelo foi
  preenchido manualmente com outros valores.

## Limitações e dicas

- A BLL usa uma verificação anti-robô (reCAPTCHA invisível). Por padrão o Chrome
  roda em segundo plano; se a página não carregar os lotes, use
  `--mostrar-navegador` (ou desmarque "Executar em segundo plano" na interface),
  aumente `--timeout` e confirme que o link ainda está válido.
- A busca em **todas as atividades e todos os estados** consulta 253 × 27
  combinações e pode levar alguns minutos; escolher uma atividade ou um estado
  deixa a busca quase instantânea. A lista é um retrato do momento — editais
  novos só aparecem em uma nova busca.
- Links com `param1=...` podem expirar; se o site abrir em branco ou der erro,
  pegue um link novo (na busca, os links são gerados na hora e já vêm válidos).
- O histórico de buscas (`bll_historico.json`) fica dentro da pasta de saída. Se
  você trocar de pasta, a nova pasta começa sem histórico e todos os processos
  aparecem como novos na primeira busca.
- Se a planilha estiver aberta no Excel, a substituição falha com um aviso:
  feche o arquivo e extraia de novo.
- O site pode mudar os ids/cabeçalhos. Com `--debug`, os HTMLs ficam salvos em
  `saida/debug/` para ajustar o `parsing.py` com facilidade.
- A planilha é gerada mesmo quando um lote falha; o log indica o que ficou de
  fora.
