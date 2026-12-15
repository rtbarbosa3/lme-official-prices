# LME Official Prices — base diária e análise da curva

Base histórica dos **LME Official Prices** (Cash, 3M, 15M e vencimentos de dezembro, Bid/Offer, USD/t) para os 9 metais
publicados pela LME, com um painel estático para analisar a curva forward e os spreads entre vencimentos.

```
data/lme_official_prices.csv   base de dados (formato longo, 1 linha por data × metal × vencimento × bid/offer)
index.html                     painel técnico (lê o CSV; publique via GitHub Pages)
resumo.html                    resumo diário: curva do pregão contra o anterior e histórico do spread 3M − Cash (alumínio, cobre, zinco)
simples.html                   "visão simples" para clientes — mesma base, linguagem não técnica
dolar.html                     aba do dólar: PTAX, média M-1, tonelada em reais e curva do dólar (CDI × SOFR)
analises.html                  aba de análises: carry teórico, sazonalidade e episódios, estoques × spread, hedge natural,
                               calculadora "quanto custa esperar" e posicionamento (COTR)
data/ptax.csv, data/rates.csv  PTAX de fechamento; CDI, Selic meta, SOFR e Fed funds — atualizados sozinhos pelo GitHub Actions
data/lme_stocks.csv            estoque de fechamento diário por metal (t) desde dez/2021 — relatório mensal Stocks Summary da LME
data/lme_cotr.csv              Commitments of Traders semanal (6 metais × 4 categorias) desde dez/2021
scripts/update_stocks.py       mescla o relatório mensal (xlsx) ou o JSON do snippet STOCKS em data/lme_stocks.csv
scripts/update_cotr.py         mescla relatórios COTR (xlsx/xls) ou o JSON do snippet COTR em data/lme_cotr.csv
docs/estilo.md                 guia editorial (padrão StoneX) para títulos, comentários e textos automáticos das páginas
assets/                        tema StoneX (brand.css), wordmarks e favicon — aplicado às três páginas
scripts/update_fx.py           coletor de câmbio e juros (APIs públicas do BCB, NY Fed e FRED; só biblioteca padrão)
.github/workflows/fx-daily.yml roda o coletor em dia útil às 18h40 (Brasília) e commita o que mudou
scripts/update_csv.py          mescla um JSON da LME (tabela do dia ou série histórica) no CSV, sem duplicar
scripts/build_standalone.py    gera versões com o CSV embutido em dist/ (abrem sem servidor; servem para e-mail)
scripts/lme_browser_snippets.js snippets para baixar o JSON direto do site da LME (do seu navegador)
```

## 1. Publicar no GitHub (uma vez)

1. Crie um repositório (ex.: `lme-official-prices`) e envie estes arquivos.
2. *Settings → Pages → Source: Deploy from a branch → `main` / root*.
3. O painel fica em `https://<usuario>.github.io/lme-official-prices/` e passa a refletir o CSV a cada push.

## 2. Atualizar diariamente

A LME fixa os Official Prices entre 12:20 e 13:25 de Londres, mas o site público só os mostra no **dia útil seguinte**
(*day-delayed*): o preço do dia D aparece em D+1 (a virada ocorre na madrugada de Londres). Colete em qualquer hora do dia
útil seguinte — toda manhã, por exemplo, pega-se o pregão de ontem.
O site é protegido por Cloudflare contra acesso automatizado, então a coleta parte sempre de um navegador
com sessão real — o seu. Três formas, da mais simples à mais automática:

**a) Bookmarklet (1 clique por dia).** Crie um favorito com o conteúdo de `scripts/lme_browser_snippets.js`
(bloco *DAILY*). Com a página de Official Prices aberta, clique no favorito: ele baixa `lme_official_AAAA-MM-DD.json`.
Depois, na pasta do repositório:

```bash
python scripts/update_csv.py ~/Downloads/lme_official_2026-12-04.json
git add data && git commit -m "LME 2026-12-04" && git push
```

**b) Tarefa agendada do Claude no app desktop.** O Claude abre a página no navegador do app, lê o JSON e roda o
passo acima na pasta clonada do repositório, em dia útil, pela manhã (pega o pregão anterior). Exige o app aberto no horário.

**c) Feed licenciado (Bloomberg / LSEG).** Se a mesa tiver terminal, exporte Cash/3M/Dez para o mesmo formato do CSV
(ver abaixo) e rode `update_csv.py` — o painel não muda. Nesse caso vale incluir os prompts mensais.

> Os dados do site da LME são para uso pessoal/interno; não redistribua a base.

### Câmbio e juros: automático

A aba do dólar não depende do site da LME: PTAX, CDI, Selic, SOFR e Fed funds vêm de APIs públicas sem bloqueio, e o
workflow `fx-daily.yml` roda sozinho em dia útil (18h40 de Brasília), commitando `data/ptax.csv` e `data/rates.csv`.
Para rodar na mão: `python scripts/update_fx.py` (ou `--since 2024-01-01` para refazer o histórico). Em *Actions → Atualizar
câmbio e juros → Run workflow* dá para disparar a qualquer hora.

## 3. Backfill (histórico)

A tabela diária só devolve o último dia, mas o gráfico *Official Prices* da página de cada metal devolve série
histórica (até 5 anos). O bloco *BACKFILL* de `scripts/lme_browser_snippets.js`, colado no console do navegador
em qualquer página da LME, baixa um JSON por metal para o intervalo escolhido. Depois:

```bash
python scripts/update_csv.py ~/Downloads/Aluminium_2026-01-01_2026-08-24.json ~/Downloads/Copper_*.json ...
```

O nome do arquivo precisa começar com o metal (ou use `--metal "Aluminium"`). A base atual começa em **07/12/2021**
(limite da janela de 5 anos do site; dias fora dela vêm como 0,00 e são ignorados).

### Estoques e COTR

- **Estoques** (`data/lme_stocks.csv`): o histórico vem do relatório mensal *Stocks Summary* (um xlsx por mês, em
  `/-/media/files/data/reports-and-data/warehouse-and-stock-reports/stocks-summary/stocks-<mês>-<ano>.xlsx`):
  `python scripts/update_stocks.py --xlsx stocks-november-2026.xlsx`. Dezembro/2025 não está publicado. Para o dia a dia,
  o bloco *STOCKS* de `scripts/lme_browser_snippets.js` lê os 5 pregões de look-back da página de cada metal (inclui
  warrants vivos e cancelados) e gera um JSON: `python scripts/update_stocks.py lme_stocks_<data>.json`. O site mostra
  "Opening Stock" na data D, que corresponde ao fechamento de D−2 dias úteis — o snippet já converte.
- **COTR** (`data/lme_cotr.csv`): um relatório por metal e semana (posições de sexta, publicado na terça), em
  `/market-data/reports-and-data/commitments-of-traders/<metal>`. O bloco *COTR* do mesmo arquivo lê o relatório mais
  recente dos 6 metais e gera um JSON: `python scripts/update_cotr.py lme_cotr_<data>.json`. Também aceita os arquivos
  xlsx/xls baixados do site (`pip install openpyxl xlrd`).

IDs das séries (datasourceId do gráfico *Official Prices graph* de cada metal):

| Metal | datasourceId |
|---|---|
| Aluminium | `dddbc815-1a81-4f35-beed-6a193f4c946a` |
| Copper | `39fabad0-95ca-491b-a733-bcef31818b16` |
| Zinc | `1a1aca59-3032-4ea6-b22b-18b151514b84` |
| Nickel | `0ab0e715-84cd-41d1-8318-a96070917a43` |
| Lead | `9f2cf5c9-855d-4f68-939a-387babebe11f` |
| Tin | `707be4f9-a4f5-4fe3-8f5b-7bd2886f58e7` |
| Cobalt | `b99baa21-8602-430f-a8dd-e99ded8519e5` |
| Aluminium Alloy | `e3f754a5-8e70-4229-9bf1-32d2c99d2751` |
| NASAAC | `99f64f4c-d8d2-46a9-a623-34cf01f8395f` |

Tabela diária (todos os metais, último dia): `/api/trading-data/day-delayed?datasourceId=5ec6a4fc-6bd2-4fb0-b7f5-6ac0f3e68d1d`

## 4. Formato do CSV

```
date,metal,tenor,side,price_usd_t
2026-12-03,Aluminium,Cash,Offer,2910.50
```

- `tenor`: `Cash`, `3-month`, `15-month`, `Dec-27`, `Dec-28`, `Dec-29` (os vencimentos de dezembro mudam a cada ano)
- `side`: `Bid` ou `Offer` (Offer = preço do vendedor; Cash Offer é o LME Official Settlement)
- Nem todo metal tem todos os vencimentos (Tin e Cobalt têm 15M e não têm Dez; Alloy/NASAAC só até Dez-27).

## 5. Identidade visual

As quatro páginas carregam `assets/brand.css` depois do CSS base: cores e fontes da StoneX (navy #040C17, azul #1383F4,
Segoe UI), barra da marca com o wordmark, abas, rodapé institucional com o aviso legal e o logo nos PDFs exportados.
A paleta dos gráficos (azul, dourado, verde-água, índigo) foi validada para contraste e daltonismo. Para trocar cor,
logo ou texto do rodapé, edite só `assets/brand.css` e os arquivos em `assets/` (o rodapé está no HTML de cada página).

## 6. As páginas

**Resumo diário** (`resumo.html`): para alumínio, cobre e zinco, a curva do último pregão sobreposta à do pregão
anterior (Δ por vencimento, tabela e comentário automático: nível, inclinação e posição no histórico), os cartões de
Cash, 3 meses, spread 3M−Cash e dezembro mais próximo, e o mesmo gráfico de histórico do spread 3M−Cash da visão
simples (12 meses, 3 anos ou desde 2021). Abre com uma tabela-resumo dos três metais.

**Visão simples** (`simples.html`): selo do regime (backwardation/contango), frase-resumo, régua de inclinação com
"há 1 mês" e "média 12 m", escada de preços por entrega, diferença 3M−Cash nos últimos 12 meses, o que muda por perfil
(compra agora / pode esperar / tem estoque / contrato indexado) e perguntas rápidas. Cada caixa tem **Exportar PNG**
(baixa a caixa como imagem em alta resolução, com logo, data e fontes — pronta para e-mail ou slide) e **Exportar PDF**
(imprime só aquela caixa; no diálogo escolha "Salvar como PDF"), além de um botão para a página inteira. A impressão usa
margem zero de página para o navegador não acrescentar URL, data e numeração.

**Dólar** (`dolar.html`): PTAX de hoje com variações e régua dos últimos 12 meses; média do mês em formação (o "dólar M-1"
dos contratos) com projeção e tabela de médias mensais; a tonelada em reais (LME × PTAX) com a decomposição da variação
mensal entre metal e câmbio, para todos os metais, e índice de 24 meses; curva do dólar teórica pela paridade de juros
(CDI × SOFR), com o custo de travar por prazo.

**Painel técnico** (`index.html`):

- **Curva forward A vs B**: duas datas sobrepostas, tabela com Δ US$/t, Δ % e o spread de cada vencimento vs Cash.
- **Spreads no tempo**: 3M − Cash, Dez − Cash e Dez − 3M (positivo = contango, negativo = backwardation).
- **Níveis por vencimento** e **variação diária** (Δ de preço e de spread pregão a pregão).
- Base de preço: Offer (padrão), Bid ou Mid. Janela: 30/60/90 pregões ou tudo.

**Análises** (`analises.html`), por metal, com histórico desde dez/2021:

1. **Contango de equilíbrio** — spread 3M−Cash observado contra o carry teórico (juros = SOFR do dia + spread,
   aluguel LME por dia, seguro % a.a.; parâmetros editáveis) e o spread como % do carry cheio.
2. **Sazonalidade e episódios** — mediana e faixa P25–P75 do spread por mês do ano; tabela dos episódios de
   backwardation (≥ 5 pregões) com duração, mínimo e média; percentil do spread de hoje.
3. **Estoques × spread** — estoque LME e spread no tempo, dispersão com reta ajustada e correlação, leitura por quartil.
4. **Hedge natural** — volatilidade móvel (63 pregões) do metal em US$, do dólar e do metal em R$, correlação móvel e
   decomposição da volatilidade em reais.
5. **Calculadora "quanto custa esperar"** — comprar hoje × comprar a prazo × comprar hoje e carregar, em US$ e em R$
   (dólar travado por NDF teórico ou em aberto), para o volume e vencimento escolhidos.
6. **Posicionamento (COTR)** — posição líquida semanal por categoria (fundos, comerciais, bancos/corretoras, outras
   instituições financeiras), percentil histórico dos fundos e último relatório; seletor de janela (3 m a tudo);
   bloco hedge × especulativo (risk reducing por categoria) e indicadores: pressão de hedge, índice de Working,
   produtor × consumidor, hedge × estoque e lead-lag posição × preço.

`exemplo_banding.html` é um **exemplo com dados simulados** de como ficaria uma seção de concentração por prompt
(LME Futures Banding Report, relatório pago); não está na navegação e não usa dados reais.

**Resumo curto para WhatsApp**: `python3 scripts/resumo_whatsapp.py [AAAA-MM-DD]` gera em `dist/` o texto pronto para colar
(`resumo_whatsapp_<data>.txt`, com *negrito* do WhatsApp), um cartão-imagem 1080 px (`resumo_whatsapp_<data>.png`, via Playwright)
e um link `wa.me` com o texto pré-preenchido (`wa_link_<data>.txt`). Cobre preços Cash/3M/Dez, PTAX e preço em reais,
estoques e COTR dos fundos. Com `--closing`, gera o **relatório de fechamento** a partir de `data/lme_closing_curve.csv`
(Provisional Closing Prices da LME, ~17h de Londres, lidos dos PDFs "Forward Curve" recebidos pela mesa; colunas
`date, metal, prompt, price_usd_t`, com os prompts Cash, 3M, Dec-26, Jan-27 … Dec-29), com a curva mês a mês
(3ª quarta-feira de cada mês) e saídas `*_fechamento*`.

Para versões que abrem sem servidor (ou para mandar por e-mail): `python scripts/build_standalone.py` → `dist/lme_curva_standalone.html`, `dist/lme_simples_standalone.html`, `dist/lme_dolar_standalone.html`, `dist/lme_analises_standalone.html` e `dist/lme_resumo_standalone.html`. As caixas do painel técnico e da aba do dólar também têm **Exportar PNG / PDF** (módulo compartilhado `assets/export.js`;
o PNG usa a biblioteca html-to-image via CDN, então precisa de conexão).
