"""Contrast check of every visible button in both colour themes (text against the background it sits on, alpha composited). Reports pairs below 3:1.

    python tools/dev/btncontrast.py [png_dir]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import devlib
from playwright.sync_api import sync_playwright

JS = """() => {
  const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return [0,0,0,0]; const p = m[1].split(',').map(x => parseFloat(x)); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const over = (f, b) => { const a = f[3]; return [f[0]*a + b[0]*(1-a), f[1]*a + b[1]*(1-a), f[2]*a + b[2]*(1-a), 1]; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }; return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]); };
  const bgOf = el => { const chain = []; for (let e = el; e; e = e.parentElement) { const cs = getComputedStyle(e); chain.push(parse(cs.backgroundColor)); if (cs.backgroundImage !== 'none') { const m = cs.backgroundImage.match(/rgba?\([^)]+\)/g); if (m) { const cols = m.map(parse); chain.pop(); chain.push([cols.reduce((s, c) => s + c[0], 0)/cols.length, cols.reduce((s, c) => s + c[1], 0)/cols.length, cols.reduce((s, c) => s + c[2], 0)/cols.length, cols.reduce((s, c) => s + c[3], 0)/cols.length]); } } }
    let b = parse(getComputedStyle(document.body).backgroundColor); if (b[3] === 0) b = [255,255,255,1]; for (let i = chain.length - 1; i >= 0; i--) b = over(chain[i], b); return b; };
  const out = [];
  document.querySelectorAll('button, .action-btn').forEach(el => {
    const r = el.getBoundingClientRect(); if (r.width < 8 || r.height < 8 || getComputedStyle(el).visibility === 'hidden') return;
    const t = (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40); if (!t) return;
    const fg = parse(getComputedStyle(el).color), bg = bgOf(el), f = over(fg, bg);
    const L1 = lum(f), L2 = lum(bg), ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    out.push([t, +ratio.toFixed(2), el.className.toString().slice(0, 40)]);
  });
  return out;
}"""
pngdir = sys.argv[1] if len(sys.argv) > 1 else ''
devlib.start_server()
bad = 0
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        for theme in ('light', 'dark'):
            ctx = b.new_context(viewport={'width': 1500, 'height': 1000})
            ctx.add_init_script("try{localStorage.setItem('aiq_seen_version','%s');localStorage.setItem('aiq_mock_mode','true');localStorage.setItem('aria_theme','%s')}catch(e){}" % (devlib.version(), theme))
            pg = ctx.new_page(); pg.goto(devlib.URL)
            pg.wait_for_function('window.state && state.systems && state.systems.length > 5', timeout=180000)
            pg.wait_for_timeout(6000)
            pg.evaluate("(()=>{const m=document.getElementById('whatsNewModal'); if(m) m.remove(); try{setTheme('%s')}catch(e){}})()" % theme)
            for page in ('settings', 'overview', 'tam', 'sam', 'csm', 'plan', 'tracker', 'success'):
                try:
                    pg.evaluate("(p)=>{ try{ if (typeof switchTab==='function') switchTab(p); else if (typeof showTab==='function') showTab(p); }catch(e){} }", page)
                except Exception:
                    pass
                pg.wait_for_timeout(1500)
                rows = pg.evaluate(JS)
                for t, r, c in rows:
                    if r < 3:
                        bad += 1
                        print(f'{theme:5s} {page:10s} {r:5.2f}  {t!r}  [{c}]')
                if pngdir:
                    os.makedirs(pngdir, exist_ok=True)
                    pg.screenshot(path=os.path.join(pngdir, f'{theme}-{page}.png'))
            ctx.close()
        b.close()
finally:
    devlib.stop_server()
print('button/background pairs below 3:1:', bad)
sys.exit(1 if bad else 0)
