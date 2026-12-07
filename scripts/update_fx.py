#!/usr/bin/env python3
"""Atualiza as bases de câmbio e juros a partir de APIs públicas (sem chave, sem bloqueio):

  data/ptax.csv   date, ptax_compra, ptax_venda            — PTAX de fechamento (BCB/Olinda)
  data/rates.csv  date, cdi_dia, cdi_aa, selic_meta, sofr, fedfunds_upper
                  CDI diário e anualizado (BCB/SGS 12), Selic meta (SGS 432), SOFR (NY Fed), Fed funds teto (FRED)

Uso:  python scripts/update_fx.py [--since AAAA-MM-DD]
Sem argumentos busca a partir do último dia salvo (ou 2 anos atrás, se a base estiver vazia).
Só usa a biblioteca padrão — roda no GitHub Actions sem instalar nada.
"""
import csv
import json
import sys
import datetime as dt
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PTAX_CSV = ROOT / "data" / "ptax.csv"
RATES_CSV = ROOT / "data" / "rates.csv"
UA = {"User-Agent": "lme-official-prices/1.0 (coleta diária; github.com/rtbarbosa3/lme-official-prices)"}


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def load(path, key="date"):
    rows = {}
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows[r[key]] = r
    return rows


def save(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for k in sorted(rows):
            w.writerow({c: rows[k].get(c, "") for c in fields})


def fetch_ptax(start: dt.date, end: dt.date):
    url = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
           "CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
           f"?@dataInicial='{start:%m-%d-%Y}'&@dataFinalCotacao='{end:%m-%d-%Y}'"
           "&$top=5000&$format=json&$select=cotacaoCompra,cotacaoVenda,dataHoraCotacao")
    out = {}
    for v in json.loads(get(url))["value"]:
        d = v["dataHoraCotacao"][:10]
        out[d] = {"date": d, "ptax_compra": f"{v['cotacaoCompra']:.4f}", "ptax_venda": f"{v['cotacaoVenda']:.4f}"}
    return out


def fetch_sgs(series: int, start: dt.date, end: dt.date):
    url = (f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{series}/dados?formato=json"
           f"&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}")
    out = {}
    for v in json.loads(get(url)):
        d = dt.datetime.strptime(v["data"], "%d/%m/%Y").date().isoformat()
        out[d] = float(v["valor"])
    return out


def fetch_sofr(start: dt.date, end: dt.date):
    url = f"https://markets.newyorkfed.org/api/rates/secured/sofr/search.json?startDate={start}&endDate={end}"
    return {v["effectiveDate"]: float(v["percentRate"]) for v in json.loads(get(url))["refRates"]}


def fetch_fedfunds(start: dt.date):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFEDTARU&cosd={start}"
    out = {}
    for line in get(url).splitlines()[1:]:
        d, v = line.split(",")
        if v not in ("", "."):
            out[d] = float(v)
    return out


def main(argv):
    since = None
    if "--since" in argv:
        since = dt.date.fromisoformat(argv[argv.index("--since") + 1])
    today = dt.date.today()

    # ---- PTAX ----
    ptax = load(PTAX_CSV)
    start = since or (dt.date.fromisoformat(max(ptax)) - dt.timedelta(days=7) if ptax else today - dt.timedelta(days=730))
    new = fetch_ptax(start, today)
    added = len(set(new) - set(ptax))
    ptax.update(new)
    save(PTAX_CSV, ptax, ["date", "ptax_compra", "ptax_venda"])
    last = max(ptax) if ptax else "-"
    print(f"PTAX: {added} dias novos; base com {len(ptax)} dias até {last}")

    # ---- juros ----
    rates = load(RATES_CSV)
    rstart = since or (dt.date.fromisoformat(max(rates)) - dt.timedelta(days=7) if rates else today - dt.timedelta(days=730))
    cdi = fetch_sgs(12, rstart, today)
    selic = fetch_sgs(432, rstart, today)
    sofr = fetch_sofr(rstart, today)
    ff = fetch_fedfunds(rstart)
    days = set(cdi) | set(selic) | set(sofr) | set(ff)
    n0 = len(rates)
    for d in days:
        r = rates.setdefault(d, {"date": d})
        if d in cdi:
            r["cdi_dia"] = f"{cdi[d]:.6f}"
            r["cdi_aa"] = f"{((1 + cdi[d] / 100) ** 252 - 1) * 100:.2f}"
        if d in selic:
            r["selic_meta"] = f"{selic[d]:.2f}"
        if d in sofr:
            r["sofr"] = f"{sofr[d]:.2f}"
        if d in ff:
            r["fedfunds_upper"] = f"{ff[d]:.2f}"
    save(RATES_CSV, rates, ["date", "cdi_dia", "cdi_aa", "selic_meta", "sofr", "fedfunds_upper"])
    print(f"Juros: {len(rates) - n0} dias novos; base com {len(rates)} dias até {max(rates)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
