#!/usr/bin/env python3
"""Gera o resumo diário curto da LME para WhatsApp a partir dos CSVs em data/, no formato da página resumo.html.

Uso:
    python3 scripts/resumo_whatsapp.py            # último pregão da base (Official Prices, D+1, 5 vértices na curva)
    python3 scripts/resumo_whatsapp.py 2026-12-11  # pregão específico
    python3 scripts/resumo_whatsapp.py --closing   # relatório de FECHAMENTO: usa data/lme_closing_curve.csv (Provisional Closing
                                                   #   Prices lidos dos PDFs da LME recebidos pela mesa), com a curva mês a mês
                                                   #   (Cash, Dez/26, Jan/27, Fev/27, 3M, 03/27 … 12/29); histórico do spread com Official Prices
    python3 scripts/resumo_whatsapp.py --no-png    # só o texto
    python3 scripts/resumo_whatsapp.py --closing --spreads=A|B|C   # estilo da tabela de spreads mês a mês (padrão A: tabela em linhas)
                                                   #   A curva do fechamento vem de scripts/closing_ocr.py (PDFs do e-mail da LME).

Saídas em dist/:
    resumo_whatsapp_<data>.txt           texto pronto para colar no WhatsApp (negrito com *asteriscos*)
    resumo_whatsapp_<data>.png           relatório completo em imagem (1080 px de largura): visão geral + alumínio, cobre e zinco
    resumo_whatsapp_<data>_1_visao.png   visão geral (tabela do pregão)                 ┐ as mesmas partes em imagens
    resumo_whatsapp_<data>_2_aluminio.png, _3_cobre.png, _4_zinco.png                   ┘ separadas, para enviar como álbum
    resumo_whatsapp_<data>.html          o HTML do relatório (para ajustes)
    wa_link_<data>.txt                   link https://wa.me/?text=... com o texto pré-preenchido

Cada bloco de metal traz: Cash, 3 meses, spread 3M − Cash (regime), Dez; curva forward do pregão contra o anterior com Δ por
vencimento; comentário (nível, inclinação, contra o histórico) e histórico do spread com áreas de contango/backwardation.
Fonte: LME Official Prices (Offer), PTAX venda (BCB), estoques e COTR da própria base. Elaboração: StoneX.
"""
import csv
import html
import re
import sys
import urllib.parse
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DIST = ROOT / "dist"

METALS = ["Aluminium", "Copper", "Zinc"]
OTHERS = ["Nickel", "Lead", "Tin"]
PT = {"Aluminium": "Alumínio", "Copper": "Cobre", "Zinc": "Zinco", "Nickel": "Níquel", "Lead": "Chumbo", "Tin": "Estanho"}
SLUG = {"Aluminium": "aluminio", "Copper": "cobre", "Zinc": "zinco"}
WEEKDAY = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
HIST_N = 250  # pregões no gráfico de histórico do spread (~12 meses)
SPREAD_STYLE = "A"  # tabela de spreads mês a mês no relatório de fechamento: A (tabela), B (cartões), C (horizontal com barras)
N_MSPREADS = 5  # M→M+1 … M+4→M+5

C = dict(navy="#040c17", navy2="#0d2a5c", blue="#1383f4", text="#0b1a33", muted="#5b6678", border="#dfe4ec", grid="#eceff3",
         surf0="#f3f5f8", good="#0a9b3a", crit="#d62828", goodbg="#e6f5ea", critbg="#fcebe9", neutral="#eef1f5")


# ----------------------------------------------------------------------------- formatação
def fmt(v, d=0):
    if v is None:
        return "–"
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmts(v, d=0):
    return "–" if v is None else ("+" if v > 0 else "") + fmt(v, d)


def fmtd(s):
    y, m, d = s.split("-")
    return f"{d}/{m}/{y}"


def dm(s):  # dd/mm
    return fmtd(s)[:5]


MON = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
MES_PT = {1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun", 7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez"}


def _mon(t):
    m = re.match(r"^([A-Z][a-z]{2})-(\d\d)$", t)
    return (2000 + int(m.group(2)), MON[m.group(1)]) if m and m.group(1) in MON else None


def tenor_rank(t, base=(2026, 12)):
    """Ordena os vencimentos no tempo (em meses contados do mês do pregão, `base`): Cash < mensais (3ª quarta);
    3M e 15M caem logo antes do prompt mensal do mês em que vencem (o 3M de dia ≤ 17 vence antes da 3ª quarta)."""
    if t == "Cash":
        return -1
    if t in ("3-month", "3M"):
        return 2.9
    if t == "15-month":
        return 14.9
    ym = _mon(t)
    if ym:
        return (ym[0] - base[0]) * 12 + (ym[1] - base[1])
    return 9999


def tenor_pt(t):
    if t == "Cash":
        return "Cash"
    if t in ("3-month", "3M"):
        return "3 meses"
    if t == "15-month":
        return "15 meses"
    ym = _mon(t)
    return f"{MES_PT[ym[1]]}/{ym[0]}" if ym else t


def tenor_short(t):
    if t == "Cash":
        return "Cash"
    if t in ("3-month", "3M"):
        return "3M"
    if t == "15-month":
        return "15M"
    ym = _mon(t)
    return (f"{MES_PT[ym[1]]}/{str(ym[0])[2:]}" if ym[1] == 12 else f"{ym[1]:02d}/{str(ym[0])[2:]}") if ym else t


def regime_of(v):
    return "bw" if v < 0 else "ct" if v > 0 else "fl"


REGIME_NAME = {"bw": "Backwardation", "ct": "Contango", "fl": "Curva plana"}
REGIME_WORD = {"bw": "backwardation", "ct": "contango", "fl": "curva plana"}


def regime_color(r):
    return C["crit"] if r == "bw" else C["good"] if r == "ct" else C["muted"]


def cls(v):
    return "up" if (v or 0) > 0 else "dn" if (v or 0) < 0 else ""


# ----------------------------------------------------------------------------- dados
def load_prices():
    db = defaultdict(lambda: defaultdict(dict))  # metal -> date -> tenor -> offer
    with (DATA / "lme_official_prices.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["side"] != "Offer":
                continue
            db[r["metal"]][r["date"]][r["tenor"]] = float(r["price_usd_t"])
    return db


def load_rows(name):
    p = DATA / name
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def last_on_or_before(keys, d):
    ks = sorted(k for k in keys if k <= d)
    return ks[-1] if ks else None


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def load_closing():
    """data/lme_closing_curve.csv: date, metal, prompt (Cash, 3M, Dec-26, Jan-27, …), price_usd_t — Provisional Closing Prices."""
    out = defaultdict(lambda: defaultdict(dict))
    for r in load_rows("lme_closing_curve.csv"):
        out[r["metal"]][r["date"]][r["prompt"]] = float(r["price_usd_t"])
    return out


def calc(db, metal, target, closing=None):
    D = db.get(metal)
    if closing is not None:
        CD = closing.get(metal)
        if not CD:
            return None
        cdates = sorted(d for d in CD if d <= target)
        if len(cdates) < 2:
            return None
        last, prev = cdates[-1], cdates[-2]
        cur, pre = dict(CD[last]), dict(CD[prev])
        m3k = "3M"
        dates = sorted(d for d in (D or {}) if d < prev) + [prev, last]
    else:
        if not D:
            return None
        dates = sorted(d for d in D if d <= target)
        if len(dates) < 2:
            return None
        last, prev = dates[-1], dates[-2]
        cur, pre = D[last], D[prev]
        m3k = "3-month"
    base = (int(last[:4]), int(last[5:7]))
    tenors = sorted({*cur, *pre}, key=lambda t: tenor_rank(t, base))
    tenors = [t for t in tenors if cur.get(t) is not None or pre.get(t) is not None]
    cash, m3, cash_p, m3_p = cur.get("Cash"), cur.get(m3k), pre.get("Cash"), pre.get(m3k)
    if None in (cash, m3, cash_p, m3_p):
        return None
    spread, spread_p = m3 - cash, m3_p - cash_p
    dec = next((t for t in tenors if t == "Dec-27"), None) or next((t for t in tenors if t.startswith("Dec-") and t != "Dec-26"), None)
    if closing is not None:
        S = [(d, D[d]["3-month"] - D[d]["Cash"]) for d in dates[:-2] if D and D.get(d, {}).get("3-month") is not None and D[d].get("Cash") is not None]
        S += [(prev, spread_p), (last, spread)]
    else:
        S = [(d, D[d]["3-month"] - D[d]["Cash"]) for d in dates if D[d].get("3-month") is not None and D[d].get("Cash") is not None]
    monthly = [t for t in tenors if _mon(t) and cur.get(t) is not None][:N_MSPREADS + 1]
    mspreads = []
    for a, b_ in zip(monthly, monthly[1:]):
        sc = cur[b_] - cur[a]
        sp = (pre[b_] - pre[a]) if pre.get(a) is not None and pre.get(b_) is not None else None
        mspreads.append(dict(a=a, b=b_, cur=sc, pre=sp, d=(sc - sp) if sp is not None else None))
    vals = [v for _, v in S]
    sorted_v = sorted(vals)
    pctl = sum(1 for v in sorted_v if v <= spread) / len(sorted_v) * 100
    l250 = S[-HIST_N:]
    mn, mx = min(vals), max(vals)
    return dict(metal=metal, name=PT[metal], slug=SLUG.get(metal, metal.lower()), dates=dates, last=last, prev=prev, cur=cur, pre=pre, m3k=m3k,
                tenors=tenors, cash=cash, m3=m3, cash_p=cash_p, m3_p=m3_p, spread=spread, spread_p=spread_p, d_spread=spread - spread_p,
                regime=regime_of(spread), regime_p=regime_of(spread_p), dec=dec, S=S, pctl=pctl, mspreads=mspreads,
                avg250=mean([v for _, v in l250]), bw250=sum(1 for _, v in l250 if v < 0) / len(l250) * 100,
                min_i=vals.index(mn), max_i=vals.index(mx), vals=vals)


def build(target=None, closing=False):
    db = load_prices()
    CLO = load_closing() if closing else None
    if closing:
        all_dates = sorted(set().union(*[set(CLO[m].keys()) for m in METALS if m in CLO]))
        if not all_dates:
            raise SystemExit("sem curvas de fechamento em data/lme_closing_curve.csv")
    else:
        all_dates = sorted(set().union(*[set(db[m].keys()) for m in METALS if m in db]))
    if not all_dates:
        raise SystemExit("sem preços na base")
    last = target or all_dates[-1]
    if last not in all_dates:
        raise SystemExit(f"sem pregão em {last}")
    R = [r for r in (calc(db, m, last, CLO) for m in METALS) if r]
    if not R:
        raise SystemExit("sem dados para alumínio, cobre e zinco")
    prev = max(r["prev"] for r in R)

    ptax = {r["date"]: float(r["ptax_venda"]) for r in load_rows("ptax.csv") if r.get("ptax_venda")}
    pd_ = last_on_or_before(ptax.keys(), last)
    pd_prev = last_on_or_before([k for k in ptax if k < pd_], pd_) if pd_ else None
    fx = ptax.get(pd_) if pd_ else None
    fx_prev = ptax.get(pd_prev) if pd_prev else None

    stk = defaultdict(dict)
    for r in load_rows("lme_stocks.csv"):
        stk[r["metal"]][r["date"]] = float(r["closing_stock_t"])
    cotr = defaultdict(dict)
    for r in load_rows("lme_cotr.csv"):
        if r["category"] == "fund":
            cotr[r["metal"]][r["report_date"]] = float(r["long_lots"]) - float(r["short_lots"])

    for r in R:
        m = r["metal"]
        sd = sorted(d for d in stk[m] if d <= last)
        r["stock"], r["stock_chg"], r["stock_date"] = (stk[m][sd[-1]], (stk[m][sd[-1]] - stk[m][sd[-2]]) if len(sd) > 1 else None, sd[-1]) if sd else (None, None, None)
        cd = sorted(cotr[m])
        r["fund"], r["fund_chg"], r["cotr_date"] = (cotr[m][cd[-1]], (cotr[m][cd[-1]] - cotr[m][cd[-2]]) if len(cd) > 1 else None, cd[-1]) if cd else (None, None, None)
        r["brl"] = r["cash"] * fx if fx else None

    others = []
    if not closing:
        for m in OTHERS:
            o = calc(db, m, last)
            if o:
                others.append(o)

    y, mo, d = map(int, last.split("-"))
    return dict(last=last, prev=prev, wd=WEEKDAY[date(y, mo, d).weekday()], fx=fx, fx_prev=fx_prev, fx_date=pd_, R=R, others=others,
                first=min(r["S"][0][0] for r in R), closing=closing)


# ----------------------------------------------------------------------------- textos (iguais aos da página)
def slope_text(r):
    spread, spread_p, d_spread, regime, regime_p = r["spread"], r["spread_p"], r["d_spread"], r["regime"], r["regime_p"]
    wider = abs(spread) > abs(spread_p)
    adj = ("mais aberta" if wider else "mais estreita") if regime == "bw" else ("mais aberto" if wider else "mais estreito")
    flipped = regime != regime_p and regime != "fl" and regime_p != "fl"
    if regime == "fl":
        return f"curva plana entre Cash e 3 meses (spread de 0 US$/t, contra {fmts(spread_p)} no pregão anterior)", adj, wider
    if flipped:
        return f"spread 3M − Cash de {fmts(spread)} US$/t: mudança de regime, de {REGIME_WORD[regime_p]} de {fmt(abs(spread_p))} US$/t para {REGIME_WORD[regime]}", adj, wider
    if d_spread == 0:
        return f"spread 3M − Cash de {fmts(spread)} US$/t: {REGIME_WORD[regime]} {'inalterada' if regime == 'bw' else 'inalterado'} no dia", adj, wider
    return f"spread 3M − Cash de {fmts(spread)} US$/t: {REGIME_WORD[regime]} {fmt(abs(d_spread))} US$/t {adj} que no pregão anterior", adj, wider


def comment(r, rich=True):
    """Parágrafos Nível / Inclinação / Contra o histórico, como na página (rich=True devolve HTML)."""
    cur, pre, tenors = r["cur"], r["pre"], r["tenors"]
    cash, m3, cash_p, m3_p = r["cash"], r["m3"], r["cash_p"], r["m3_p"]
    spread, spread_p, d_spread, regime, regime_p, dec = r["spread"], r["spread_p"], r["d_spread"], r["regime"], r["regime_p"], r["dec"]
    dC, dM = cash - cash_p, m3 - m3_p
    deltas = [(t, cur[t] - pre[t]) for t in tenors if cur.get(t) is not None and pre.get(t) is not None]
    up, dn = sum(1 for _, d in deltas if d > 0), sum(1 for _, d in deltas if d < 0)
    dmin, dmax = min(deltas, key=lambda x: x[1]), max(deltas, key=lambda x: x[1])
    verb = lambda v: "subiu" if v > 0 else "caiu" if v < 0 else "ficou estável"
    if dn == 0 and up > 0:
        shape = f"Deslocamento para cima em toda a curva: de {fmts(dmin[1])} ({tenor_short(dmin[0])}) a {fmts(dmax[1])} US$/t ({tenor_short(dmax[0])})."
    elif up == 0 and dn > 0:
        shape = f"Deslocamento para baixo em toda a curva: de {fmts(dmin[1])} ({tenor_short(dmin[0])}) a {fmts(dmax[1])} US$/t ({tenor_short(dmax[0])})."
    elif up == 0 and dn == 0:
        shape = "Curva inalterada em todos os vencimentos."
    else:
        shape = f"Movimento desigual entre vencimentos: {fmts(dmin[1])} US$/t no {tenor_short(dmin[0])} e {fmts(dmax[1])} no {tenor_short(dmax[0])}."
    B = (lambda s: f"<b>{s}</b>") if rich else (lambda s: f"*{s}*")
    word = (lambda v: f"<b class='{'bw' if v < 0 else 'ct'}'>{'backwardation' if v < 0 else 'contango'}</b>" if v else "curva plana") if rich else (lambda v: "backwardation" if v < 0 else "contango" if v > 0 else "curva plana")
    p_nivel = f"{B('Nível.')} Cash {verb(dC)}{f' {fmt(abs(dC))} US$/t ({fmts(dC / cash_p * 100, 1)}%)' if dC else ''} e o 3 meses {verb(dM)}{f' {fmt(abs(dM))} US$/t ({fmts(dM / m3_p * 100, 1)}%)' if dM else ''} entre {fmtd(r['prev'])} e {fmtd(r['last'])}. {shape}"
    _, adj, wider = slope_text(r)
    if regime != regime_p and regime_p != "fl" and regime != "fl":
        p_incl = f"{B('Mudança de regime.')} O spread 3M − Cash passou de {fmts(spread_p)} para {fmts(spread)} US$/t: a curva saiu de {word(spread_p)} de {fmt(abs(spread_p))} US$/t para {word(spread)} de {fmt(abs(spread))} US$/t."
    elif d_spread == 0:
        p_incl = f"{B('Inclinação.')} Spread 3M − Cash inalterado em {fmts(spread)} US$/t ({word(spread)})."
    else:
        tail = (" (prêmio maior do Cash sobre o 3 meses)" if wider else " (prêmio menor do Cash sobre o 3 meses)") if regime == "bw" else \
               (" (custo de carrego maior embutido no 3 meses)" if wider else " (custo de carrego menor embutido no 3 meses)") if regime == "ct" else ""
        p_incl = f"{B('Inclinação.')} Spread 3M − Cash de {fmts(spread)} US$/t, contra {fmts(spread_p)} no pregão anterior: {word(spread)} {fmt(abs(d_spread))} US$/t {adj}{tail}."
    if dec and cur.get(dec) is not None and pre.get(dec) is not None:
        p_incl += f" Spread {tenor_short(dec)} − Cash de {fmts(cur[dec] - cash)} US$/t ({fmts((cur[dec] - cash) - (pre[dec] - cash_p))} no dia)."
    S = r["S"]
    p_hist = (f"{B('Contra o histórico.')} Spread atual no percentil {fmt(r['pctl'])} da base desde {fmtd(S[0][0])}"
              + (f" (mais inclinado para {REGIME_WORD[regime]} que {fmt(100 - r['pctl'] if regime == 'bw' else r['pctl'])}% dos pregões)" if regime != "fl" else "")
              + f"; média de 12 meses de {fmts(r['avg250'])} US$/t; {fmt(r['bw250'])}% dos últimos {min(HIST_N, len(S))} pregões em backwardation."
              + f" Extremos da base: {fmts(r['vals'][r['min_i']])} US$/t em {fmtd(S[r['min_i']][0])} e {fmts(r['vals'][r['max_i']])} US$/t em {fmtd(S[r['max_i']][0])}.")
    return p_nivel, p_incl, p_hist


def text_message(B):
    R = B["R"]
    names = [r["name"].lower() for r in R]
    L = [f"*LME · {'Fechamento de' if B['closing'] else 'Resumo do pregão'} {fmtd(B['last'])}* ({B['wd']})",
         f"_Curva de {dm(B['last'])} contra {dm(B['prev'])} · {', '.join(names[:-1])} e {names[-1]} · {'LME Closing Prices provisórios (fechamento de Londres)' if B['closing'] else 'Official Prices, Offer'}, US$/t_", ""]
    frases = [f"{r['name'].lower()} em {'curva plana' if r['regime'] == 'fl' else REGIME_WORD[r['regime']] + ' de ' + fmt(abs(r['spread'])) + ' US$/t'}" for r in R]
    fr = ("; ".join(frases[:-1]) + " e " + frases[-1] + ".") if len(frases) > 1 else frases[0] + "."
    L.append(fr[0].upper() + fr[1:])
    L.append("")
    for r in R:
        dC, dM = r["cash"] - r["cash_p"], r["m3"] - r["m3_p"]
        arrow = "▲" if dC > 0 else "▼" if dC < 0 else "▬"
        st, _, _ = slope_text(r)
        L.append(f"*{r['name']}* {arrow} {REGIME_NAME[r['regime']]} · P{fmt(r['pctl'])}")
        L.append(f"Cash {fmt(r['cash'])} ({fmts(dC)}, {fmts(dC / r['cash_p'] * 100, 1)}%) · 3M {fmt(r['m3'])} ({fmts(dM)})"
                 + (f" · {tenor_short(r['dec'])} {fmt(r['cur'][r['dec']])} ({fmts(r['cur'][r['dec']] - r['cash'])} vs Cash)" if r["dec"] and r["cur"].get(r["dec"]) is not None else ""))
        L.append(st[0].upper() + st[1:] + ".")
        p_nivel, _, _ = comment(r, rich=False)
        L.append(p_nivel.split(". ", 1)[1] if ". " in p_nivel else p_nivel)  # só a forma do movimento da curva
        if r.get("mspreads"):
            lab = lambda t: (lambda ym: f"{MES_PT[ym[1]]}/{str(ym[0])[2:]}")(_mon(t))
            L.append("Spreads mês a mês (US$/t, Δ dia): " + " · ".join(f"{lab(m['a'])}→{lab(m['b'])} {fmts(m['cur'], 1)} ({fmts(m['d'], 1)})" for m in r["mspreads"]))
        L.append("")
    if B["fx"]:
        fxv = (B["fx"] / B["fx_prev"] - 1) * 100 if B["fx_prev"] else None
        L.append(f"*Dólar PTAX* R$ {fmt(B['fx'], 4)} ({fmts(fxv, 2)}%, {fmtd(B['fx_date'])}) · em reais (Cash × PTAX): " + " · ".join(f"{r['name'].lower()} R$ {fmt(r['brl'])}/t" for r in R if r["brl"]))
    if B["others"]:
        L.append("*Outros metais* (Cash, Δ dia, 3M−Cash): " + " · ".join(f"{o['name'].lower()} {fmt(o['cash'])} ({fmts((o['cash'] / o['cash_p'] - 1) * 100, 1)}%, {fmts(o['spread'])})" for o in B["others"]))
    st = [r for r in R if r["stock"] is not None]
    if st:
        L.append(f"*Estoques LME* ({fmtd(st[0]['stock_date'])}, t): " + " · ".join(f"{r['name'].lower()} {fmt(r['stock'])} ({fmts(r['stock_chg'])})" for r in st))
    ct = [r for r in R if r["fund"] is not None]
    if ct:
        L.append(f"*COTR fundos* (líquido, lotes, {fmtd(ct[0]['cotr_date'])}): " + " · ".join(f"{r['name'].lower()} {fmts(r['fund'])} ({fmts(r['fund_chg'])})" for r in ct))
    L.append("")
    L.append(f"Fonte: LME{' (Closing Prices provisórios)' if B['closing'] else ''}, BCB · Elaboração: StoneX · Painel: https://rtbarbosa3.github.io/lme-official-prices/resumo.html")
    return "\n".join(L)


# ----------------------------------------------------------------------------- gráficos (SVG)
def curve_svg(r, W=992, H=360):
    cur, pre, tenors = r["cur"], r["pre"], r["tenors"]
    dense = len(tenors) > 8  # curva mensal (fechamento)
    if dense:
        W, H = 992, 590
        l, rr, t, b = 100, 30, 70, 92
    else:
        l, rr, t, b = 96, 210, 34, 54
    allp = [v for tn in tenors for v in (cur.get(tn), pre.get(tn)) if v is not None]
    cmin, cmax = min(allp), max(allp)
    pad = (cmax - cmin) * (0.12 if dense else 0.16) or 10
    cmin, cmax = cmin - pad, cmax + pad
    n = len(tenors)
    x = lambda i: l + i * (W - l - rr) / max(1, n - 1)
    y = lambda p: t + (cmax - p) / (cmax - cmin) * (H - t - b)
    step = next((s for s in [5, 10, 25, 50, 100, 250, 500, 1000, 2500] if (cmax - cmin) / s <= (8 if dense else 7)), 1000)
    g = []
    v = -(-cmin // step) * step
    while v <= cmax:
        g.append(f'<line x1="{l}" x2="{W - rr}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{C["grid"]}"/><text x="{l - 10}" y="{y(v) + 7:.1f}" text-anchor="end" fill="{C["muted"]}" font-size="20">{fmt(v)}</text>')
        v += step
    is_key = lambda tn: tn in ("Cash", "3M", "3-month") or (tn.startswith("Dec-") and tn != "Dec-26")
    def lab_full(tn):  # eixo x da curva mensal: todos os meses, na vertical (Cash, Dez/26, Jan/27, Fev/27, 3M, Mar/27 …)
        ym = _mon(tn)
        return f"{MES_PT[ym[1]]}/{str(ym[0])[2:]}" if ym else tenor_short(tn)
    for i, tn in enumerate(tenors):
        if dense:
            strong = is_key(tn)
            g.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{t}" y2="{H - b}" stroke="{C["grid"]}" stroke-dasharray="2 4"/>'
                     f'<text transform="translate({x(i) + 6:.1f},{H - b + 12}) rotate(-90)" text-anchor="end" fill="{C["text"] if strong else C["muted"]}" font-size="{17 if strong else 16}" font-weight="{700 if strong else 400}">{lab_full(tn)}</text>')
        else:
            g.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{t}" y2="{H - b}" stroke="{C["grid"]}" stroke-dasharray="2 4"/><text x="{x(i):.1f}" y="{H - b + 28}" text-anchor="middle" fill="{C["muted"]}" font-size="21">{tenor_pt(tn)}</text>')
    col_cur = regime_color(r["regime"])
    series = [(f"Anterior ({dm(r['prev'])})", pre, C["blue"], 3 if dense else 3, 0.85, 3.2 if dense else 6),
              (f"Atual ({dm(r['last'])})", cur, col_cur, 4 if dense else 4.5, 1, 3.8 if dense else 7.5)]
    ends = []
    for label, src, col, w, op, rad in series:
        pts = [None if src.get(tn) is None else (x(i), y(src[tn])) for i, tn in enumerate(tenors)]
        d, pen = "", False
        for pt in pts:
            if not pt:
                pen = False
                continue
            d += ("L" if pen else "M") + f"{pt[0]:.1f} {pt[1]:.1f}"
            pen = True
        g.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linejoin="round" opacity="{op}"/>')
        for i, pt in enumerate(pts):
            if pt:
                big = dense and is_key(tenors[i])
                g.append(f'<circle cx="{pt[0]:.1f}" cy="{pt[1]:.1f}" r="{(6 if big else rad)}" fill="{col}" stroke="#fff" stroke-width="{3 if (big or not dense) else 1.5}"/>')
        lp = next((pt for pt in reversed(pts) if pt), None)
        if lp:
            ends.append([lp[0], lp[1], label, col])
    if dense:  # legenda no topo, dentro do gráfico
        lx = l
        for label, _, col, _, _, _ in series:
            g.append(f'<line x1="{lx}" x2="{lx + 34}" y1="{t - 38}" y2="{t - 38}" stroke="{col}" stroke-width="5" stroke-linecap="round"/><circle cx="{lx + 17}" cy="{t - 38}" r="5" fill="{col}" stroke="#fff" stroke-width="2"/><text x="{lx + 44}" y="{t - 31}" fill="{C["text"]}" font-size="21" font-weight="700">{label}</text>')
            lx += 44 + 13 * len(label) + 40
        g.append(f'<text x="{W - rr}" y="{t - 31}" text-anchor="end" fill="{C["muted"]}" font-size="18">Δ no dia nos vértices-chave · US$/t</text>')
    else:
        ends.sort(key=lambda e: e[1])
        for i in range(1, len(ends)):
            if ends[i][1] - ends[i - 1][1] < 24:
                ends[i][1] = ends[i - 1][1] + 24
        for ex, ey, label, col in ends:
            g.append(f'<text x="{ex + 12:.1f}" y="{ey + 7:.1f}" fill="{col}" font-weight="700" font-size="21">{label}</text>')
    for i, tn in enumerate(tenors):
        if cur.get(tn) is None or pre.get(tn) is None or not (is_key(tn) or not dense):
            continue
        dlt = cur[tn] - pre[tn]
        yy = min(y(cur[tn]), y(pre[tn])) - (18 if dense else 16)
        anchor, xx = ("start", x(i) + 6) if i == 0 else ("end", x(i) - 6) if i == n - 1 else ("middle", x(i))
        g.append(f'<text x="{xx:.1f}" y="{yy:.1f}" text-anchor="{anchor}" font-size="20" font-weight="700" fill="{C["good"] if dlt > 0 else C["crit"] if dlt < 0 else C["muted"]}">{fmts(dlt)}</text>')
    return f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Segoe UI, Helvetica, Arial, sans-serif">{"".join(g)}</svg>'


def hist_svg(r, W=992, H=270):
    S = r["S"][-HIST_N:]
    l, rr, t, b = 96, 100, 20, 50
    vals = [v for _, v in S]
    vmin, vmax = min(0, *vals), max(0, *vals)
    pad = (vmax - vmin) * 0.1 or 5
    n = len(S)
    x = lambda i: l + i * (W - l - rr) / max(1, n - 1)
    y = lambda v: t + (vmax + pad - v) / ((vmax + pad) - (vmin - pad)) * (H - t - b)
    line = "".join(f"{'L' if i else 'M'}{x(i):.1f} {y(v):.1f}" for i, (_, v) in enumerate(S))
    area = f"M{x(0):.1f} {y(0):.1f} " + " ".join(f"L{x(i):.1f} {y(v):.1f}" for i, (_, v) in enumerate(S)) + f" L{x(n - 1):.1f} {y(0):.1f} Z"
    sl = r["slug"]
    g = [f'<defs><clipPath id="cpUp-{sl}"><rect x="0" y="0" width="{W}" height="{y(0):.1f}"/></clipPath><clipPath id="cpDn-{sl}"><rect x="0" y="{y(0):.1f}" width="{W}" height="{H}"/></clipPath></defs>']
    step = next((s for s in [5, 10, 25, 50, 100, 200, 500, 1000] if (vmax - vmin) / s <= 6), 1000)
    v = -(-(vmin - pad) // step) * step
    while v <= vmax + pad:
        g.append(f'<line x1="{l}" x2="{W - rr}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{C["grid"]}"/><text x="{l - 10}" y="{y(v) + 7:.1f}" text-anchor="end" fill="{C["muted"]}" font-size="20">{fmts(v)}</text>')
        v += step
    g.append(f'<path d="{area}" fill="{C["good"]}" opacity=".18" clip-path="url(#cpUp-{sl})"/><path d="{area}" fill="{C["crit"]}" opacity=".18" clip-path="url(#cpDn-{sl})"/>')
    g.append(f'<line x1="{l}" x2="{W - rr}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="{C["muted"]}" stroke-width="1.5"/>')
    g.append(f'<path d="{line}" fill="none" stroke="{C["text"]}" stroke-width="2.5" stroke-linejoin="round"/>')
    # rótulos de mês no eixo x
    seen, last_x = S[0][0][:7], -1e9
    for i, (d, _) in enumerate(S):
        ym = d[:7]
        if ym != seen:
            seen = ym
            if x(i) - last_x >= 78 and (n - 1 - i) > 6:
                g.append(f'<text x="{x(i):.1f}" y="{H - b + 28}" text-anchor="middle" fill="{C["muted"]}" font-size="19">{MES[int(d[5:7]) - 1]}/{d[2:4]}</text>')
                last_x = x(i)
    # último ponto
    lx, ly = x(n - 1), y(S[-1][1])
    g.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="7" fill="{regime_color(r["regime"])}" stroke="#fff" stroke-width="3"/>')
    g.append(f'<text x="{lx + 14:.1f}" y="{ly + 7:.1f}" text-anchor="start" font-size="21" font-weight="700" fill="{regime_color(r["regime"])}">{fmts(S[-1][1])}</text>')
    return f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Segoe UI, Helvetica, Arial, sans-serif">{"".join(g)}</svg>'


# ----------------------------------------------------------------------------- HTML do relatório
CSS = f"""
:root{{--navy:{C['navy']};--navy2:{C['navy2']};--blue:{C['blue']};--text:{C['text']};--muted:{C['muted']};--border:{C['border']};--surf0:{C['surf0']};--good:{C['good']};--crit:{C['crit']}}}
body{{margin:0;background:#fff;font:25px/1.4 "Segoe UI",-apple-system,"Helvetica Neue",Arial,sans-serif;color:var(--text);width:1080px}}
.top{{background:linear-gradient(90deg,var(--navy),var(--navy2));color:#fff;padding:30px 44px;display:flex;justify-content:space-between;align-items:center;gap:20px}}
.top h1{{margin:0;font-size:38px;font-weight:800;letter-spacing:-.01em}} .top .d{{font-size:22px;opacity:.85;margin-top:6px;line-height:1.35}}
.brand{{font-size:34px;font-weight:800;letter-spacing:.02em;text-align:right;white-space:nowrap}} .brand small{{display:block;font-size:17px;font-weight:400;opacity:.8;letter-spacing:.08em}}
section{{padding:26px 44px 30px;border-bottom:10px solid var(--surf0)}} section:last-child{{border-bottom:0}}
h2{{margin:0 0 8px;font-size:32px;font-weight:800}} h3{{margin:18px 0 6px;font-size:19px;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}}
.lead{{color:var(--muted);margin:0 0 14px;font-size:23px}}
.pill{{display:inline-block;font-weight:700;font-size:20px;letter-spacing:.03em;padding:5px 14px;border-radius:999px;vertical-align:middle;margin-left:10px}}
.pill.sm{{font-size:17px;padding:4px 10px}} .pill.bw{{background:{C['critbg']};color:var(--crit)}} .pill.ct{{background:{C['goodbg']};color:var(--good)}} .pill.fl{{background:{C['neutral']};color:var(--muted)}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:22px}} .sm{{font-size:16px;color:var(--muted);display:block;line-height:1.1}}
th{{text-align:right;color:var(--muted);font-weight:500;font-size:16px;padding:0 6px 8px;border-bottom:2px solid var(--border);text-transform:uppercase;letter-spacing:.03em;white-space:nowrap}}
td{{text-align:right;padding:9px 6px;border-bottom:1px solid var(--border);white-space:nowrap;vertical-align:middle}} th:first-child,td:first-child{{text-align:left}} td.m{{font-weight:700}}
td.up,.up{{color:var(--good)}} td.dn,.dn{{color:var(--crit)}} .muted{{color:var(--muted)}}
.nums{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:0 0 6px}}
.num{{background:var(--surf0);border:1px solid var(--border);border-radius:14px;padding:12px 14px}}
.num .l{{font-size:18px;color:var(--muted)}} .num .v{{font-size:32px;font-weight:800;font-variant-numeric:tabular-nums;margin-top:2px;line-height:1.15}} .num .s{{font-size:17px;color:var(--muted);margin-top:4px;line-height:1.3}}
.num.bw .v{{color:var(--crit)}} .num.ct .v{{color:var(--good)}} .num .s.up{{color:var(--good)}} .num .s.dn{{color:var(--crit)}}
.analysis{{font-size:21px;line-height:1.45;background:var(--surf0);border:1px solid var(--border);border-radius:12px;padding:14px 18px;margin:10px 0 6px}}
.analysis p{{margin:0 0 8px}} .analysis p:last-child{{margin:0}} .analysis b.bw{{color:var(--crit)}} .analysis b.ct{{color:var(--good)}}
.line{{font-size:21px;color:var(--muted);margin-top:12px}} .line b{{color:var(--text)}}
table.spr td.lbl{{text-align:left;font-weight:600}} table.spr td.big{{font-weight:800;font-size:24px}}
.sprcards{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:8px 0 4px}}
.sprcard{{background:var(--surf0);border:1px solid var(--border);border-radius:12px;padding:10px 12px;min-width:0;overflow:hidden}}
.sprcard .l{{font-size:16px;color:var(--muted);line-height:1.25}} .sprcard .l b{{color:var(--text)}} .sprcard .v{{font-size:27px;font-weight:800;font-variant-numeric:tabular-nums;line-height:1.15;margin-top:4px}}
.sprcard .s{{font-size:15px;color:var(--muted);margin-top:2px;line-height:1.3}} .sprcard .s.up{{color:var(--good)}} .sprcard .s.dn{{color:var(--crit)}}
.sprcard.bw .v{{color:var(--crit)}} .sprcard.ct .v{{color:var(--good)}}
table.sprh th{{text-align:center}} table.sprh td{{text-align:center}} table.sprh td:first-child,table.sprh th:first-child{{text-align:left;color:var(--muted);font-size:17px;font-weight:500;text-transform:uppercase;letter-spacing:.03em}}
table.sprh td.big{{font-weight:800;font-size:24px}} table.sprh td.bar{{padding:4px 6px 8px;border-bottom:0}}
.sprnote{{font-size:17px;color:var(--muted);margin:6px 0 2px}}
.foot{{padding:16px 44px 26px;font-size:19px;color:var(--muted);display:flex;justify-content:space-between;gap:20px}}
svg{{display:block;width:100%;height:auto}}
"""


def mspread_html(r, style):
    """Tabela dos spreads entre meses consecutivos (M→M+1 … M+4→M+5), prompts de 3ª quarta-feira."""
    S = r.get("mspreads") or []
    if not S:
        return ""
    lab = lambda t: (lambda ym: f"{MES_PT[ym[1]]}/{str(ym[0])[2:]}")(_mon(t))
    word = lambda v: "contango" if v > 0 else "backwardation" if v < 0 else "plano"
    note = '<div class="sprnote">Spread = preço do mês seguinte menos o do mês anterior (US$/t): positivo = contango, negativo = backwardation. M = primeiro prompt mensal em aberto.</div>'
    if style == "B":
        cards = "".join(f'<div class="sprcard {"ct" if m["cur"] > 0 else "bw" if m["cur"] < 0 else ""}"><div class="l"><b>M{"+" + str(i) if i else ""} → M+{i + 1}</b></div><div class="l">{lab(m["a"])} → {lab(m["b"])}</div><div class="v">{fmts(m["cur"], 2)}</div>'
                        f'<div class="s">ant. {fmts(m["pre"], 2)}</div><div class="s {cls(m["d"])}">Δ {fmts(m["d"], 2)} no dia</div></div>' for i, m in enumerate(S))
        return f'<h3>Spreads mês a mês: M → M+1 … M+{len(S)}</h3><div class="sprcards">{cards}</div>{note}'
    if style == "C":
        mx = max(abs(m["cur"]) for m in S) or 1
        th = "".join(f'<th>{lab(m["a"])} → {lab(m["b"])}<span class="sm" style="text-align:center">M{"+" + str(i) if i else ""} → M+{i + 1}</span></th>' for i, m in enumerate(S))
        bars = ""
        for m in S:
            w = max(4, int(abs(m["cur"]) / mx * 150))
            colr = C["good"] if m["cur"] > 0 else C["crit"] if m["cur"] < 0 else C["muted"]
            x0 = 80 if m["cur"] >= 0 else 80 - w
            bars += f'<td class="bar"><svg viewBox="0 0 160 18" width="160" height="18" style="display:inline-block"><line x1="80" x2="80" y1="0" y2="18" stroke="{C["border"]}"/><rect x="{x0}" y="3" width="{w}" height="12" rx="3" fill="{colr}" opacity=".85"/></svg></td>'
        r1 = "".join(f'<td class="big {cls(m["cur"])}">{fmts(m["cur"], 2)}</td>' for m in S)
        r2 = "".join(f'<td class="muted">{fmts(m["pre"], 2)}</td>' for m in S)
        r3 = "".join(f'<td class="{cls(m["d"])}">{fmts(m["d"], 2)}</td>' for m in S)
        return (f'<h3>Spreads mês a mês: M → M+1 … M+{len(S)}</h3><table class="sprh"><tr><th></th>{th}</tr>'
                f'<tr><td>Atual ({dm(r["last"])})</td>{r1}</tr><tr><td></td>{bars}</tr><tr><td>Anterior ({dm(r["prev"])})</td>{r2}</tr><tr><td>Δ no dia</td>{r3}</tr></table>{note}')
    rows = "".join(f'<tr><td class="lbl">M{"+" + str(i) if i else ""} → M+{i + 1}<span class="sm">{lab(m["a"])} → {lab(m["b"])}</span></td><td>{fmt(r["cur"][m["a"]], 2)}</td><td>{fmt(r["cur"][m["b"]], 2)}</td>'
                   f'<td class="big {cls(m["cur"])}">{fmts(m["cur"], 2)}</td><td class="muted">{fmts(m["pre"], 2)}</td><td class="{cls(m["d"])}">{fmts(m["d"], 2)}</td>'
                   f'<td><span class="pill sm {"ct" if m["cur"] > 0 else "bw" if m["cur"] < 0 else "fl"}" style="margin:0">{word(m["cur"]).capitalize()}</span></td></tr>' for i, m in enumerate(S))
    return (f'<h3>Spreads mês a mês: M → M+1 … M+{len(S)}</h3><table class="spr"><tr><th>Par</th><th>Mês M</th><th>Mês M+1</th><th>Spread atual</th><th>Anterior</th><th>Δ no dia</th><th>Regime</th></tr>{rows}</table>{note}')


def report_html(B):
    R = B["R"]
    names = [r["name"].lower() for r in R]
    lista = (", ".join(names[:-1]) + " e " + names[-1]) if len(names) > 1 else names[0]
    frases = [f"{r['name'].lower()} em {'curva plana' if r['regime'] == 'fl' else REGIME_WORD[r['regime']] + ' de ' + fmt(abs(r['spread'])) + ' US$/t'}" for r in R]
    frase = (("; ".join(frases[:-1]) + " e " + frases[-1]) if len(frases) > 1 else frases[0])
    frase = frase[0].upper() + frase[1:] + "."
    fxv = (B["fx"] / B["fx_prev"] - 1) * 100 if B["fx"] and B["fx_prev"] else None
    rows = ""
    for r in R:
        dC, dM = r["cash"] - r["cash_p"], r["m3"] - r["m3_p"]
        rows += (f'<tr><td class="m">{r["name"]}</td><td>{fmt(r["cash"])}</td><td class="{cls(dC)}">{fmts(dC)}<span class="sm">{fmts(dC / r["cash_p"] * 100, 1)}%</span></td>'
                 f'<td>{fmt(r["m3"])}</td><td class="{cls(dM)}">{fmts(dM)}<span class="sm">{fmts(dM / r["m3_p"] * 100, 1)}%</span></td><td class="{cls(r["spread"])}">{fmts(r["spread"])}</td>'
                 f'<td class="{cls(r["d_spread"])}">{fmts(r["d_spread"])}</td><td><span class="pill sm {r["regime"]}" style="margin:0">{REGIME_NAME[r["regime"]]}</span></td><td>P{fmt(r["pctl"])}</td></tr>')
    others = ""
    if B["others"]:
        others = '<div class="line"><b>Outros metais</b> (Cash · Δ dia · 3M − Cash): ' + " · ".join(
            f"{o['name'].lower()} <b>{fmt(o['cash'])}</b> ({fmts((o['cash'] / o['cash_p'] - 1) * 100, 1)}%, {fmts(o['spread'])})" for o in B["others"]) + "</div>"
    st = [r for r in R if r["stock"] is not None]
    ct = [r for r in R if r["fund"] is not None]
    extras = ""
    if B["fx"]:
        extras += f'<div class="line"><b>Dólar PTAX</b> R$ {fmt(B["fx"], 4)} ({fmts(fxv, 2)}%, {fmtd(B["fx_date"])}) · em reais (Cash × PTAX): ' + " · ".join(f"{r['name'].lower()} <b>R$ {fmt(r['brl'])}/t</b>" for r in R if r["brl"]) + "</div>"
    extras += others
    if st:
        extras += f'<div class="line"><b>Estoques LME</b> ({fmtd(st[0]["stock_date"])}, t): ' + " · ".join(f"{r['name'].lower()} <b>{fmt(r['stock'])}</b> ({fmts(r['stock_chg'])})" for r in st) + "</div>"
    if ct:
        extras += f'<div class="line"><b>COTR · fundos líquidos</b> ({fmtd(ct[0]["cotr_date"])}, lotes): ' + " · ".join(f"{r['name'].lower()} <b>{fmts(r['fund'])}</b> ({fmts(r['fund_chg'])})" for r in ct) + "</div>"

    secs = [f"""<section id="visao"><h2>Resumo do pregão: {lista}</h2>
      <p class="lead"><b>Pregão de {fmtd(B['last'])} contra {fmtd(B['prev'])}.</b> {html.escape(frase)}</p>
      <table><tr><th>Metal</th><th>Cash</th><th>Δ dia</th><th>3 meses</th><th>Δ dia</th><th>3M − Cash</th><th>Δ spread</th><th>Regime</th><th>Percentil</th></tr>{rows}</table>
      <div class="muted" style="font-size:18px;margin-top:8px">{'Preços de fechamento provisórios da LME (Closing Prices, ~17h de Londres), US$/t, lidos dos relatórios recebidos pela mesa. Δ = variação contra o fechamento anterior. Percentil do spread 3M − Cash na base de Official Prices desde' if B['closing'] else 'Preço Offer (Cash Offer = LME Official Settlement Price), US$/t. Δ = variação contra o pregão anterior. Percentil do spread 3M − Cash na base desde'} {fmtd(B['first'])}.</div>
      {extras}</section>"""]
    for r in R:
        cur, pre, dec = r["cur"], r["pre"], r["dec"]
        dC, dM = r["cash"] - r["cash_p"], r["m3"] - r["m3_p"]
        st_, _, _ = slope_text(r)
        card = lambda l_, v_, s_, sc, extra="": f'<div class="num {extra}"><div class="l">{l_}</div><div class="v">{v_}</div><div class="s {sc}">{s_}</div></div>'
        nums = card("Cash", fmt(r["cash"]), f"{fmts(dC)} US$/t ({fmts(dC / r['cash_p'] * 100, 1)}%) no dia", cls(dC)) \
            + card("3 meses", fmt(r["m3"]), f"{fmts(dM)} US$/t ({fmts(dM / r['m3_p'] * 100, 1)}%) no dia", cls(dM)) \
            + card("Spread 3M − Cash", fmts(r["spread"]), f"{fmts(r['d_spread'])} US$/t vs anterior · {REGIME_WORD[r['regime']]}", cls(r["d_spread"]), r["regime"])
        if dec and cur.get(dec) is not None:
            dD = cur[dec] - pre[dec] if pre.get(dec) is not None else None
            nums += card(tenor_pt(dec), fmt(cur[dec]), f"{'–' if dD is None else fmts(dD) + ' US$/t no dia'} · {fmts(cur[dec] - r['cash'])} vs Cash", cls(dD))
        else:
            nums += card("Pregões na base", fmt(len(r["dates"])), f"desde {fmtd(r['dates'][0])}", "")
        p1, p2, p3 = comment(r)
        secs.append(f"""<section id="m-{r['slug']}"><h2>{r['name']}: pregão de {fmtd(r['last'])} contra {fmtd(r['prev'])} <span class="pill {r['regime']}">{REGIME_NAME[r['regime']]}</span></h2>
          <p class="lead">Cash a US$ {fmt(r['cash'])}/t ({fmts(dC)} US$/t, {fmts(dC / r['cash_p'] * 100, 1)}% no dia); {html.escape(st_)}.</p>
          <div class="nums">{nums}</div>
          <h3>Curva forward{' mês a mês (prompts de 3ª quarta-feira)' if B['closing'] else ''}: pregão atual e anterior</h3>{curve_svg(r)}
          {mspread_html(r, SPREAD_STYLE) if B['closing'] else ''}
          <div class="analysis"><p>{p1}</p><p>{p2}</p><p>{p3}</p></div>
          <h3>Spread 3M − Cash: últimos {min(HIST_N, len(r['S']))} pregões</h3>{hist_svg(r)}
          <div class="muted" style="font-size:18px;margin-top:6px">Spread = preço de 3 meses menos Cash (US$/t){'; histórico com Official Prices e os dois últimos pontos com Closing Prices' if B['closing'] else ''}. Área verde: contango; área vermelha: backwardation. Fonte: LME. Elaboração: StoneX.</div>
        </section>""")
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><style>{CSS}</style></head><body>
    <div class="top"><div><h1>LME · {'Fechamento de' if B['closing'] else 'Resumo do pregão de'} {fmtd(B['last'])}</h1><div class="d">Curva de {fmtd(B['last'])} ({B['wd']}) contra {fmtd(B['prev'])} e histórico do spread 3M − Cash · {lista} · {'LME Closing Prices provisórios (~17h de Londres), curva mês a mês' if B['closing'] else 'LME Official Prices, preço Offer'}, US$/t</div></div><div class="brand">StoneX<small>METAIS &amp; CÂMBIO</small></div></div>
    {''.join(secs)}
    <div class="foot"><span>Fonte: London Metal Exchange ({'Provisional Closing Prices, mesmo dia' if B['closing'] else 'Official Prices, D+1'}), BCB · Elaboração: StoneX · Conteúdo informativo, não é recomendação de negociação.</span><span>rtbarbosa3.github.io/lme-official-prices</span></div>
    </body></html>"""


def render_png(html_path: Path, png_path: Path, parts):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[aviso] playwright não instalado: PNG não gerado (pip install playwright && playwright install chromium)")
        return False
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 800}, device_scale_factor=2)
        pg.goto(html_path.resolve().as_uri())
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(png_path), full_page=True)
        for sel, out in parts:
            el = pg.query_selector(sel)
            if el:
                el.screenshot(path=str(out))
                try:  # 256 cores: ~1/3 do tamanho, sem perda visível (as 4 partes precisam caber em 3,8 MB no envio ao WhatsApp)
                    from PIL import Image
                    Image.open(out).convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(out, optimize=True)
                except Exception as e:
                    print(f"[aviso] sem compactação de {out.name}: {e}")
        b.close()
    return True


def main(argv):
    global SPREAD_STYLE
    target = next((a for a in argv if not a.startswith("--")), None)
    closing = "--closing" in argv
    SPREAD_STYLE = next((a.split("=", 1)[1].upper() for a in argv if a.startswith("--spreads=")), SPREAD_STYLE)
    suffix = next((a.split("=", 1)[1] for a in argv if a.startswith("--suffix=")), "")
    B = build(target, closing)
    DIST.mkdir(exist_ok=True)
    d = B["last"] + ("_fechamento" if closing else "") + suffix
    txt = text_message(B)
    (DIST / f"resumo_whatsapp_{d}.txt").write_text(txt, encoding="utf-8")
    (DIST / f"wa_link_{d}.txt").write_text("https://wa.me/?text=" + urllib.parse.quote(txt), encoding="utf-8")
    hp = DIST / f"resumo_whatsapp_{d}.html"
    hp.write_text(report_html(B), encoding="utf-8")
    print(txt)
    print()
    if "--no-png" not in argv:
        parts = [("#visao", DIST / f"resumo_whatsapp_{d}_1_visao.png")] + [(f"#m-{r['slug']}", DIST / f"resumo_whatsapp_{d}_{i + 2}_{r['slug']}.png") for i, r in enumerate(B["R"])]
        if render_png(hp, DIST / f"resumo_whatsapp_{d}.png", parts):
            print(f"PNG: dist/resumo_whatsapp_{d}.png (completo) + " + ", ".join(p.name for _, p in parts))
    print(f"Texto: dist/resumo_whatsapp_{d}.txt · link: dist/wa_link_{d}.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
