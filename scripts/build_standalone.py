#!/usr/bin/env python3
"""Gera versões com o CSV embutido (abrem sem servidor / servem para e-mail):
   dist/lme_curva_standalone.html  (painel técnico)  e  dist/lme_simples_standalone.html (visão simples)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
def emb(name, fid):
    txt = (ROOT / "data" / name).read_text(encoding="utf-8").replace("</", "<\\/")
    return f'<script id="{fid}" type="text/csv">\n{txt}\n</script>\n'
embed = emb("lme_official_prices.csv", "lme-data") + "</body>"
embed_fx = emb("lme_official_prices.csv", "lme-data") + emb("ptax.csv", "ptax-data") + emb("rates.csv", "rates-data") + "</body>"
dist = ROOT / "dist"; dist.mkdir(exist_ok=True)
for src, out in (("index.html", "lme_curva_standalone.html"), ("simples.html", "lme_simples_standalone.html"), ("dolar.html", "lme_dolar_standalone.html")):
    html = (ROOT / src).read_text(encoding="utf-8")
    # na versão standalone as abas apontam uma para a outra
    html = html.replace('href="simples.html"', 'href="lme_simples_standalone.html"').replace('href="index.html"', 'href="lme_curva_standalone.html"').replace('href="dolar.html"', 'href="lme_dolar_standalone.html"')
    (dist / out).write_text(html.replace("</body>", embed_fx if src == "dolar.html" else embed, 1), encoding="utf-8")
    print(f"ok: {dist / out} ({(dist / out).stat().st_size // 1024} KB)")
