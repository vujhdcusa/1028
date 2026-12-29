"""圖示對齊檢查（12-01）：只比「圖示在文字左邊或右邊、同一列」的按鈕與選單項（上下疊的底部列不算），
看圖示和文字的垂直中心差；只有圖示的按鈕看圖示在不在正中間。側欄（含滑過才出現的鉛筆）會先把滑鼠移上去再量。
"""
import json, os, sys
from collections import defaultdict
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright
ACCOUNTS = {"student": ("111534903", "/login"), "teacher": ("teacher01", "/staff/login"), "chief": ("chief01", "/staff/login"),
            "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login")}
JS = r"""() => {
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > .05; };
  const nm = el => (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : el.tagName.toLowerCase());
  const out = [];
  for (const host of document.querySelectorAll('a, button, summary, label')) {
    if (!vis(host)) continue;
    const icons = [...host.querySelectorAll('svg, img, i, [class*=icon]')].filter(i => vis(i) && i.getBoundingClientRect().width >= 8 && i.getBoundingClientRect().width <= 48 && !i.closest('svg svg'));
    if (!icons.length) continue;
    const icon = icons[0]; const ir = icon.getBoundingClientRect(); const hr = host.getBoundingClientRect();
    const walker = document.createTreeWalker(host, NodeFilter.SHOW_TEXT, {acceptNode: n => n.textContent.trim() && !icon.contains(n.parentNode) && vis(n.parentElement) ? 1 : 2});
    const tn = walker.nextNode();
    if (!tn) {
      if (hr.width > 72 || hr.height > 72) continue;
      const dx = (ir.left + ir.width / 2) - (hr.left + hr.width / 2), dy = (ir.top + ir.height / 2) - (hr.top + hr.height / 2);
      if (Math.abs(dx) > 2.5 || Math.abs(dy) > 2.5) out.push({el: nm(host), label: host.getAttribute('aria-label') || host.title || '', kind: '只有圖示，沒在正中間', dx: Math.round(dx), dy: Math.round(dy), x: hr.left, y: hr.top + scrollY});
      continue;
    }
    const range = document.createRange(); range.selectNodeContents(tn); const rects = range.getClientRects(); if (!rects.length) continue;
    const tr = rects[0];
    const side = ir.right <= tr.left + 2 || ir.left >= tr.right - 2;  // 左右並排
    const overlapY = Math.min(ir.bottom, tr.bottom) - Math.max(ir.top, tr.top);
    if (!side || overlapY < -2 || tr.height > 40) continue;
    const dy = (ir.top + ir.height / 2) - (tr.top + tr.height / 2);
    if (Math.abs(dy) > 2.5) out.push({el: nm(host), label: tn.textContent.trim().slice(0, 12), kind: '圖示和文字上下差', dy: Math.round(dy), x: hr.left, y: hr.top + scrollY});
  }
  return out;
}"""
HOVER_JS = r"""() => { const r = []; document.querySelectorAll('.sidebar__rename-btn').forEach(b => { const p = b.parentElement; const s = getComputedStyle(b); r.push(1); }); return r.length; }"""


def login(page, base, role):
    user, portal = ACCOUNTS[role]
    page.goto(base + portal)
    tok = page.locator("input[name=csrf_token]").first.get_attribute("value")
    page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


base, report, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
rows = json.loads(report.read_text(encoding="utf-8"))["rows"]
pages = defaultdict(list)
for r in rows:
    if r.get("role") in ACCOUNTS and r["path"] not in pages[r["role"]] and "error" not in r:
        pages[r["role"]].append(r["path"])
found = defaultdict(lambda: {"pages": set()})
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    for role, paths in pages.items():
        for w in (1280, 375):
            ctx = b.new_context(viewport={"width": w, "height": 800}, is_mobile=w < 768, has_touch=w < 1024, locale="zh-TW")
            pg = ctx.new_page(); login(pg, base, role)
            for path in paths:
                try:
                    pg.goto(base + path, wait_until="load"); pg.wait_for_timeout(300)
                    items = pg.evaluate(JS)
                    if w == 1280:  # 側欄：滑過一項，讓鉛筆出現再量
                        link = pg.locator("#staff-sidebar .sidebar__link").first
                        if link.count():
                            link.hover(); pg.wait_for_timeout(250); items += pg.evaluate(JS)
                except Exception:
                    continue
                for it in items:
                    key = (role, w, it["el"], it["kind"], it.get("dy"), it.get("dx"))
                    f = found[key]; f.update(it); f["pages"].add(path)
                    if "shot" not in f:
                        f["shot"] = str(out / f"I{len(found):03d}_{role}_{w}.png")
                        try:
                            pg.screenshot(path=f["shot"], clip={"x": max(0, it["x"] - 20), "y": max(0, it["y"] - 20 - pg.evaluate("scrollY")), "width": 360, "height": 90})
                        except Exception:
                            f["shot"] = ""
            print(role, w, len(found), flush=True)
            ctx.close()
    b.close()
L = ["# 圖示對齊檢查", "", f"不同的對不齊樣子 {len(found)} 種（同一元件在多頁只算一次）。", "", "| 身分 | 寬 | 元件 | 文字 | 情形 | 差幾 px | 頁數 | 例頁 | 截圖 |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
for (role, w, el, kind, dy, dx), f in sorted(found.items(), key=lambda kv: -len(kv[1]["pages"])):
    L.append(f"| {role} | {w} | `{el}` | {f.get('label', '')} | {kind} | 上下 {dy}{'、左右 ' + str(dx) if dx is not None else ''} | {len(f['pages'])} | `{sorted(f['pages'])[0][:40]}` | {Path(f['shot']).name if f['shot'] else ''} |")
(out / "圖示對齊.md").write_text("\n".join(L), encoding="utf-8")
print("完成", len(found))
