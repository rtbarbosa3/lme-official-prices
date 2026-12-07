/* Exportação por caixa (PDF via impressão; PNG via html-to-image) e da página inteira.
   Uso: setupExport({ product: 'StoneX Metais & Câmbio', sources: 'Fonte: …', selector: 'main section' | 'main .card' }) */
window.setupExport = function (opts) {
  const product = opts.product || 'StoneX Metais & Câmbio';
  const today = new Date().toLocaleDateString('pt-BR');
  const footText = product + ' · ' + (opts.sources || '') + ' · gerado em ' + today;
  const LOGO = opts.logo || 'assets/stonex-logo-dark.png';
  const slug = s => (s || 'caixa').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 50);
  const pageSlug = slug(document.title.replace(/^StoneX\s*\|\s*/, '').split('—')[0]);
  const stamp = new Date().toISOString().slice(0, 10);

  function makeBtn(label, title, onClick) {
    const b = document.createElement('button'); b.className = 'xbtn'; b.textContent = label; b.title = title; b.onclick = onClick;
    b.style.cssText = 'position:static;top:auto;right:auto'; return b;
  }
  function note(sec, msg) {
    let n = sec.querySelector('.xnote'); if (!n) { n = document.createElement('div'); n.className = 'xnote'; sec.appendChild(n); }
    n.textContent = msg; setTimeout(() => n.remove(), 6000);
  }
  async function exportPng(sec, name) {
    if (!window.htmlToImage) { note(sec, 'Exportação de imagem indisponível sem conexão (biblioteca não carregada).'); return; }
    const head = document.createElement('div'); head.className = 'imghead';
    head.innerHTML = '<img src="' + LOGO + '" alt="StoneX"><span>' + product + ' · ' + today + '</span>';
    sec.classList.add('exporting'); document.body.classList.add('exporting'); sec.prepend(head);
    try {
      const bg = getComputedStyle(document.documentElement).getPropertyValue('--surface-1').trim() || '#ffffff';
      const dataUrl = await window.htmlToImage.toPng(sec, { pixelRatio: 2, backgroundColor: bg, cacheBust: true });
      const a = document.createElement('a'); a.href = dataUrl; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    } catch (e) {
      console.error(e); note(sec, 'Não foi possível gerar a imagem: ' + (e && e.message ? e.message : e));
    } finally {
      head.remove(); sec.classList.remove('exporting'); document.body.classList.remove('exporting');
    }
  }
  function exportPdf(sec) {
    document.body.classList.add('print-one'); sec.classList.add('print-target'); window.print();
  }
  window.addEventListener('afterprint', () => {
    document.body.classList.remove('print-one');
    document.querySelectorAll('.print-target').forEach(e => e.classList.remove('print-target'));
  });

  document.querySelectorAll(opts.selector || 'main section').forEach((sec, i) => {
    if (sec.querySelector('.xbtn')) return;
    const h = sec.querySelector('h2'); const name = 'StoneX_' + pageSlug + '_' + slug(h ? h.textContent : 'caixa_' + (i + 1)) + '_' + stamp + '.png';
    const wrap = document.createElement('div'); wrap.className = 'xwrap';
    wrap.style.cssText = 'position:absolute;top:12px;right:14px;display:flex;gap:6px;z-index:2';
    wrap.appendChild(makeBtn('Exportar PNG', 'Baixa esta caixa como imagem (PNG, alta resolução)', () => exportPng(sec, name)));
    wrap.appendChild(makeBtn('Exportar PDF', 'Abre a impressão só desta caixa; escolha "Salvar como PDF"', () => exportPdf(sec)));
    sec.prepend(wrap);
    const f = document.createElement('div'); f.className = 'printfoot';
    f.innerHTML = '<img src="' + LOGO + '" alt="StoneX">' + footText; sec.appendChild(f);
  });
  const all = document.getElementById('xall'); if (all) all.onclick = () => window.print();
};
