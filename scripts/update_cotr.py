#!/usr/bin/env python3
"""Atualiza data/lme_cotr.csv (Commitments of Traders semanal da LME) a partir dos relatórios xlsx/xls baixados
do site (https://www.lme.com/market-data/reports-and-data/commitments-of-traders/<metal>) ou do JSON gerado pelo
snippet COTR de scripts/lme_browser_snippets.js.

    python scripts/update_cotr.py ~/Downloads/mifid-weekly-cotr-report--ah--01122026.xlsx [...]
    python scripts/update_cotr.py lme_cotr_2026-12-01.json

Formato do CSV (uma linha por relatório × categoria):
  report_date,metal,category,long_lots,short_lots,risk_reducing_long,risk_reducing_short,participants
  category: if = investment firms/credit institutions · fund = investment funds ·
            ofi = other financial institutions · com = commercial undertakings
Requer openpyxl (xlsx) e xlrd (xls antigos): pip install openpyxl xlrd
"""
import csv, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "lme_cotr.csv"
CODE = {"AH": "Aluminium", "CA": "Copper", "ZS": "Zinc", "NI": "Nickel", "PB": "Lead", "SN": "Tin", "AA": "Aluminium Alloy", "NA": "NASAAC", "CO": "Cobalt"}
CATS = ["if", "fund", "ofi", "com"]
FIELDS = ["report_date", "metal", "category", "long_lots", "short_lots", "risk_reducing_long", "risk_reducing_short", "participants"]


def read_sheet(path):
    """Devolve função cell(row1based, col0based) para xlsx ou xls."""
    p = str(path).lower()
    if p.endswith(".xlsx"):
        import openpyxl
        ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
        return lambda r, c: ws.cell(row=r, column=c + 1).value
    import xlrd
    wb = xlrd.open_workbook(path); ws = wb.sheet_by_index(0)
    def cell(r, c):
        try:
            v = ws.cell_value(r - 1, c)
        except IndexError:
            return None
        if r == 3 and c == 0 and isinstance(v, float):
            return xlrd.xldate_as_datetime(v, wb.datemode).date().isoformat()
        return v if v != "" else None
    return cell


def parse_report(path):
    cell = read_sheet(path)
    d = str(cell(3, 0))[:10]; code = cell(6, 0)
    num = lambda v: round(float(v), 2) if isinstance(v, (int, float)) else 0.0
    recs = []
    for i, cat in enumerate(CATS):  # colunas D/E, F/G, H/I, J/K (long/short)
        cl, cs = 3 + 2 * i, 4 + 2 * i
        recs.append({"report_date": d, "metal": CODE.get(code, code), "category": cat,
                     "long_lots": num(cell(12, cl)), "short_lots": num(cell(12, cs)),
                     "risk_reducing_long": num(cell(10, cl)), "risk_reducing_short": num(cell(10, cs)),
                     "participants": int(cell(20, cl)) if isinstance(cell(20, cl), (int, float)) else ""})
    return recs


def load():
    rows = {}
    if CSV.exists():
        for r in csv.DictReader(open(CSV, newline="", encoding="utf-8")):
            rows[(r["report_date"], r["metal"], r["category"])] = r
    return rows


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        print(__doc__); sys.exit(1)
    rows = load(); before = len(rows)
    for a in args:
        recs = json.load(open(a, encoding="utf-8")) if a.lower().endswith(".json") else parse_report(a)
        for r in recs:
            rows[(r["report_date"], r["metal"], r["category"])] = {k: r.get(k, "") for k in FIELDS}
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader()
        for k in sorted(rows, key=lambda k: (k[0], k[1], CATS.index(k[2]) if k[2] in CATS else 9)): w.writerow(rows[k])
    ds = sorted({k[0] for k in rows})
    print(f"{before} -> {len(rows)} linhas; relatórios de {ds[0]} a {ds[-1]}")
