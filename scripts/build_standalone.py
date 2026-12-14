#!/usr/bin/env python3
"""Gera versões com os CSVs embutidos (abrem sem servidor / servem para e-mail) em dist/:
   lme_curva_standalone.html (painel técnico), lme_simples_standalone.html (visão simples),
   lme_dolar_standalone.html (dólar), lme_analises_standalone.html (análises) e lme_resumo_standalone.html (resumo diário)."""
import re
import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def emb(name, fid):
    txt = (ROOT / "data" / name).read_text(encoding="utf-8").replace("</", "<\\/")
    return f'<script id="{fid}" type="text/csv">\n{txt}\n</script>\n'


EMBEDS = {
    "resumo.html": ["lme_official_prices.csv:lme-data", "ptax.csv:ptax-data", "lme_stocks.csv:stocks-data", "lme_cotr.csv:cotr-data"],
    "index.html": ["lme_official_prices.csv:lme-data"],
    "simples.html": ["lme_official_prices.csv:lme-data"],
    "dolar.html": ["lme_official_prices.csv:lme-data", "ptax.csv:ptax-data", "rates.csv:rates-data"],
    "analises.html": ["lme_official_prices.csv:lme-data", "ptax.csv:ptax-data", "rates.csv:rates-data",
                      "lme_stocks.csv:stocks-data", "lme_cotr.csv:cotr-data"],
}
OUT = {"resumo.html": "lme_resumo_standalone.html", "index.html": "lme_curva_standalone.html", "simples.html": "lme_simples_standalone.html",
       "dolar.html": "lme_dolar_standalone.html", "analises.html": "lme_analises_standalone.html"}

dist = ROOT / "dist"; dist.mkdir(exist_ok=True)
brand_css = (ROOT / "assets" / "brand.css").read_text(encoding="utf-8")
export_js = (ROOT / "assets" / "export.js").read_text(encoding="utf-8")


def data_uri(name, mime):
    return f"data:{mime};base64," + base64.b64encode((ROOT / "assets" / name).read_bytes()).decode()


logo_w, logo_d, fav = data_uri("stonex-logo-white.png", "image/png"), data_uri("stonex-logo-dark.png", "image/png"), data_uri("favicon.svg", "image/svg+xml")
for src, out in OUT.items():
    html = (ROOT / src).read_text(encoding="utf-8")
    for s, o in OUT.items():  # na versão standalone as abas apontam uma para a outra
        html = html.replace(f'href="{s}"', f'href="{o}"')
    html = re.sub(r'<link rel="stylesheet" href="assets/brand\.css[^"]*">', lambda m: "<style>\n" + brand_css + "\n</style>", html)
    html = re.sub(r'<script src="assets/export\.js[^"]*"></script>', lambda m: "<script>\n" + export_js + "\n</script>", html)
    html = html.replace('assets/stonex-logo-white.png', logo_w).replace('assets/stonex-logo-dark.png', logo_d).replace('assets/favicon.svg', fav)
    # os CSVs embutidos entram ANTES dos scripts da página, para já estarem no DOM quando o código rodar
    embed = "".join(emb(*e.split(":")) for e in EMBEDS[src])
    anchor = '<script src="https://cdn.jsdelivr.net/npm/html-to-image'
    html = html.replace(anchor, embed + anchor, 1) if anchor in html else html.replace("</body>", embed + "</body>", 1)
    (dist / out).write_text(html, encoding="utf-8")
    print(f"ok: {dist / out} ({(dist / out).stat().st_size // 1024} KB)")
