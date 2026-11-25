"""報告前的「按得到、圖不破、點了不壞」檢查（只讀：只開頁面、只用 GET 開連結，不送出任何表單）。

用法：
  python .claude/skills/ui-tester/scripts/click_smoke.py --base http://127.0.0.1:5071 --out instance/ui-audit/smoke
檢查：
  1. 破圖：<img> 沒載入成功（naturalWidth 為 0），或任何圖片／樣式／程式資源回應 4xx、5xx。
  2. 按不到：看得見的按鈕與連結，正中間那一點被別的元素蓋住。
  3. 點了壞掉：頁面上每個站內 GET 連結實際打開一次，回應 4xx、5xx 就列出來（登出、下載會略過下載內容只看狀態碼）。
  4. 主控台錯誤。
每個角色跑電腦 1280 與手機 375 兩種寬度。
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from ui_audit import ACCOUNTS, MUST, HOMES, SKIP, login  # noqa: E402

COVER_JS = r"""
() => {
  const out = [];
  const seen = new Set();
  for (const el of document.querySelectorAll('a[href], button, [role=button], summary, input[type=submit]')) {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    if (r.width < 4 || r.height < 4 || s.visibility === 'hidden' || s.display === 'none' || +s.opacity < .05) continue;
    if (r.bottom <= 0 || r.top >= innerHeight || r.right <= 0 || r.left >= innerWidth) continue;
    if (el.closest('[hidden], [aria-hidden=true]')) continue;
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    const hit = document.elementFromPoint(x, y);
    if (!hit || hit === el || el.contains(hit) || hit.contains(el)) continue;
    const label = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().slice(0, 20);
    const by = (hit.id ? '#' + hit.id : '') + (typeof hit.className === 'string' ? '.' + hit.className.trim().split(/\s+/).slice(0, 2).join('.') : hit.tagName);
    const key = label + '|' + by;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({label, by});
  }
  return out.slice(0, 12);
}
"""
IMG_JS = r"""
() => [...document.images].filter(i => i.complete && i.naturalWidth === 0 && i.getBoundingClientRect().width > 0)
  .map(i => i.getAttribute('src')).slice(0, 10)
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--roles", default="public,student,student2,teacher,chief,staff,admin")
    ap.add_argument("--max-links", type=int, default=400)
    a = ap.parse_args()
    if urlparse(a.base).port in (5013, 5019, 5021, 5031):
        sys.exit("不要在別人正在用的展示站上跑。")
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    host = urlparse(a.base).netloc
    problems = []
    checked_links = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for role in a.roles.split(","):
            pages = list(dict.fromkeys(HOMES[role] + [u for u in MUST.get(role.replace("student2", "student"), []) if "{program}" not in u]))
            for w, h in ((1280, 800), (375, 812)):
                ctx = browser.new_context(viewport={"width": w, "height": h}, is_mobile=w < 768, has_touch=w < 768, locale="zh-TW")
                page = ctx.new_page()
                errors, bad_res = [], []
                page.on("pageerror", lambda e: errors.append(str(e)[:150]))
                page.on("console", lambda m: errors.append(m.text[:150]) if m.type == "error" else None)
                page.on("response", lambda r: bad_res.append(f"{r.status} {urlparse(r.url).path}") if r.status >= 400 and urlparse(r.url).netloc == host and r.request.resource_type in ("image", "stylesheet", "script", "font") else None)
                login(page, a.base, role)
                if role.startswith("student"):
                    page.goto(a.base + "/student/targets")
                    ids = re.findall(r"/student/targets/(\d+)", page.content())
                    if ids:
                        pages += [f"/student/targets/{ids[0]}", f"/student/autobiography?program_id={ids[0]}"]
                for path in dict.fromkeys(pages):
                    errors.clear(); bad_res.clear()
                    try:
                        resp = page.goto(a.base + path, wait_until="load", timeout=30000)
                        page.wait_for_timeout(1200)
                    except Exception as exc:
                        problems.append({"role": role, "w": w, "path": path, "kind": "打不開", "detail": str(exc)[:150]})
                        continue
                    if resp and resp.status >= 400:
                        problems.append({"role": role, "w": w, "path": path, "kind": f"頁面 {resp.status}", "detail": ""})
                        continue
                    for b in page.evaluate(IMG_JS):
                        problems.append({"role": role, "w": w, "path": path, "kind": "破圖", "detail": b})
                    for r in dict.fromkeys(bad_res):
                        problems.append({"role": role, "w": w, "path": path, "kind": "資源載入失敗", "detail": r})
                    for c in page.evaluate(COVER_JS):
                        problems.append({"role": role, "w": w, "path": path, "kind": "按不到（被蓋住）", "detail": f"「{c['label']}」被 {c['by']} 蓋住"})
                    for e in dict.fromkeys(errors):
                        problems.append({"role": role, "w": w, "path": path, "kind": "主控台錯誤", "detail": e})
                    page.screenshot(path=str(out / f"{role}_{w}_{re.sub(r'[^A-Za-z0-9]+', '_', path)[:60]}.png"))
                    if w == 1280:
                        for href in page.eval_on_selector_all("a[href]", "els => els.map(a => a.getAttribute('href'))"):
                            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                                continue
                            u = urlparse(urljoin(page.url, href))
                            if u.netloc != host or "logout" in u.path:
                                continue
                            key = (role, u.path + ("?" + u.query if u.query else ""))
                            if key in checked_links or len(checked_links) >= a.max_links:
                                continue
                            try:
                                r = page.request.get(a.base + key[1], max_redirects=5, timeout=30000)
                                checked_links[key] = r.status
                                if r.status >= 400:
                                    problems.append({"role": role, "w": w, "path": path, "kind": f"連結 {r.status}", "detail": key[1]})
                            except Exception as exc:
                                checked_links[key] = "error"
                                problems.append({"role": role, "w": w, "path": path, "kind": "連結打不開", "detail": f"{key[1]} {str(exc)[:80]}"})
                    print(f"{role:8} {w} {path[:60]}", flush=True)
                ctx.close()
        browser.close()
    (out / "smoke.json").write_text(json.dumps({"problems": problems, "links_checked": len(checked_links)}, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# 報告前檢查：按得到、圖不破、點了不壞（{a.base}）", "",
             f"站內連結實際打開 {len(checked_links)} 個；問題 {len(problems)} 條。", "",
             "| 角色 | 寬 | 頁面 | 問題 | 細節 |", "| --- | --- | --- | --- | --- |"]
    lines += [f"| {x['role']} | {x['w']} | `{x['path'][:50]}` | {x['kind']} | {x['detail']} |" for x in problems]
    (out / "報告前檢查.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"完成：連結 {len(checked_links)} 個、問題 {len(problems)} 條 → {out / '報告前檢查.md'}")


if __name__ == "__main__":
    main()
