"""鍵盤打字手感檢查（12-01）：手機、平板點輸入框後，
1. 輸入框字小於 16px → iPhone 會自動放大畫面；
2. 鍵盤打開（可視高度縮成 55%，安卓的真實行為；iPhone 近似）時，輸入框被底部列、小助手圓鈕、我的檔案泡泡擋住；
3. 同一張表單的送出鈕捲到畫面內時，有沒有被固定元件蓋住；
4. 鍵盤開時底部固定元件還佔多少高度（越多可打字的空間越少）。
只點輸入框、不打字、不送出。這是模擬，不是真機。
"""
import argparse, json, os
from collections import defaultdict
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright

ACCOUNTS = {"student": ("111534903", "/login"), "student2": ("113534901", "/login"), "teacher": ("teacher01", "/staff/login"),
            "chief": ("chief01", "/staff/login"), "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login")}
DEVICES = {"iphone": ("iPhone 13", "webkit"), "ipad": ("iPad Mini", "webkit"), "android": ("Pixel 7", "chromium")}

INPUTS_JS = r"""() => [...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=submit]):not([type=button]):not([type=range]):not([type=color]), textarea, select, [contenteditable=true]')]
  .filter(el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 20 && r.height > 10 && s.visibility !== 'hidden' && s.display !== 'none' && !el.disabled && !el.readOnly && !el.closest('[hidden],dialog:not([open])'); })
  .slice(0, 4).map((el, i) => { el.setAttribute('data-kb-i', i); const s = getComputedStyle(el);
    return {i, tag: el.tagName.toLowerCase(), type: el.type || '', name: (el.labels && el.labels[0] ? el.labels[0].innerText.trim() : '') || el.getAttribute('aria-label') || el.placeholder || el.name || el.id || '', font: parseFloat(s.fontSize), inputmode: el.getAttribute('inputmode') || ''}; })"""

CHECK_JS = r"""(i) => {
  const el = document.querySelector(`[data-kb-i="${i}"]`); if (!el) return null;
  const nm = x => x ? ((typeof x.className === 'string' && x.className.trim()) ? '.' + x.className.trim().split(/\s+/).slice(0, 2).join('.') : x.tagName.toLowerCase()) : '';
  const coveredBy = (target) => { const r = target.getBoundingClientRect();
    for (const [fx, fy] of [[0.5, 0.5], [0.15, 0.5], [0.85, 0.5]]) {
      const x = r.left + r.width * fx, y = r.top + r.height * fy; if (y < 0 || y > innerHeight || x < 0 || x > innerWidth) continue;
      const hit = document.elementFromPoint(x, y);
      if (hit && !(hit === target || target.contains(hit) || hit.contains(target) || (target.labels && [...target.labels].some(l => l.contains(hit))))) {
        let n = hit; while (n && n !== document.body) { const p = getComputedStyle(n).position; if (p === 'fixed' || p === 'sticky') return nm(n); n = n.parentElement; }
      } }
    return ''; };
  const r = el.getBoundingClientRect();
  const out = {inView: r.top >= 0 && r.bottom <= innerHeight, cover: coveredBy(el), vh: innerHeight};
  out.bottomFixed = [...document.querySelectorAll('body *')].filter(x => { const s = getComputedStyle(x); if (s.position !== 'fixed' || s.display === 'none' || s.visibility === 'hidden' || +s.opacity < .05) return false;
    const b = x.getBoundingClientRect(); return b.height > 20 && b.bottom > innerHeight - 6 && b.top < innerHeight && b.top > innerHeight * 0.4; })
    .map(x => ({n: nm(x), h: Math.round(Math.min(x.getBoundingClientRect().height, innerHeight - x.getBoundingClientRect().top))}));
  const form = el.form || el.closest('form');
  const sub = form && [...form.querySelectorAll('button[type=submit], input[type=submit], button:not([type])')].find(b => b.getBoundingClientRect().width > 0);
  if (sub) { sub.scrollIntoView({block: 'nearest'}); out.submit = (sub.innerText || sub.value || '').trim().slice(0, 14); out.submitCover = coveredBy(sub);
    const sr = sub.getBoundingClientRect(); out.submitH = Math.round(sr.height); el.scrollIntoView({block: 'center'}); }
  return out;
}"""


def login(page, base, role):
    user, portal = ACCOUNTS[role]
    page.goto(base + portal)
    tok = page.locator("input[name=csrf_token]").first.get_attribute("value")
    page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--report", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--devices", default="iphone,ipad,android"); ap.add_argument("--roles", default="")
    a = ap.parse_args()
    rows = json.loads(Path(a.report).read_text(encoding="utf-8"))["rows"]
    pages = defaultdict(list)
    for r in rows:
        if r.get("role") in ACCOUNTS and r["path"] not in pages[r["role"]] and "error" not in r:
            pages[r["role"]].append(r["path"])
    pages["public"] = ["/login", "/staff/login", "/admin/login"]
    if a.roles:
        pages = {k: v for k, v in pages.items() if k in a.roles.split(",")}
    out = Path(a.out); (out / "shots").mkdir(parents=True, exist_ok=True)
    res, n_inputs, n_pages = [], 0, 0
    with sync_playwright() as p:
        for dev in a.devices.split(","):
            dname, engine = DEVICES[dev]
            spec = dict(p.devices[dname]); browser = getattr(p, engine).launch()
            for role, paths in pages.items():
                ctx = browser.new_context(**spec, locale="zh-TW"); pg = ctx.new_page()
                if role != "public":
                    login(pg, a.base, role)
                full = spec["viewport"]
                for path in paths:
                    try:
                        pg.set_viewport_size(full); pg.goto(a.base + path, wait_until="load", timeout=30000); pg.wait_for_timeout(400)
                        infos = pg.evaluate(INPUTS_JS)
                    except Exception:
                        continue
                    if not infos:
                        continue
                    n_pages += 1
                    for info in infos:
                        n_inputs += 1
                        try:
                            pg.set_viewport_size(full)
                            loc = pg.locator(f'[data-kb-i="{info["i"]}"]').first
                            loc.scroll_into_view_if_needed(timeout=2000)
                            loc.tap(timeout=2500) if spec.get("has_touch") else loc.click(timeout=2500)
                            pg.set_viewport_size({"width": full["width"], "height": int(full["height"] * 0.55)})
                            pg.wait_for_timeout(250)
                            pg.evaluate("(i) => document.querySelector(`[data-kb-i=\"${i}\"]`).scrollIntoView({block: 'center'})", info["i"])
                            pg.wait_for_timeout(150)
                            k = pg.evaluate(CHECK_JS, info["i"]) or {}
                        except Exception as exc:
                            k = {"error": str(exc)[:100]}
                        bad = []
                        if info["tag"] != "select" and info["font"] < 16 and dev == "iphone":
                            bad.append(f"字 {info['font']:.0f}px 會自動放大")
                        if k.get("cover"):
                            bad.append(f"輸入框被 {k['cover']} 擋住")
                        if k.get("submitCover"):
                            bad.append(f"送出鈕「{k.get('submit')}」被 {k['submitCover']} 擋住")
                        fixed_h = sum(f["h"] for f in k.get("bottomFixed", []))
                        if fixed_h > 0.25 * k.get("vh", 999):
                            bad.append(f"鍵盤開時底部固定元件佔 {fixed_h}px（可視 {k.get('vh')}px）：" + "、".join(f["n"] for f in k["bottomFixed"]))
                        if bad:
                            shot = out / "shots" / f"{dev}_{role}_{len(res):03d}.png"
                            try:
                                pg.screenshot(path=str(shot))
                            except Exception:
                                shot = ""
                            res.append({"dev": dev, "role": role, "path": path, "field": info["name"][:20], "font": info["font"], "bad": bad, "shot": str(shot)})
                        try:
                            pg.evaluate("document.activeElement && document.activeElement.blur()")
                        except Exception:
                            pass
                    print(dev, role, path[:60], flush=True)
                ctx.close()
            browser.close()
    (out / "keyboard.json").write_text(json.dumps({"pages": n_pages, "inputs": n_inputs, "issues": res}, ensure_ascii=False, indent=1), encoding="utf-8")
    L = ["# 鍵盤打字檢查", "", f"有輸入框的頁 {n_pages}（各裝置累計）、點了 {n_inputs} 個輸入框、有問題 {len(res)} 個。", "",
         "| 裝置 | 身分 | 頁 | 欄位 | 問題 | 截圖 |", "| --- | --- | --- | --- | --- | --- |"]
    for r in res:
        L.append(f"| {r['dev']} | {r['role']} | `{r['path'][:50]}` | {r['field']} | {'；'.join(r['bad'])} | {Path(r['shot']).name if r['shot'] else ''} |")
    (out / "鍵盤檢查.md").write_text("\n".join(L), encoding="utf-8")
    print(f"完成：{n_pages} 頁、{n_inputs} 個輸入框、{len(res)} 個問題")


if __name__ == "__main__":
    main()
