"""會改資料／送出的按鈕盤點：每個身分走過的頁，收集 POST 表單的送出鈕與「會改資料」字樣的按鈕，
依（身分、送往的網址把數字換成 #、按鈕文字）歸併成「種類」，每種留一個例子（哪一頁、第幾個）。只讀，不按。"""
import json, os, re, sys
from collections import OrderedDict
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright

ACCOUNTS = {"student": ("111534903", "/login"), "teacher": ("teacher01", "/staff/login"), "chief": ("chief01", "/staff/login"),
            "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login")}
DANGER = re.compile(r"刪除|刪掉|移除|送出|送審|撤回|儲存|存檔|存進|存成|上傳|核准|退回|駁回|產生|生成|封存|匯入|重設|發布|發佈|寄|通過|確認|套用|清空|還原|恢復預設|建立|新增|停用|啟用|解鎖|鎖定|更新|同步|辨識|整理|改密碼|綁定|加入|設為|標為|已讀|開立|批次|核對|檢查連線")
JS = r"""() => {
  const vis = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const norm = u => { try { const x = new URL(u, location.href); return x.pathname.replace(/\/\d+(?=\/|$)/g, '/#'); } catch (e) { return u; } };
  const out = [];
  for (const f of document.querySelectorAll('form')) {
    const m = (f.getAttribute('method') || 'get').toLowerCase();
    if (m !== 'post') continue;
    const subs = [...f.querySelectorAll('button:not([type=button]):not([type=reset]), input[type=submit]')];
    const ext = f.id ? [...document.querySelectorAll(`button[form="${f.id}"]`)] : [];
    for (const b of subs.concat(ext)) {
      const t = (b.innerText || b.value || b.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30);
      out.push({kind: 'form', action: norm(f.getAttribute('action') || location.href), text: t, visible: vis(b), confirm: !!(f.getAttribute('onsubmit') || b.getAttribute('onclick') || f.dataset.confirm || b.dataset.confirm || f.querySelector('[data-confirm]'))});
    }
  }
  for (const b of document.querySelectorAll('button[type=button], [role=button], a[data-method], button[data-url], button[data-action]')) {
    if (b.closest('form[method=post], form[method=POST]')) continue;
    const t = (b.innerText || b.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30);
    out.push({kind: 'js', action: norm(b.getAttribute('data-url') || b.getAttribute('formaction') || location.href), text: t, visible: vis(b)});
  }
  return out;
}"""


def login(pg, base, role):
    user, portal = ACCOUNTS[role]
    pg.goto(base + portal); tok = pg.locator("input[name=csrf_token]").first.get_attribute("value")
    pg.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


base, report, out = sys.argv[1], sys.argv[2], sys.argv[3]
rows = json.load(open(report, encoding="utf-8"))["rows"]
pages = OrderedDict()
for r in rows:
    if r.get("role") in ACCOUNTS and "error" not in r:
        pages.setdefault(r["role"], [])
        if r["path"] not in pages[r["role"]]:
            pages[r["role"]].append(r["path"])
kinds = OrderedDict()
with sync_playwright() as p:
    b = p.chromium.launch()
    for role, paths in pages.items():
        pg = b.new_page(viewport={"width": 1280, "height": 800}); login(pg, base, role)
        for path in paths:
            try:
                pg.goto(base + path, wait_until="load", timeout=30000); pg.wait_for_timeout(300)
                items = pg.evaluate(JS)
            except Exception:
                continue
            for it in items:
                if it["kind"] == "js" and not DANGER.search(it["text"] or ""):
                    continue
                if it["kind"] == "form" and re.search(r"登出|logout|/login", it["action"] + it["text"]):
                    continue
                key = (role, it["kind"], it["action"], re.sub(r"\d+", "#", it["text"]))
                k = kinds.setdefault(key, {"role": role, "kind": it["kind"], "action": it["action"], "text": it["text"], "pages": [], "visible": it["visible"], "confirm": it.get("confirm", False)})
                if path not in k["pages"]:
                    k["pages"].append(path)
                k["visible"] = k["visible"] or it["visible"]
        print(role, sum(1 for k in kinds if k[0] == role), flush=True)
        pg.close()
    b.close()
data = list(kinds.values())
json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
by = {}
for d in data:
    by.setdefault((d["role"], d["kind"]), 0); by[(d["role"], d["kind"])] += 1
print("種類", len(data), by)
