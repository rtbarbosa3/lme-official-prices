#!/usr/bin/env python3
"""Gera o resumo diário curto da LME para WhatsApp a partir dos CSVs em data/.

Uso:
    python3 scripts/resumo_whatsapp.py            # último pregão da base
    python3 scripts/resumo_whatsapp.py 2026-12-11  # pregão específico
    python3 scripts/resumo_whatsapp.py --no-png    # só o texto

Saídas em dist/:
    resumo_whatsapp_<data>.txt   texto pronto para colar no WhatsApp (negrito com *asteriscos*)
    resumo_whatsapp_<data>.png   cartão-imagem (1080 px de largura), renderizado com Playwright/Chromium
    resumo_whatsapp_<data>.html  o HTML do cartão (para ajustes)
    wa_link_<data>.txt           link https://wa.me/?text=... que abre o WhatsApp com o texto pré-preenchido

Fonte dos dados: LME Official Prices (Offer), PTAX venda (BCB), estoques e COTR da própria base.
"""
import csv
import html
import json
import sys
import urllib.parse
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DIST = ROOT / "dist"

METALS = ["Aluminium", "Copper", "Zinc", "Nickel", "Lead", "Tin"]
PT = {"Aluminium": "Alumínio", "Copper": "Cobre", "Zinc": "Zinco", "Nickel": "Níquel", "Lead": "Chumbo", "Tin": "Estanho"}
LOT = {"Aluminium": 25, "Copper": 25, "Zinc": 25, "Nickel": 6, "Lead": 25, "Tin": 5}
WEEKDAY = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def fmt(v, d=0):
    if v is None:
        return "–"
    s = f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def fmts(v, d=0):
    return "–" if v is None else ("+" if v > 0 else "") + fmt(v, d)


def fmtd(s):
    y, m, d = s.split("-")
    return f"{d}/{m}/{y}"


def load_prices():
    db = defaultdict(lambda: defaultdict(dict))  # metal -> date -> tenor -> offer
    with (DATA / "lme_official_prices.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["side"] != "Offer":
                continue
            db[r["metal"]][r["date"]][r["tenor"]] = float(r["price_usd_t"])
    return db


def load_simple(name, key, val):
    out = {}
    p = DATA / name
    if not p.exists():
        return out
    with p.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get(val):
                out[r[key]] = r
    return out


def last_on_or_before(keys, d):
    ks = sorted(k for k in keys if k <= d)
    return ks[-1] if ks else None


def build(target=None):
    db = load_prices()
    dates = sorted(set().union(*[set(db[m].keys()) for m in METALS if m in db]))
    if not dates:
        raise SystemExit("sem preços na base")
    last = target or dates[-1]
    if last not in dates:
        raise SystemExit(f"sem pregão em {last}")
    prev = [d for d in dates if d < last][-1]

    ptax = load_simple("ptax.csv", "date", "ptax_venda")
    pd_ = last_on_or_before(ptax.keys(), last)
    pd_prev = last_on_or_before([k for k in ptax if k < pd_], pd_) if pd_ else None  # PTAX anterior à usada
    fx = float(ptax[pd_]["ptax_venda"]) if pd_ else None
    fx_prev = float(ptax[pd_prev]["ptax_venda"]) if pd_prev else None

    # estoques: data mais recente <= last
    stk = defaultdict(dict)
    p = DATA / "lme_stocks.csv"
    if p.exists():
        with p.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                stk[r["metal"]][r["date"]] = (float(r["closing_stock_t"]), float(r["cancelled_warrants_t"] or 0))

    # COTR: último relatório
    cotr = defaultdict(lambda: defaultdict(dict))
    p = DATA / "lme_cotr.csv"
    if p.exists():
        with p.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                cotr[r["metal"]][r["report_date"]][r["category"]] = (float(r["long_lots"]), float(r["short_lots"]))

    rows = []
    for m in METALS:
        cur, pre = db[m].get(last, {}), db[m].get(prev, {})
        cash, m3 = cur.get("Cash"), cur.get("3-month")
        cash_p, m3_p = pre.get("Cash"), pre.get("3-month")
        if cash is None or m3 is None:
            continue
        spread = m3 - cash
        spread_p = (m3_p - cash_p) if (cash_p is not None and m3_p is not None) else None
        dec = next((t for t in sorted(cur) if t.startswith("Dec-")), None)
        var = (cash / cash_p - 1) * 100 if cash_p else None
        # estoque
        sd = last_on_or_before(stk[m].keys(), last) if m in stk else None
        sprev = [d for d in sorted(stk[m]) if d < sd][-1] if sd and len(stk[m]) > 1 else None
        stock = stk[m][sd][0] if sd else None
        stock_chg = stk[m][sd][0] - stk[m][sprev][0] if sd and sprev else None
        canc = stk[m][sd][1] if sd else None
        # cotr
        cd = sorted(cotr[m]) if m in cotr else []
        fund = None
        fund_chg = None
        if cd:
            L, S = cotr[m][cd[-1]].get("fund", (None, None))
            if L is not None:
                fund = L - S
                if len(cd) > 1 and "fund" in cotr[m][cd[-2]]:
                    L2, S2 = cotr[m][cd[-2]]["fund"]
                    fund_chg = fund - (L2 - S2)
        rows.append(dict(metal=m, name=PT[m], cash=cash, var=var, m3=m3, spread=spread, spread_p=spread_p,
                         dec=dec, decp=cur.get(dec) if dec else None, brl=cash * fx if fx else None,
                         stock=stock, stock_chg=stock_chg, canc=canc, stock_date=sd,
                         fund=fund, fund_chg=fund_chg, cotr_date=cd[-1] if cd else None, lot=LOT[m]))

    y, mo, d = map(int, last.split("-"))
    wd = WEEKDAY[date(y, mo, d).weekday()]
    return dict(last=last, prev=prev, wd=wd, fx=fx, fx_prev=fx_prev, fx_date=pd_, rows=rows)


def regime(s):
    return "backwardation" if s < 0 else "contango" if s > 0 else "curva plana"


def text_message(B):
    L = []
    L.append(f"*LME · Resumo do pregão {fmtd(B['last'])}* ({B['wd']})")
    L.append("_Official Prices, US$/t · Cash e 3 meses · variação contra o pregão anterior_")
    L.append("")
    for r in B["rows"]:
        arrow = "▲" if (r["var"] or 0) > 0.05 else "▼" if (r["var"] or 0) < -0.05 else "▬"
        L.append(f"*{r['name']}* {arrow} Cash {fmt(r['cash'])} ({fmts(r['var'], 1)}%) · 3M {fmt(r['m3'])} · {regime(r['spread'])} {fmts(r['spread'])}"
                 + (f" · {r['dec'].replace('Dec-', 'Dez/')} {fmt(r['decp'])}" if r["dec"] else ""))
    L.append("")
    if B["fx"]:
        fxv = (B["fx"] / B["fx_prev"] - 1) * 100 if B["fx_prev"] else None
        L.append(f"*Dólar PTAX* R$ {fmt(B['fx'], 4)} ({fmts(fxv, 2)}%) · {fmtd(B['fx_date'])}")
        cu = next((r for r in B["rows"] if r["metal"] == "Copper"), None)
        al = next((r for r in B["rows"] if r["metal"] == "Aluminium"), None)
        parts = [f"{r['name'].lower()} R$ {fmt(r['brl'])}/t" for r in (al, cu) if r and r["brl"]]
        if parts:
            L.append("Em reais (Cash × PTAX): " + " · ".join(parts))
    st = [r for r in B["rows"] if r["stock"] is not None]
    if st:
        sd = st[0]["stock_date"]
        L.append("")
        L.append(f"*Estoques LME* ({fmtd(sd)}, t): " + " · ".join(f"{r['name'].lower()} {fmt(r['stock'])} ({fmts(r['stock_chg'])})" for r in st[:3]))
    ct = [r for r in B["rows"] if r["fund"] is not None]
    if ct:
        L.append(f"*COTR fundos* (líquido, lotes, {fmtd(ct[0]['cotr_date'])}): " + " · ".join(f"{r['name'].lower()} {fmts(r['fund'])} ({fmts(r['fund_chg'])})" for r in ct[:3]))
    # destaque automático: maior variação e spread mais apertado
    big = max(B["rows"], key=lambda r: abs(r["var"] or 0))
    bw = [r for r in B["rows"] if r["spread"] < 0]
    L.append("")
    note = f"Destaque: {big['name'].lower()} {fmts(big['var'], 1)}% no Cash."
    if bw:
        t = min(bw, key=lambda r: r["spread"])
        note += f" Backwardation mais forte: {t['name'].lower()} ({fmts(t['spread'])} US$/t Cash-3M)."
    else:
        note += " Todos os metais em contango."
    L.append(note)
    L.append("")
    L.append("Fonte: LME, BCB · Elaboração: StoneX · Painel: https://rtbarbosa3.github.io/lme-official-prices/")
    return "\n".join(L)


def card_html(B):
    rows = ""
    for r in B["rows"]:
        v = r["var"] or 0
        cls = "up" if v > 0.05 else "dn" if v < -0.05 else ""
        sp = r["spread"]
        rows += f"""<tr><td class="m">{r['name']}</td><td>{fmt(r['cash'])}</td><td class="{cls}">{fmts(r['var'],1)}%</td><td>{fmt(r['m3'])}</td>
        <td><span class="pill {'bw' if sp<0 else 'ct' if sp>0 else ''}">{fmts(sp)}</span></td><td>{fmt(r['decp']) if r['decp'] else '–'}</td>
        <td class="muted">{fmt(r['stock']) if r['stock'] else '–'}</td></tr>"""
    fxv = (B["fx"] / B["fx_prev"] - 1) * 100 if B["fx"] and B["fx_prev"] else None
    dec_label = next((r["dec"].replace("Dec-", "Dez/") for r in B["rows"] if r["dec"]), "Dez")
    st_date = next((r["stock_date"] for r in B["rows"] if r["stock_date"]), None)
    ct = [r for r in B["rows"] if r["fund"] is not None]
    cotr_line = ""
    if ct:
        cotr_line = f"<div class='line'><b>COTR · fundos líquidos</b> ({fmtd(ct[0]['cotr_date'])}, lotes): " + " · ".join(f"{r['name'].lower()} <b>{fmts(r['fund'])}</b> ({fmts(r['fund_chg'])})" for r in ct[:3]) + "</div>"
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><style>
    :root{{--navy:#040c17;--navy2:#0b1a33;--blue:#1383f4;--text:#0b1a33;--muted:#5b6678;--border:#dfe4ec;--good:#0a9b3a;--crit:#d62828}}
    body{{margin:0;background:#fff;font:26px/1.35 "Segoe UI",-apple-system,"Helvetica Neue",Arial,sans-serif;color:var(--text);width:1080px}}
    .top{{background:linear-gradient(90deg,var(--navy),#0d2a5c);color:#fff;padding:34px 44px;display:flex;justify-content:space-between;align-items:center}}
    .top h1{{margin:0;font-size:38px;font-weight:800;letter-spacing:-.01em}} .top .d{{font-size:24px;opacity:.85;margin-top:6px}}
    .brand{{font-size:34px;font-weight:800;letter-spacing:.02em}} .brand small{{display:block;font-size:18px;font-weight:400;opacity:.8;letter-spacing:.08em}}
    .body{{padding:28px 44px 34px}}
    table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:27px}}
    th{{text-align:right;color:var(--muted);font-weight:500;font-size:20px;padding:0 10px 10px;border-bottom:2px solid var(--border);text-transform:uppercase;letter-spacing:.04em}}
    td{{text-align:right;padding:13px 10px;border-bottom:1px solid var(--border)}} th:first-child,td:first-child{{text-align:left}} td.m{{font-weight:700}}
    td.up{{color:var(--good)}} td.dn{{color:var(--crit)}} .muted{{color:var(--muted)}}
    .pill{{display:inline-block;padding:3px 12px;border-radius:999px;font-weight:700;font-size:23px}} .pill.bw{{background:#fcebe9;color:var(--crit)}} .pill.ct{{background:#e6f5ea;color:var(--good)}}
    .line{{margin-top:18px;font-size:24px;color:var(--muted)}} .line b{{color:var(--text)}}
    .foot{{margin-top:26px;padding-top:16px;border-top:2px solid var(--border);font-size:20px;color:var(--muted);display:flex;justify-content:space-between}}
    </style></head><body>
    <div class="top"><div><h1>LME · Resumo do pregão</h1><div class="d">{fmtd(B['last'])} ({B['wd']}) · Official Prices, US$/t · contra {fmtd(B['prev'])}</div></div><div class="brand">StoneX<small>METAIS &amp; CÂMBIO</small></div></div>
    <div class="body">
    <table><tr><th>Metal</th><th>Cash</th><th>Var.</th><th>3 meses</th><th>3M − Cash</th><th>{html.escape(dec_label)}</th><th>Estoque (t)</th></tr>{rows}</table>
    <div class="line"><b>Dólar PTAX</b> R$ {fmt(B['fx'],4) if B['fx'] else '–'} ({fmts(fxv,2)}%, {fmtd(B['fx_date']) if B['fx_date'] else '–'}) · em reais: """ + " · ".join(f"{r['name'].lower()} <b>R$ {fmt(r['brl'])}/t</b>" for r in B["rows"][:2] if r["brl"]) + f"""</div>
    {cotr_line}
    <div class="foot"><span>Fonte: LME, BCB{(' · estoques de ' + fmtd(st_date)) if st_date else ''} · Elaboração: StoneX</span><span>rtbarbosa3.github.io/lme-official-prices</span></div>
    </div></body></html>"""


def render_png(html_path: Path, png_path: Path):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[aviso] playwright não instalado: PNG não gerado (pip install playwright && playwright install chromium)")
        return False
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 600}, device_scale_factor=2)
        pg.goto(html_path.resolve().as_uri())
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(png_path), full_page=True)
        b.close()
    return True


def main(argv):
    target = next((a for a in argv if not a.startswith("--")), None)
    B = build(target)
    DIST.mkdir(exist_ok=True)
    d = B["last"]
    txt = text_message(B)
    (DIST / f"resumo_whatsapp_{d}.txt").write_text(txt, encoding="utf-8")
    (DIST / f"wa_link_{d}.txt").write_text("https://wa.me/?text=" + urllib.parse.quote(txt), encoding="utf-8")
    hp = DIST / f"resumo_whatsapp_{d}.html"
    hp.write_text(card_html(B), encoding="utf-8")
    print(txt)
    print()
    if "--no-png" not in argv:
        if render_png(hp, DIST / f"resumo_whatsapp_{d}.png"):
            print(f"PNG: dist/resumo_whatsapp_{d}.png")
    print(f"Texto: dist/resumo_whatsapp_{d}.txt · link: dist/wa_link_{d}.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
