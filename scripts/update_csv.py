#!/usr/bin/env python3
"""Mescla um JSON da LME (tabela diária ou série histórica) no CSV de preços oficiais.

Uso:
    python scripts/update_csv.py <arquivo.json> [<outro.json> ...]
    python scripts/update_csv.py --stdin < arquivo.json

Formatos aceitos (os dois que o site da LME devolve):
  1) "day-delayed"  -> {"Rows":[{"RowTitle":"Aluminium","Values":[...]}], "GroupedColumnTitles":[...], "DateOfData": ...}
     É o JSON da tabela em /market-data/reports-and-data/lme-official-prices (um dia, todos os metais).
  2) "chart-data"   -> {"Labels":["dd/mm/yyyy",...], "Datasets":[{"RowTitle":"Cash","Label":"Bid","Data":[...]}]}
     É o JSON do gráfico "Official Prices graph" da página de cada metal (vários dias, um metal).
     Como o JSON não traz o nome do metal, passe-o no nome do arquivo (ex.: Aluminium_2026-12.json)
     ou com --metal "Aluminium".

Resultado: data/lme_official_prices.csv (date, metal, tenor, side, price_usd_t), sem duplicatas, ordenado.
"""
import csv
import json
import sys
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "data" / "lme_official_prices.csv"
METALS = ["Aluminium Alloy", "Aluminium", "Copper", "Zinc", "Nickel", "Lead", "Tin", "Cobalt", "NASAAC"]

TENOR_ALIASES = {"3 month": "3-month", "15 month": "15-month", "3-month": "3-month", "15-month": "15-month", "Cash": "Cash"}


def norm_tenor(t: str) -> str:
    t = t.strip()
    if t in TENOR_ALIASES:
        return TENOR_ALIASES[t]
    # "Dec 27" / "Dec-27" -> "Dec-27"
    parts = t.replace("-", " ").split()
    if len(parts) == 2 and parts[0][:3].lower() == "dec":
        return f"Dec-{parts[1][-2:]}"
    return t


def norm_side(s: str) -> str:
    s = s.strip().lower()
    return "Bid" if s == "bid" else "Offer" if s in ("ask", "offer") else s.title()


def to_float(v):
    try:
        f = float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None  # a LME devolve 0.00 fora da janela de 5 anos


def parse_day_delayed(j):
    date = j["DateOfData"][:10]
    # colunas: [""] + [Cash Bid, Cash Ask, 3 month Bid, 3 month Ask, ...]
    cols = []
    for g in j.get("GroupedColumnTitles", []):
        if not g.get("GroupedTitle"):
            continue
        for c in g.get("ColumnTitles", []):
            cols.append((norm_tenor(g["GroupedTitle"]), norm_side(c)))
    out = []
    for row in j.get("Rows", []):
        metal = row["RowTitle"].strip()
        rdate = (row.get("BusinessDateTime") or date)[:10]
        for (tenor, side), v in zip(cols, row.get("Values", [])):
            f = to_float(v)
            if f is not None:
                out.append((rdate, metal, tenor, side, f))
    return out


def parse_chart_data(j, metal):
    if not metal:
        raise SystemExit("JSON de gráfico não traz o metal: use --metal ou nomeie o arquivo como <Metal>_*.json")
    labels = [dt.datetime.strptime(l, "%d/%m/%Y").date().isoformat() for l in j["Labels"]]
    out = []
    for ds in j.get("Datasets", []):
        tenor, side = norm_tenor(ds["RowTitle"]), norm_side(ds["Label"])
        for d, v in zip(labels, ds["Data"]):
            f = to_float(v)
            if f is not None:
                out.append((d, metal, tenor, side, f))
    return out


def guess_metal(path: Path, override):
    if override:
        return override
    name = path.stem.lower().replace("_", " ").replace("-", " ")
    for m in METALS:  # "Aluminium Alloy" antes de "Aluminium"
        if m.lower() in name:
            return m
    return None


def load_csv():
    rows = {}
    if CSV_PATH.exists():
        with CSV_PATH.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows[(r["date"], r["metal"], r["tenor"], r["side"])] = float(r["price_usd_t"])
    return rows


def save_csv(rows):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "metal", "tenor", "side", "price_usd_t"])
        for k in sorted(rows):
            w.writerow([*k, f"{rows[k]:.2f}"])


def main(argv):
    metal_override = None
    files = []
    use_stdin = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--metal":
            metal_override = argv[i + 1]; i += 2; continue
        if a == "--stdin":
            use_stdin = True; i += 1; continue
        files.append(Path(a)); i += 1
    if not files and not use_stdin:
        print(__doc__); return 1

    rows = load_csv()
    before = len(rows)
    sources = [(Path("stdin"), json.load(sys.stdin))] if use_stdin else [(p, json.loads(p.read_text(encoding="utf-8"))) for p in files]
    for path, j in sources:
        if "Rows" in j:
            new = parse_day_delayed(j)
        elif "Datasets" in j:
            new = parse_chart_data(j, guess_metal(path, metal_override))
        else:
            print(f"[aviso] formato desconhecido: {path}"); continue
        for d, m, t, s, p in new:
            rows[(d, m, t, s)] = p
        dates = sorted({r[0] for r in new})
        print(f"{path.name}: {len(new)} valores, datas {dates[0] if dates else '-'} a {dates[-1] if dates else '-'}")
    save_csv(rows)
    print(f"CSV: {before} -> {len(rows)} linhas ({len(rows) - before} novas) em {CSV_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
