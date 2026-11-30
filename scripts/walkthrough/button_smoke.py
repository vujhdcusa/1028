"""功能按鈕實際點按檢查（12-01 使用者：「也要測有沒有功能按鈕是壞掉的」）。

對走查報告裡的每一頁：逐一點畫面上看得到的按鈕（button、[role=button]、summary、只有 # 的連結），
記錄點了之後：主控台錯誤、畫面有沒有任何變化（DOM 變動、網址、焦點、aria-expanded、捲動位置、開了對話框）。
「點了沒反應」與「點了報錯」列為可疑。會改資料或送出的按鈕（刪除、送出、送審、儲存、上傳、核准…）一律不點；
送出型按鈕（type=submit）也不點，只檢查它在不在、按不按得到。
用法：python button_smoke.py --base http://127.0.0.1:5121 --report instance/ui-audit/2026-12-01/report.json --out instance/ui-audit/2026-12-01/buttons
"""
import argparse, json, os, re
from collections import defaultdict
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright

ACCOUNTS = {"student": ("111534903", "/login"), "student2": ("113534901", "/login"), "teacher": ("teacher01", "/staff/login"),
            "chief": ("chief01", "/staff/login"), "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login")}
DANGER = re.compile(r"刪除|刪掉|移除|送出|送審|登出|撤回|儲存|存檔|存進|上傳|核准|退回|駁回|產生|生成|AI|封存|匯入|重設|發布|發佈|寄|通過|確認送|套用|清空|全部清除|還原|恢復預設|下載|匯出|打包|建立|新增帳號|停用|啟用|解鎖|鎖定|取消送審|更新|同步|開始辨識|辨識|整理|改密碼|密碼|綁定|登入|切換身分|切換成", re.I)

LIST_JS = r"""() => {
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > .05 && !el.closest('[hidden],[inert]'); };
  const out = []; let i = 0;
  for (const el of document.querySelectorAll('button, [role=button], summary, a[href="#"], a[href^="#"]:not([href="#main"]), [data-action]')) {
    if (!vis(el) || el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    if (el.matches('[type=submit], input[type=submit]') || (el.tagName === 'BUTTON' && !el.getAttribute('type') && el.form)) continue;
    if (el.closest('#staff-sidebar .sidebar__items, .sidebar__scroll')) continue;  // 側欄連結另外有連結檢查
    const t = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().replace(/\s+/g, ' ').slice(0, 24);
    el.setAttribute('data-smoke-i', i);
    out.push({i: i++, t, tag: el.tagName.toLowerCase(), cls: (typeof el.className === 'string' ? el.className.trim().split(/\s+/).slice(0, 2).join('.') : '')});
  }
  return out.slice(0, 40);
}"""

ARM_JS = r"""() => {
  window.__smk = {mut: 0};
  window.__smkObs && window.__smkObs.disconnect();
  window.__smkObs = new MutationObserver(l => { window.__smk.mut += l.length; });
  window.__smkObs.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
  const exp = [...document.querySelectorAll('[aria-expanded],details,dialog')].map(e => (e.getAttribute('aria-expanded') || '') + (e.open ? 'o' : ''));
  return {url: location.href, scroll: scrollY, focus: document.activeElement && document.activeElement.outerHTML.slice(0, 80), exp: exp.join(',')};
}"""
AFTER_JS = r"""() => {
  const exp = [...document.querySelectorAll('[aria-expanded],details,dialog')].map(e => (e.getAttribute('aria-expanded') || '') + (e.open ? 'o' : ''));
  return {url: location.href, scroll: scrollY, focus: document.activeElement && document.activeElement.outerHTML.slice(0, 80), exp: exp.join(','), mut: window.__smk ? window.__smk.mut : -1};
}"""


def login(page, base, role):
    user, portal = ACCOUNTS[role]
    page.goto(base + portal)
    tok = page.locator("input[name=csrf_token]").first.get_attribute("value")
    page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--report", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--widths", default="1280,375"); ap.add_argument("--roles", default="")
    a = ap.parse_args()
    rows = json.loads(Path(a.report).read_text(encoding="utf-8"))["rows"]
    pages = defaultdict(list)
    for r in rows:
        if r.get("role") in ACCOUNTS and r["path"] not in pages[r["role"]] and "error" not in r:
            pages[r["role"]].append(r["path"])
    if a.roles:
        pages = {k: v for k, v in pages.items() if k in a.roles.split(",")}
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    findings, clicked, skipped = [], 0, 0
    with sync_playwright() as p:
        for role, paths in pages.items():
            for w in [int(x) for x in a.widths.split(",")]:
              b = p.chromium.launch()  # 12-01：一個瀏覽器跑太久會當掉，每個身分×寬度重開一次
              try:
                ctx = b.new_context(viewport={"width": w, "height": 800 if w > 800 else 812}, is_mobile=w < 768, has_touch=w < 1024, locale="zh-TW")
                pg = ctx.new_page()
                errs = []
                pg.on("pageerror", lambda e: errs.append("例外：" + str(e)[:140]))
                pg.on("console", lambda m: errs.append(m.text[:140]) if m.type == "error" else None)
                pg.on("dialog", lambda d: d.dismiss())  # 跳出確認框一律按取消
                login(pg, a.base, role)
                for path in paths:
                    try:
                        pg.goto(a.base + path, wait_until="load", timeout=30000); pg.wait_for_timeout(500)
                        items = pg.evaluate(LIST_JS)
                    except Exception as exc:
                        findings.append({"role": role, "w": w, "path": path, "kind": "開不了", "what": str(exc)[:120]}); continue
                    for it in items:
                        if not it["t"] or DANGER.search(it["t"]):
                            skipped += 1; continue
                        try:
                            if pg.url.split("#")[0] != (a.base + path).split("#")[0]:
                                pg.goto(a.base + path, wait_until="load"); pg.wait_for_timeout(400); pg.evaluate(LIST_JS)
                            loc = pg.locator(f'[data-smoke-i="{it["i"]}"]').first
                            if loc.count() == 0 or not loc.is_visible():
                                continue
                            before = pg.evaluate(ARM_JS); errs.clear()
                            try:
                                loc.click(timeout=2500)
                            except Exception as exc:
                                msg = str(exc)
                                kind = "按不到（被蓋住）" if "intercepts pointer" in msg else "點不下去"
                                hit = re.search(r"<([a-z0-9]+)[^>]*class=\"([^\"]{0,40})", msg)
                                findings.append({"role": role, "w": w, "path": path, "kind": kind, "what": f"「{it['t']}」" + (f" 被 {hit.group(1)}.{hit.group(2)} 蓋住" if hit else "")})
                                pg.keyboard.press("Escape"); continue
                            pg.wait_for_timeout(450); clicked += 1
                            after = pg.evaluate(AFTER_JS) if pg.url.split("#")[0] == before["url"].split("#")[0] else {"url": pg.url, "mut": 99}
                            changed = after["url"] != before["url"] or after.get("mut", 0) > 0 or after.get("scroll") != before["scroll"] or after.get("exp") != before["exp"] or after.get("focus") != before["focus"]
                            if errs:
                                findings.append({"role": role, "w": w, "path": path, "kind": "點了報錯", "what": f"「{it['t']}」→ {errs[0]}"})
                            elif not changed:
                                findings.append({"role": role, "w": w, "path": path, "kind": "點了沒反應", "what": f"「{it['t']}」<{it['tag']} .{it['cls']}>"})
                            pg.keyboard.press("Escape"); pg.wait_for_timeout(100)
                        except Exception as exc:
                            findings.append({"role": role, "w": w, "path": path, "kind": "測試中斷", "what": f"「{it['t']}」{str(exc)[:100]}"})
                    print(f"{role} {w} {path[:60]} 按鈕 {len(items)}", flush=True)
                ctx.close()
              except Exception as exc:
                findings.append({"role": role, "w": w, "path": "", "kind": "測試中斷", "what": "瀏覽器當掉：" + str(exc)[:80]})
              finally:
                b.close()
                (out / "buttons.json").write_text(json.dumps({"clicked": clicked, "skipped": skipped, "findings": findings}, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "buttons.json").write_text(json.dumps({"clicked": clicked, "skipped": skipped, "findings": findings}, ensure_ascii=False, indent=1), encoding="utf-8")
    L = [f"# 功能按鈕點按檢查", "", f"實際點了 {clicked} 次，略過會改資料或送出的 {skipped} 個，可疑 {len(findings)} 條。", "",
         "| 身分 | 寬 | 頁 | 類型 | 內容 |", "| --- | --- | --- | --- | --- |"]
    for f in findings:
        L.append(f"| {f['role']} | {f['w']} | `{f['path'][:60]}` | {f['kind']} | {f['what'].replace('|', '／')} |")
    (out / "按鈕檢查.md").write_text("\n".join(L), encoding="utf-8")
    print(f"完成：點 {clicked}、略過 {skipped}、可疑 {len(findings)}")


if __name__ == "__main__":
    main()
