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
