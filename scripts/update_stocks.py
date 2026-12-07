#!/usr/bin/env python3
"""Atualiza data/lme_stocks.csv (estoque de fechamento diário por metal, em toneladas).

Duas fontes:
  1) Relatório mensal "Stocks Summary" da LME (xlsx) — histórico oficial:
       python scripts/update_stocks.py --xlsx stocks-november-2026.xlsx [...]
     (arquivo em https://www.lme.com/market-data/reports-and-data/warehouse-and-stocks-reports/stocks-summary)
  2) JSON gerado pelo snippet STOCKS de scripts/lme_browser_snippets.js (5 pregões de look-back da página de cada metal):
       python scripts/update_stocks.py lme_stocks_2026-12-05.json
     O site mostra "Opening Stock" na data D, que é o fechamento de D-2 dias úteis (UK); o snippet já faz esse ajuste
     e também guarda warrants vivos e cancelados (colunas opcionais).

Formato do CSV: date,metal,closing_stock_t[,live_warrants_t,cancelled_warrants_t]  (idempotente; mantém o que já existe).
"""
import csv, json, sys, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "lme_stocks.csv"
CODE = {"AA": "Aluminium Alloy", "AH": "Aluminium", "CA": "Copper", "CO": "Cobalt", "NA": "NASAAC", "NI": "Nickel", "PB": "Lead", "SN": "Tin", "ZS": "Zinc"}
FIELDS = ["date", "metal", "closing_stock_t", "live_warrants_t", "cancelled_warrants_t"]


def load():
    rows = {}
    if CSV.exists():
        for r in csv.DictReader(open(CSV, newline="", encoding="utf-8")):
            rows[(r["date"], r["metal"])] = {k: r.get(k, "") or "" for k in FIELDS}
    return rows


def save(rows):
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader()
        for k in sorted(rows): w.writerow(rows[k])


def from_xlsx(path, rows):
    import openpyxl
    ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    hdr = None; n = 0
    for row in ws.iter_rows(values_only=True):
        vals = list(row)
        if hdr is None:
            if any(v in ("Stock Date", "BusinessDate") for v in vals):
                hdr = {i: v for i, v in enumerate(vals) if v in CODE}
                di = [i for i, v in enumerate(vals) if v in ("Stock Date", "BusinessDate")][0]
            continue
        d = vals[di]
        if not isinstance(d, (dt.datetime, dt.date)): continue
        d = d.date().isoformat() if isinstance(d, dt.datetime) else d.isoformat()
        for i, c in hdr.items():
            v = vals[i]
            if v in (None, ""): continue
            r = rows.setdefault((d, CODE[c]), {"date": d, "metal": CODE[c], "closing_stock_t": "", "live_warrants_t": "", "cancelled_warrants_t": ""})
            r["closing_stock_t"] = str(int(round(float(v)))); n += 1
    return n


def from_json(path, rows):
    data = json.load(open(path, encoding="utf-8")); n = 0
    for rec in data:  # [{metal, date (fechamento), closing_stock_t, live_warrants_t, cancelled_warrants_t}]
        k = (rec["date"], rec["metal"])
        r = rows.setdefault(k, {"date": rec["date"], "metal": rec["metal"], "closing_stock_t": "", "live_warrants_t": "", "cancelled_warrants_t": ""})
        for f in ("closing_stock_t", "live_warrants_t", "cancelled_warrants_t"):
            if rec.get(f) not in (None, ""): r[f] = str(int(round(float(rec[f]))))
        n += 1
    return n


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        print(__doc__); sys.exit(1)
    rows = load(); before = len(rows); n = 0
    xlsx_mode = False
    for a in args:
        if a == "--xlsx": xlsx_mode = True; continue
        n += from_xlsx(a, rows) if (xlsx_mode or a.lower().endswith(".xlsx")) else from_json(a, rows)
    save(rows)
    ds = sorted({k[0] for k in rows})
    print(f"{n} observações lidas; {before} -> {len(rows)} linhas; de {ds[0]} a {ds[-1]}")
