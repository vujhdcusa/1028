"""「按了看不到」實點檢查（12-01）：
- 同一頁的 #錨點連結：真的點下去，看目的地有沒有出現在畫面上（不在關著的 details、不是隱藏、在可視範圍內）。
- 跳到別頁 #錨點（像導師按「看全文」跳學生頁 #autobiography）：直接打開那個網址，看目的地有沒有出現在畫面上。
用法：python anchor_check.py --base ... --report .../report.json --out .../anchors
"""
import argparse, json, os
from collections import defaultdict
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright

ACCOUNTS = {"student": ("111534903", "/login"), "student2": ("113534901", "/login"), "teacher": ("teacher01", "/staff/login"),
            "chief": ("chief01", "/staff/login"), "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login")}

STATE_JS = r"""(hash) => {
  let t = null; try { t = document.getElementById(decodeURIComponent(hash.slice(1))); } catch (e) {}
  if (!t) return {ok: false, why: ['找不到目的地']};
  const label = el => (el.id ? '#' + el.id : '') + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/)[0] : '') || el.tagName.toLowerCase();
  const why = [];
  for (let n = t; n && n !== document.body; n = n.parentElement) {
    if (n.tagName === 'DETAILS' && !n.open && !(n.firstElementChild && n.firstElementChild.contains(t))) why.push('收在關著的 details ' + label(n));
    const s = getComputedStyle(n);
    if (n.hidden || s.display === 'none') why.push('被隱藏 ' + label(n));
    if (s.visibility === 'hidden') why.push('看不見 ' + label(n));
    if (n !== t && /(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 24 && n.clientHeight > 80 && !/sidebar__scroll/.test(n.className)) {
      const r = t.getBoundingClientRect(), b = n.getBoundingClientRect(); if (r.top > b.bottom || r.bottom < b.top) why.push('在小捲動框裡看不到 ' + label(n)); }
  }
  const r = t.getBoundingClientRect();
  if (!why.length && (r.height === 0 && r.width === 0)) why.push('大小是 0');
  if (!why.length && (r.top > innerHeight - 20 || r.bottom < 0)) why.push(`沒捲到（目的地在 ${Math.round(r.top)}px，畫面高 ${innerHeight}）`);
  return {ok: why.length === 0, why: why.slice(0, 3), text: (t.innerText || '').trim().slice(0, 20)};
}"""


def login(page, base, role):
    user, portal = ACCOUNTS[role]
    page.goto(base + portal)
    tok = page.locator("input[name=csrf_token]").first.get_attribute("value")
    page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--report", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = json.loads(Path(a.report).read_text(encoding="utf-8"))["rows"]
    same = defaultdict(set); cross = defaultdict(set)
    for r in rows:
        if r.get("role") not in ACCOUNTS or "error" in r:
            continue
        w = r["width"]
        if w == 768:
            continue
        for x in r.get("anchorIssues", []):
            if x["why"] != ["找不到目的地"] or True:
                same[(r["role"], w)].add((r["path"], x["hash"], x["link"]))
        for h in r.get("hashLinks", []):
            cross[(r["role"], w)].add((h, r["path"]))
    out = Path(a.out); (out / "shots").mkdir(parents=True, exist_ok=True)
    found, tried = [], 0
    with sync_playwright() as p:
        b = p.chromium.launch()
        for key in sorted(set(same) | set(cross)):
            role, w = key
            ctx = b.new_context(viewport={"width": w, "height": 812 if w < 800 else 800}, is_mobile=w < 768, has_touch=w < 1024, locale="zh-TW")
            pg = ctx.new_page(); login(pg, a.base, role)
            for path, hsh, text in sorted(same.get(key, ())):
                tried += 1
                try:
                    pg.goto(a.base + path, wait_until="load"); pg.wait_for_timeout(400)
                    loc = pg.locator(f'a[href$="{hsh}"]').filter(visible=True).first
                    if loc.count() == 0:
                        continue
                    loc.click(timeout=3000); pg.wait_for_timeout(900)
                    st = pg.evaluate(STATE_JS, hsh)
                except Exception as exc:
                    st = {"ok": False, "why": ["點不下去：" + str(exc)[:80]]}
                if not st["ok"]:
                    shot = out / "shots" / f"A{len(found):03d}_{role}_{w}.png"; pg.screenshot(path=str(shot))
                    found.append({"role": role, "w": w, "from": path, "link": text, "to": path + hsh, "why": st["why"], "shot": str(shot)})
            done = set()
            for url, src in sorted(cross.get(key, ())):
                if url in done:
                    continue
                done.add(url); tried += 1
                hsh = "#" + url.split("#", 1)[1]
                try:
                    pg.goto(a.base + url, wait_until="load"); pg.wait_for_timeout(1000)
                    st = pg.evaluate(STATE_JS, hsh)
                except Exception as exc:
                    st = {"ok": False, "why": ["開不了：" + str(exc)[:80]]}
                if not st["ok"]:
                    shot = out / "shots" / f"A{len(found):03d}_{role}_{w}.png"; pg.screenshot(path=str(shot))
                    found.append({"role": role, "w": w, "from": src, "link": "", "to": url, "why": st["why"], "shot": str(shot)})
            print(role, w, "累計可疑", len(found), flush=True)
            ctx.close()
        b.close()
    (out / "anchors.json").write_text(json.dumps({"tried": tried, "found": found}, ensure_ascii=False, indent=1), encoding="utf-8")
    L = ["# 按了看不到（實點）", "", f"試了 {tried} 個錨點連結，可疑 {len(found)} 個。", "", "| 身分 | 寬 | 從哪頁 | 連結 | 目的地 | 原因 | 截圖 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for f in found:
        L.append(f"| {f['role']} | {f['w']} | `{f['from'][:45]}` | {f['link']} | `{f['to'][:60]}` | {'；'.join(f['why'])} | {Path(f['shot']).name} |")
    (out / "按了看不到.md").write_text("\n".join(L), encoding="utf-8")
    print(f"完成：試 {tried}、可疑 {len(found)}")


if __name__ == "__main__":
    main()
