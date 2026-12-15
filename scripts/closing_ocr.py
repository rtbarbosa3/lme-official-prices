#!/usr/bin/env python3
"""Lê a curva "Forward Curve" (Provisional Closing Prices) de um metal a partir de capturas de tela da prévia do PDF
(e-mail "Automated File Delivery: LME Closing Prices", um PDF por metal: AH = alumínio, CA = cobre, ZS = zinco) e
grava/mescla em data/lme_closing_curve.csv (date, metal, prompt, price_usd_t). Idempotente.

Uso:
  python3 scripts/closing_ocr.py --metal Aluminium --date 2026-12-14 --cash 2831.72 --m3 2693 \
      --hdr "Jan-27=100.32,Feb-27=126.99,Mar-27=141.45" captura_topo.jpg captura_meio.jpg [mais capturas]

  --cash  valor "C" (vermelho, canto superior direito do PDF)
  --m3    valor "3s" (vermelho, acima da tabela)
  --hdr   linhas "Cash - <Mês>" do bloco central do PDF (Cash − Dec, Cash − Jan, …), como <Mon>-<yy>=<diferença>;
          o preço do mês é Cash − diferença. Os demais meses vêm das linhas da tabela esquerda (coluna 2 = prompt,
          coluna 3 = preço), validadas pela coluna 5 (3s − preço) — uma linha só entra se preço + coluna 5 = 3s.
  --through  último prompt exigido (padrão: Dec-<ano do pregão + 3>, ex.: Dec-29 em 2026). Se faltar algum mês
          entre o primeiro e esse, o script avisa e sai com código 2: capture mais uma tela (rolando o PDF) e rode de novo
          com todas as capturas.
Regra do primeiro mês: se a data Cash (pregão + 2 dias úteis) for a 3ª quarta-feira do mês, o prompt desse mês = Cash.
As capturas podem ter qualquer tamanho: o OCR usa a parte esquerda da imagem (tabela), em vários recortes, ampliada 3x e 4x.
"""
import argparse
import csv
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from PIL import Image
import pytesseract

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "lme_closing_curve.csv"
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def third_wednesday(y, m):
    d = date(y, m, 15)
    while d.weekday() != 2:
        d += timedelta(days=1)
    return d


def cash_date(d):
    n = 0
    while n < 2:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return d


def ocr_rows(path, m3):
    full = Image.open(path).convert("RGB")
    W, H = full.size
    txt = ""
    for right, scale in ((0.44, 3), (0.44, 4), (0.47, 3), (0.47, 4), (0.50, 4)):  # vários recortes: a validação filtra o lixo
        im = full.crop((int(W * 0.08), int(H * 0.10), int(W * right), int(H * 0.96)))
        big = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
        px = big.load()
        g = Image.new("L", big.size, 255)
        gp = g.load()
        for yy in range(big.height):
            for xx in range(big.width):
                r, gg, b = px[xx, yy]
                if r < 150 and gg < 150 and b < 150:  # só tinta preta (ignora linhas vermelhas e números roxos)
                    gp[xx, yy] = 0
        txt += pytesseract.image_to_string(g, config="--psm 6") + "\n"
    txt = txt.replace("§", "5")
    rows, bad = {}, []
    for line in txt.splitlines():
        m = re.search(r"\b([A-Z][a-z]{2})\s*[’'`]?\s*(\d\d)\b(.*)$", line)
        if not m or m.group(1) not in MON:
            continue
        mon, yy, rest = m.groups()
        nums = []
        for t in re.findall(r"-?\d+(?:[.,]\d+)?\.?", rest):
            try:
                nums.append(float(t.rstrip(".").replace(",", ".")))
            except ValueError:
                pass
        if not nums:
            continue
        key = f"{mon}-{yy}"
        variants = lambda v: (v, v / 10, v / 100)
        cands = list(variants(abs(nums[0])))
        if len(nums) > 1 and float(nums[1]).is_integer() and 0 <= nums[1] < 100 and float(nums[0]).is_integer():
            cands.append(abs(nums[0]) + nums[1] / 100)  # ponto decimal perdido: "2701 18" = 2701.18
        rest_n = list(nums[1:])
        for i in range(len(nums) - 2):
            a_, b_ = nums[i + 1], nums[i + 2]
            if float(a_).is_integer() and float(b_).is_integer() and 0 <= b_ < 100:
                rest_n.append(abs(a_) + b_ / 100)
        best = None
        for p in cands:
            if not (0.5 * m3 < p < 1.5 * m3):
                continue
            target = abs(m3 - p)
            for n in rest_n:
                for c in variants(n):
                    err = abs(abs(c) - target)
                    if err < 0.03 and (best is None or err < best[0] - 1e-9):
                        best = (err, p)
        if best is None:
            bad.append((key, line.strip()[:60]))
            continue
        if key in rows and abs(rows[key] - best[1]) > 0.01:
            print(f"[aviso] {key}: leituras divergentes {rows[key]} / {best[1]} — mantida a última")
        rows[key] = best[1]
    return rows, bad


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--metal", required=True, choices=["Aluminium", "Copper", "Zinc", "Nickel", "Lead", "Tin"])
    ap.add_argument("--date", required=True, help="data do pregão AAAA-MM-DD")
    ap.add_argument("--cash", type=float, required=True)
    ap.add_argument("--m3", type=float, required=True)
    ap.add_argument("--hdr", default="", help='"Jan-27=100.32,Feb-27=126.99" (Cash − mês)')
    ap.add_argument("--through", default=None)
    ap.add_argument("shots", nargs="+")
    a = ap.parse_args(argv)
    y, m, d = map(int, a.date.split("-"))
    trade = date(y, m, d)
    rows = {"Cash": a.cash, "3M": a.m3}
    for item in filter(None, a.hdr.split(",")):
        k, v = item.split("=")
        k = k.strip()
        rows[k] = round(a.cash - float(v), 2)
    cd = cash_date(trade)
    if cd == third_wednesday(cd.year, cd.month):
        rows.setdefault(f"{MON[cd.month - 1]}-{str(cd.year)[2:]}", a.cash)
    bad_all = []
    for s in a.shots:
        r, bad = ocr_rows(s, a.m3)
        for k, v in r.items():
            if k in rows and k not in ("Cash", "3M") and abs(rows[k] - v) > 0.011:
                print(f"[aviso] {k}: {rows[k]} (cabeçalho/outra captura) vs {v} (OCR) — mantido o primeiro")
            rows.setdefault(k, v)
        bad_all += bad
    # sequência exigida: do primeiro mês presente até --through
    months = sorted((int("20" + k[4:]), MON.index(k[:3]) + 1) for k in rows if re.match(r"^[A-Z][a-z]{2}-\d\d$", k))
    if not months:
        print("nenhum mês lido"); return 2
    through = a.through or f"Dec-{str(trade.year + 3)[2:]}"
    ty, tm = int("20" + through[4:]), MON.index(through[:3]) + 1
    need, yy, mm = [], months[0][0], months[0][1]
    while (yy, mm) <= (ty, tm):
        need.append(f"{MON[mm - 1]}-{str(yy)[2:]}")
        mm += 1
        if mm > 12:
            yy, mm = yy + 1, 1
    missing = [k for k in need if k not in rows]
    keep = ["Cash", "3M"] + need
    out = {k: rows[k] for k in keep if k in rows}
    print(f"{a.metal} {a.date}: {len(out)} prompts (Cash, 3M, {need[0]} … {need[-1]})"
          + (f"; FALTANDO {missing}" if missing else "") + (f"; linhas não validadas: {[b[0] for b in bad_all if b[0] not in rows]}" if bad_all else ""))
    if missing:
        print("capture mais uma tela do PDF (rolando para baixo) e rode de novo com todas as capturas"); return 2
    # mescla no CSV
    existing = []
    if CSV.exists():
        with open(CSV, newline="", encoding="utf-8") as f:
            existing = [r for r in csv.DictReader(f) if not (r["date"] == a.date and r["metal"] == a.metal)]
    new = [dict(date=a.date, metal=a.metal, prompt=k, price_usd_t=f"{v:.2f}") for k, v in out.items()]
    allrows = sorted(existing + new, key=lambda r: (r["date"], r["metal"], 0 if r["prompt"] == "Cash" else 1 if r["prompt"] == "3M" else 2, r["prompt"][4:], MON.index(r["prompt"][:3]) if r["prompt"][:3] in MON else 0))
    CSV.parent.mkdir(exist_ok=True)
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["date", "metal", "prompt", "price_usd_t"])
        w.writeheader(); w.writerows(allrows)
    print(f"CSV: {len(existing)} -> {len(allrows)} linhas em data/lme_closing_curve.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
