// Snippets para baixar os JSONs da LME a partir do SEU navegador (sessão real), em qualquer página de www.lme.com.
// Nada aqui contorna proteção: é a mesma chamada que a página faz quando você a abre.

// ---------------------------------------------------------------------------------------------
// DAILY — tabela Official Prices do dia (todos os metais). Use como bookmarklet (favorito):
// copie a linha abaixo inteira (começando em "javascript:") para o campo URL de um novo favorito.
// ---------------------------------------------------------------------------------------------
// javascript:(async()=>{const r=await fetch('/api/trading-data/day-delayed?datasourceId=5ec6a4fc-6bd2-4fb0-b7f5-6ac0f3e68d1d');const t=await r.text();const d=JSON.parse(t).DateOfData.slice(0,10);const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:'application/json'}));a.download='lme_official_'+d+'.json';a.click();})();

// ---------------------------------------------------------------------------------------------
// BACKFILL — série histórica do gráfico "Official Prices graph" de cada metal.
// Cole no console (F12 → Console) em qualquer página da LME, ajustando START/END. Baixa 1 JSON por metal,
// nomeado <Metal>_<start>_<end>.json (o update_csv.py identifica o metal pelo nome do arquivo).
// ---------------------------------------------------------------------------------------------
(async () => {
  const START = "2026-01-01", END = "2026-08-24";   // ajuste aqui (AAAA-MM-DD); a LME guarda ~5 anos
  const IDS = {
    "Aluminium":       "dddbc815-1a81-4f35-beed-6a193f4c946a",
    "Copper":          "39fabad0-95ca-491b-a733-bcef31818b16",
    "Zinc":            "1a1aca59-3032-4ea6-b22b-18b151514b84",
    "Nickel":          "0ab0e715-84cd-41d1-8318-a96070917a43",
    "Lead":            "9f2cf5c9-855d-4f68-939a-387babebe11f",
    "Tin":             "707be4f9-a4f5-4fe3-8f5b-7bd2886f58e7",
    "Cobalt":          "b99baa21-8602-430f-a8dd-e99ded8519e5",
    "Aluminium Alloy": "e3f754a5-8e70-4229-9bf1-32d2c99d2751",
    "NASAAC":          "99f64f4c-d8d2-46a9-a623-34cf01f8395f",
  };
  for (const [metal, id] of Object.entries(IDS)) {
    const r = await fetch(`/api/trading-data/chart-data?datasourceId=${id}&startDate=${START}&endDate=${END}`);
    const t = await r.text();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([t], { type: "application/json" }));
    a.download = `${metal.replace(" ", "_")}_${START}_${END}.json`;
    a.click();
    await new Promise(res => setTimeout(res, 800)); // evita que o navegador bloqueie múltiplos downloads
  }
  console.log("ok — arquivos baixados; agora: python scripts/update_csv.py ~/Downloads/*_" + START + "_" + END + ".json");
})();

// ---------------------------------------------------------------------------------------------
// STOCKS — estoque diário (abertura = fechamento de 2 dias úteis antes), 5 pregões de look-back por metal.
// Cole no console em qualquer página da LME. Baixa lme_stocks_<data>.json → python scripts/update_stocks.py arquivo.json
// Histórico oficial: relatório mensal "Stocks Summary" (xlsx) → python scripts/update_stocks.py --xlsx stocks-<mes>-<ano>.xlsx
// ---------------------------------------------------------------------------------------------
(async () => {
  const IDS = {
    "Aluminium":       "f643f49a-034b-47d7-8c89-7c1e108a60b8",
    "Copper":          "1827b7da-5890-4dde-9fbc-c64d358e6ef6",
    "Zinc":            "dbb69b9e-b839-48b7-b242-71fd443f8992",
    "Nickel":          "69812b2e-be24-4521-a076-5c3a059076d5",
    "Lead":            "db836c8f-68bf-4186-b07e-0a0e22f13d55",
    "Tin":             "968ccd34-c7c4-4ab1-8fd6-2e9cb00f6814",
    "Cobalt":          "35ade05b-ccfb-4aa5-84be-5ce2cdbc6d36",
    "Aluminium Alloy": "8d737f46-cd3d-465c-8828-efd59984cd70",
    "NASAAC":          "99c1363c-536c-43b7-b140-1f687829bfcf",
  };
  const iso = d => d.toISOString().slice(0, 10);
  const bizBack = (d, n) => { const x = new Date(d + "T00:00:00Z"); while (n > 0) { x.setUTCDate(x.getUTCDate() - 1); if (x.getUTCDay() > 0 && x.getUTCDay() < 6) n--; } return iso(x); };
  const out = [];
  for (const [metal, id] of Object.entries(IDS)) {
    const base = await (await fetch(`/api/trading-data/day-delayed?datasourceId=${id}`)).json();
    const d0 = base.DateOfData.slice(0, 10), lb = (base.LookbackDate || "").slice(0, 10);
    const days = [d0]; for (let i = 1; i <= 6; i++) { const d = bizBack(d0, i); if (lb && d < lb) break; days.push(d); }
    for (const d of days) {
      const j = d === d0 ? base : await (await fetch(`/api/trading-data/day-delayed?datasourceId=${id}&dateOfData=${d}`)).json();
      const g = t => { const r = (j.Rows || []).find(x => x.RowTitle.toLowerCase().startsWith(t)); return r ? +r.Values[0] : null; };
      if (g("opening") == null) continue;
      out.push({ metal, date: bizBack(d, 2), closing_stock_t: g("opening"), live_warrants_t: g("live"), cancelled_warrants_t: g("cancelled") });
    }
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out)], { type: "application/json" }));
  a.download = `lme_stocks_${iso(new Date())}.json`; a.click();
  console.log(out.length + " observações → python scripts/update_stocks.py " + a.download);
})();

// ---------------------------------------------------------------------------------------------
// COTR — último relatório semanal de cada metal (publicado às terças). Cole no console em qualquer página da LME.
// Baixa lme_cotr_<data>.json → python scripts/update_cotr.py arquivo.json
// (Alternativa: baixe o xlsx da página do metal e rode python scripts/update_cotr.py arquivo.xlsx)
// ---------------------------------------------------------------------------------------------
(async () => {
  const PAGES = { Aluminium: "aluminium", Copper: "copper", Zinc: "lme-zinc", Nickel: "lme-nickel", Lead: "lme-lead", Tin: "lme-tin" };
  const CATS = ["if", "fund", "ofi", "com"];
  async function inflate(u8) { const ds = new DecompressionStream("deflate-raw"); const w = ds.writable.getWriter(); w.write(u8); w.close(); return new Uint8Array(await new Response(ds.readable).arrayBuffer()); }
  function unzip(b) { const dv = new DataView(b.buffer, b.byteOffset, b.byteLength); let e = -1; for (let i = b.length - 22; i >= 0; i--) if (dv.getUint32(i, true) === 0x06054b50) { e = i; break; } const n = dv.getUint16(e + 10, true); let o = dv.getUint32(e + 16, true); const f = {}; for (let k = 0; k < n; k++) { const m = dv.getUint16(o + 10, true), cs = dv.getUint32(o + 20, true), nl = dv.getUint16(o + 28, true), el = dv.getUint16(o + 30, true), cl = dv.getUint16(o + 32, true), lh = dv.getUint32(o + 42, true); const name = new TextDecoder().decode(b.subarray(o + 46, o + 46 + nl)); const s = lh + 30 + dv.getUint16(lh + 26, true) + dv.getUint16(lh + 28, true); f[name] = { m, data: b.subarray(s, s + cs) }; o += 46 + nl + el + cl; } return f; }
  async function readXlsx(b) { const f = unzip(b); const td = new TextDecoder(); const get = async n => f[n] ? td.decode(f[n].m === 0 ? f[n].data : await inflate(f[n].data)) : ""; const ss = [...(await get("xl/sharedStrings.xml")).matchAll(/<(?:\w+:)?si>(.*?)<\/(?:\w+:)?si>/gs)].map(m => m[1].replace(/<[^>]+>/g, "")); const sx = await get(Object.keys(f).find(n => /^xl\/worksheets\/sheet[^\/]*\.xml$/.test(n))); const rows = {}; for (const m of sx.matchAll(/<(?:\w+:)?c r="([A-Z]+)(\d+)"([^>]*?)(?:\/>|>(.*?)<\/(?:\w+:)?c>)/gs)) { const vm = (m[4] || "").match(/<(?:\w+:)?v>(.*?)<\/(?:\w+:)?v>/s); let v = null; if (/t="s"/.test(m[3])) v = vm ? ss[+vm[1]] : null; else if (/t="str"/.test(m[3])) v = vm ? vm[1] : null; else v = vm ? +vm[1] : null; if (v != null && v !== "") (rows[+m[2]] ??= {})[m[1]] = v; } return rows; }
  const out = [];
  for (const [metal, page] of Object.entries(PAGES)) {
    const html = await (await fetch(`/market-data/reports-and-data/commitments-of-traders/${page}`)).text();
    const href = (html.match(/href="(\/-\/media\/files\/data\/cotrs\/[^"]+\.xlsx)"/) || [])[1];
    if (!href) { console.warn(metal + ": relatório xlsx não encontrado (os mais antigos são .xls — baixe e use update_cotr.py)"); continue; }
    const rows = await readXlsx(new Uint8Array(await (await fetch(href)).arrayBuffer()));
    const cols = ["D", "E", "F", "G", "H", "I", "J", "K"];
    CATS.forEach((cat, i) => out.push({ report_date: rows[3].A, metal, category: cat, long_lots: rows[12][cols[2 * i]] || 0, short_lots: rows[12][cols[2 * i + 1]] || 0, risk_reducing_long: rows[10][cols[2 * i]] || 0, risk_reducing_short: rows[10][cols[2 * i + 1]] || 0, participants: rows[20][cols[2 * i]] || "" }));
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out)], { type: "application/json" }));
  a.download = `lme_cotr_${new Date().toISOString().slice(0, 10)}.json`; a.click();
  console.log(out.length + " linhas → python scripts/update_cotr.py " + a.download);
})();
