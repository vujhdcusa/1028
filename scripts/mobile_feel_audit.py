"""手機、平板「手感」巡檢（2026-11-30 使用者：上下滑會不會卡頓破圖、打開鍵盤會不會擋住或關不掉）。

只讀不改：只開頁面、捲動、點輸入框，不送出任何表單（登入除外）。
用 Playwright 模擬四種裝置：iPhone、iPad 用 WebKit（Safari 核心），安卓手機、平板用 Chromium（Chrome 核心）。
**這是模擬，不是真機**：無頭瀏覽器沒有真的顯示卡與螢幕鍵盤，卡頓只能當相對比較；鍵盤用「把可視高度縮成約 55%」模擬。

用法（在專案根目錄）：
  .venv\\Scripts\\python.exe scripts\\mobile_feel_audit.py --base http://127.0.0.1:5112 --out instance\\feel-audit\\2026-11-30
  --roles student,teacher   --max-pages 20   --devices iphone,android
輸出：report.json、手感發現.md、shots\\（只拍有問題的那一刻）
"""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urljoin, urlparse

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright  # noqa: E402

ACCOUNTS = {  # 展示帳號（假資料，密碼公開於登入頁）
    "student": ("111534903", "/login", "/student/dashboard"),
    "teacher": ("teacher01", "/staff/login", "/teacher/dashboard"),
    "chief": ("chief01", "/staff/login", "/staff/dashboard"),
    "staff": ("staff01", "/staff/login", "/staff/dashboard"),
    "admin": ("admin", "/admin/login", "/admin/dashboard"),
}
DEVICES = {  # 名稱: (Playwright 裝置, 瀏覽器)
    "iphone": ("iPhone 13", "webkit"),
    "ipad": ("iPad Mini", "webkit"),
    "android": ("Pixel 7", "chromium"),
    "android-tab": ("Galaxy Tab S4", "chromium"),
}
SKIP = ("logout", "/download", "/export", ".docx", ".zip", ".xlsx", ".pdf", "/static/", "javascript:", "mailto:", "/auth/google")

# 在頁面裡用固定速度捲到底再捲回來，記錄每一格畫面的間隔
SCROLL_JS = """async () => {
  const gaps = []; let last = performance.now();
  const shifts = []; let longTasks = 0;
  try { new PerformanceObserver(l => l.getEntries().forEach(e => { if (!e.hadRecentInput) shifts.push(e.value); })).observe({type: 'layout-shift', buffered: false}); } catch (e) {}
  try { new PerformanceObserver(l => { longTasks += l.getEntries().length; }).observe({type: 'longtask', buffered: false}); } catch (e) {}
  const fixedBefore = [...document.querySelectorAll('body *')].filter(el => { const p = getComputedStyle(el).position; return p === 'fixed' || p === 'sticky'; })
    .map(el => ({el, top: Math.round(el.getBoundingClientRect().top)}));
  const max = Math.max(0, document.documentElement.scrollHeight - innerHeight);
  const speed = 2.2;  // 每毫秒捲幾 px，約等於手指正常滑
  const run = (to) => new Promise(res => {
    const from = scrollY, dir = Math.sign(to - from); let t0 = null;
    const step = (now) => {
      gaps.push(now - last); last = now;
      if (t0 === null) t0 = now;
      const y = from + dir * (now - t0) * speed;
      if ((dir > 0 && y >= to) || (dir < 0 && y <= to) || dir === 0) { scrollTo(0, to); res(); return; }
      scrollTo(0, y); requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
  await run(Math.min(max, 6000)); await new Promise(r => setTimeout(r, 150)); await run(0);
  await new Promise(r => setTimeout(r, 250));
  const moved = fixedBefore.filter(f => document.contains(f.el) && Math.abs(Math.round(f.el.getBoundingClientRect().top) - f.top) > 2)
    .map(f => (f.el.className && f.el.className.toString ? '.' + f.el.className.toString().trim().split(/\\s+/).slice(0,2).join('.') : f.el.tagName) + `(${f.top}→${Math.round(f.el.getBoundingClientRect().top)})`);
  const g = gaps.slice(2);
  const blur = [...document.querySelectorAll('body *')].filter(el => { const s = getComputedStyle(el); return (s.backdropFilter && s.backdropFilter !== 'none') || (s.webkitBackdropFilter && s.webkitBackdropFilter !== 'none'); }).length;
  return {frames: g.length, slow: g.filter(x => x > 34).length, worst: Math.round(Math.max(0, ...g)), shift: Math.round(shifts.reduce((a, b) => a + b, 0) * 1000) / 1000,
          longTasks, moved, blur, nodes: document.getElementsByTagName('*').length, hOverflow: document.documentElement.scrollWidth - innerWidth};
}"""

INPUTS_JS = """() => [...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=submit]):not([type=button]):not([type=range]):not([type=color]), textarea, [contenteditable=true]')]
  .filter(el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 20 && r.height > 10 && s.visibility !== 'hidden' && s.display !== 'none' && !el.disabled && !el.readOnly; })
  .slice(0, 3).map((el, i) => { el.setAttribute('data-feel-i', i); const s = getComputedStyle(el);
    return {i, tag: el.tagName.toLowerCase(), type: el.type || '', name: el.name || el.id || el.placeholder || '', font: parseFloat(s.fontSize), inputmode: el.getAttribute('inputmode') || '', enterkeyhint: el.getAttribute('enterkeyhint') || ''}; })"""

KEYBOARD_JS = """(i) => {
  const el = document.querySelector(`[data-feel-i="${i}"]`); if (!el) return null;
  el.scrollIntoView({block: 'center'});
  const r = el.getBoundingClientRect(); const cx = r.left + Math.min(r.width / 2, 40), cy = r.top + Math.min(r.height / 2, 14);
  const visible = r.top >= 0 && r.bottom <= innerHeight;
  const hit = document.elementFromPoint(cx, cy);
  const covered = !!hit && !(hit === el || el.contains(hit) || hit.contains(el) || (el.labels && [...el.labels].some(l => l.contains(hit))));
  const coverName = covered && hit ? (hit.className && hit.className.toString ? '.' + hit.className.toString().trim().split(/\\s+/).slice(0,2).join('.') : hit.tagName) : '';
  const bottomFixed = [...document.querySelectorAll('body *')].filter(x => { const s = getComputedStyle(x); if (s.position !== 'fixed' || s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
    const b = x.getBoundingClientRect(); return b.height > 20 && b.bottom > innerHeight - 4 && b.top < innerHeight && b.width > innerWidth * 0.3; })
    .map(x => ({n: x.className && x.className.toString ? '.' + x.className.toString().trim().split(/\\s+/)[0] : x.tagName, h: Math.round(x.getBoundingClientRect().height)}));
  return {visible, covered, coverName, bottomFixed, focused: document.activeElement === el, vh: innerHeight};
}"""


def login(page, base, role):
    user, portal, home = ACCOUNTS[role]
    page.goto(base + portal, wait_until="domcontentloaded")
    token = page.locator("input[name=csrf_token]").first.get_attribute("value")
    res = page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": token or ""})
    return res.ok


def collect_pages(page, base, role, max_pages):
    home = ACCOUNTS[role][2]
    page.goto(base + home, wait_until="domcontentloaded")
    hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
    seen, out = set(), [home]
    for h in hrefs:
        if not h or any(s in h for s in SKIP):
            continue
        u = urlparse(urljoin(base + "/", h))
        if u.netloc != urlparse(base).netloc:
            continue
        path = u.path + (("?" + u.query) if u.query else "")
        if path in seen or path == home or "#" in h and u.path == urlparse(base + home).path:
            continue
        seen.add(path)
        out.append(path)
    return out[:max_pages]


def blank_tap(page, info, has_touch):
    """點畫面上不是輸入框的地方（頁面大標題），看鍵盤（焦點）會不會收起來。"""
    box = page.evaluate("""() => { const h = document.querySelector('main h1, h1, main h2'); if (!h) return null; const r = h.getBoundingClientRect();
        return r.bottom > 0 && r.top < innerHeight ? {x: r.left + Math.min(r.width, 200) / 2, y: r.top + r.height / 2} : null; }""")
    if not box:
        page.evaluate("scrollTo(0, 0)")
        box = page.evaluate("""() => { const h = document.querySelector('main h1, h1'); if (!h) return null; const r = h.getBoundingClientRect(); return {x: r.left + 10, y: r.top + r.height / 2}; }""")
    if not box:
        return None
    if has_touch:
        page.touchscreen.tap(box["x"], box["y"])
    else:
        page.mouse.click(box["x"], box["y"])
    page.wait_for_timeout(120)
    return page.evaluate("(i) => document.activeElement !== document.querySelector(`[data-feel-i=\"${i}\"]`)", info["i"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--roles", default="student,teacher,chief,staff,admin")
    ap.add_argument("--devices", default="iphone,ipad,android,android-tab")
    ap.add_argument("--max-pages", type=int, default=18)
    args = ap.parse_args()
    out = Path(args.out)
    (out / "shots").mkdir(parents=True, exist_ok=True)
    rows = []
    with sync_playwright() as pw:
        for dname in args.devices.split(","):
            dev_name, engine = DEVICES[dname]
            browser = getattr(pw, engine).launch()
            desc = dict(pw.devices[dev_name])
            desc.pop("default_browser_type", None)
            for role in args.roles.split(","):
                ctx = browser.new_context(**desc, locale="zh-TW")
                page = ctx.new_page()
                if not login(page, args.base, role):
                    print(f"{dname} {role} 登入失敗")
                    ctx.close()
                    continue
                pages = collect_pages(page, args.base, role, args.max_pages)
                print(f"== {dname}（{engine}）{role}：{len(pages)} 頁")
                base_vp = desc["viewport"]
                for path in pages:
                    row = {"device": dname, "engine": engine, "role": role, "path": path}
                    try:
                        page.set_viewport_size(base_vp)
                        page.goto(args.base + path, wait_until="load", timeout=30000)
                        page.wait_for_timeout(400)
                        row["scroll"] = page.evaluate(SCROLL_JS)
                        row["inputs"] = page.evaluate(INPUTS_JS)
                        row["keyboard"] = []
                        for info in row["inputs"]:
                            page.evaluate("scrollTo(0, 0)")
                            page.focus(f'[data-feel-i="{info["i"]}"]')
                            page.set_viewport_size({"width": base_vp["width"], "height": int(base_vp["height"] * 0.55)})
                            page.wait_for_timeout(250)
                            k = page.evaluate(KEYBOARD_JS, info["i"]) or {}
                            if k.get("covered") or not k.get("visible", True):
                                shot = out / "shots" / f"{dname}_{role}_{len(rows):03d}_{info['i']}.png"
                                page.screenshot(path=str(shot))
                                k["shot"] = str(shot)
                            k["dismissed"] = blank_tap(page, info, desc.get("has_touch", False))
                            page.set_viewport_size(base_vp)
                            page.wait_for_timeout(120)
                            row["keyboard"].append({**info, **k})
                    except Exception as exc:  # 單頁失敗不影響其他頁
                        row["error"] = str(exc)[:200]
                    rows.append(row)
                    s = row.get("scroll", {})
                    print(f"  {path[:60]:60} 慢格 {s.get('slow', '-')}/{s.get('frames', '-')} 最久 {s.get('worst', '-')}ms 位移 {s.get('shift', '-')} 輸入框 {len(row.get('inputs', []))}")
                ctx.close()
            browser.close()
    (out / "report.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    write_summary(rows, out)


def write_summary(rows, out):
    L = ["# 手機、平板手感巡檢（模擬，不是真機）", "",
         "- 卡頓：固定速度捲到底再捲回，畫面一格超過 34ms（低於 30 格／秒）算「慢格」。無頭瀏覽器沒有顯示卡，只當相對比較。",
         "- 位移：捲動中版面跳動的累計量（只有 Chromium 量得到；0.1 以上算明顯）。",
         "- 鍵盤：點進輸入框後把可視高度縮成 55%，看輸入框有沒有被擋、底部列是不是還佔著空間、點旁邊能不能收起鍵盤。",
         "- iOS 放大：輸入框字小於 16px，iPhone 點進去會自動放大畫面、打完字不會縮回來。", ""]
    L.append("## 卡頓與破圖（依慢格比例排序）\n\n| 裝置 | 身分 | 頁 | 慢格 | 最久一格 | 版面位移 | 捲動後跑位的固定元件 | 毛玻璃元件數 | 左右超出 |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    sc = [r for r in rows if r.get("scroll")]
    sc.sort(key=lambda r: -(r["scroll"]["slow"] / max(1, r["scroll"]["frames"])))
    for r in sc[:40]:
        s = r["scroll"]
        L.append(f"| {r['device']} | {r['role']} | `{r['path'][:60]}` | {s['slow']}/{s['frames']} | {s['worst']}ms | {s['shift']} | {'、'.join(s['moved'][:3]) or '—'} | {s['blur']} | {s['hOverflow']} |")
    L.append("\n## 鍵盤問題\n\n| 裝置 | 身分 | 頁 | 輸入框 | 字級 | 被擋住 | 看不到 | 鍵盤開時底部固定元件 | 點旁邊能收起 |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        for k in r.get("keyboard", []):
            bad = k.get("covered") or not k.get("visible", True) or k.get("bottomFixed") or k.get("dismissed") is False or (r["engine"] == "webkit" and k["font"] < 16)
            if bad:
                bf = "、".join(f"{b['n']}({b['h']}px)" for b in k.get("bottomFixed", [])) or "—"
                L.append(f"| {r['device']} | {r['role']} | `{r['path'][:50]}` | {k['tag']} {k['name'][:16]} | {k['font']:.0f}px | {'是 ' + k.get('coverName', '') if k.get('covered') else ''} | {'是' if not k.get('visible', True) else ''} | {bf} | {'否' if k.get('dismissed') is False else ('—' if k.get('dismissed') is None else '可')} |")
    err = [r for r in rows if r.get("error")]
    if err:
        L.append("\n## 打不開或量測失敗\n")
        L += [f"- {r['device']} {r['role']} `{r['path']}`：{r['error']}" for r in err]
    (out / "手感發現.md").write_text("\n".join(L), encoding="utf-8")
    print("完成：", out / "手感發現.md")


if __name__ == "__main__":
    main()
