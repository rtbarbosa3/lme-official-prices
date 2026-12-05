#!/usr/bin/env python3
"""Gera dist/lme_curva_standalone.html: o painel com o CSV embutido, para abrir sem servidor ou enviar por e-mail."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
html = (ROOT / "index.html").read_text(encoding="utf-8")
csv_text = (ROOT / "data" / "lme_official_prices.csv").read_text(encoding="utf-8").replace("</", "<\\/")
embed = f'<script id="lme-data" type="text/csv">\n{csv_text}\n</script>\n</body>'
out = html.replace("</body>", embed, 1)
dist = ROOT / "dist"
dist.mkdir(exist_ok=True)
(dist / "lme_curva_standalone.html").write_text(out, encoding="utf-8")
print(f"ok: {dist / 'lme_curva_standalone.html'} ({len(out)//1024} KB)")
