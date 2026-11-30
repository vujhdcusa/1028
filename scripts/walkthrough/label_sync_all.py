"""學生側欄每一項：預設名稱 vs 該頁大標題；全部改名（加「★」）後重新整理是否跟著變；最後恢復預設。"""
import json, os, sys
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = r"D:\democase\ai\.playwright-browsers"
from playwright.sync_api import sync_playwright
base = "http://127.0.0.1:5121"
user = sys.argv[1] if len(sys.argv) > 1 else "113534901"
portal = sys.argv[2] if len(sys.argv) > 2 else "/login"
home = sys.argv[3] if len(sys.argv) > 3 else "/student/dashboard"
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 800})
    pg.goto(base + portal); tok = pg.locator("input[name=csrf_token]").first.get_attribute("value")
    pg.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok})
    pg.goto(base + home)
    items = pg.evaluate("""() => [...document.querySelectorAll('#staff-sidebar a[data-label-key]')].map(a => ({href: a.getAttribute('href'), label: a.getAttribute('data-label-default')}))""")
    url = pg.evaluate("document.querySelector('[data-url]')?.getAttribute('data-url')")
    csrf = pg.evaluate("document.querySelector('[data-csrf]')?.getAttribute('data-csrf')")
    h1 = lambda: pg.evaluate("() => { const h = document.querySelector('.band h1, main h1, h1'); if (!h) return ''; const n = h.firstChild; return (n && n.nodeType === 3 ? n.textContent : h.textContent).trim(); }")
    crumbs = lambda: pg.evaluate("() => [...document.querySelectorAll('[aria-label=目前位置] a, [aria-label=目前位置] span:not([aria-hidden])')].map(e => e.textContent.trim()).join('／')")
    res = []
    for it in items:
        pg.goto(base + it["href"]); res.append({**it, "h1": h1(), "crumbs": crumbs(), "title": pg.title().split("｜")[0]})
    labels = {it["href"]: it["label"] + "★" for it in items}
    r = pg.request.post(base + url, data=json.dumps({"data": {"sidebar_labels": labels}}), headers={"Content-Type": "application/json", "X-CSRFToken": csrf})
    print("改名存檔", r.status)
    for row in res:
        pg.goto(base + row["href"]); row["h1_after"] = h1(); row["crumbs_after"] = crumbs(); row["title_after"] = pg.title().split("｜")[0]
    r = pg.request.post(base + url, data=json.dumps({"data": {"sidebar_labels": {}}}), headers={"Content-Type": "application/json", "X-CSRFToken": csrf})
    print("恢復", r.status)
    for row in res:
        same = row["label"] == row["h1"]
        follow = "★" in row["h1_after"] or "★" in row["crumbs_after"]
        print(("一致" if same else "不一致"), ("會跟" if follow else "不跟"), "|", row["label"], "→ 大標「%s」" % row["h1"], "麵包屑", row["crumbs"], "| 改名後大標「%s」麵包屑 %s 分頁標題 %s" % (row["h1_after"], row["crumbs_after"], row["title_after"]), row["href"])
    b.close()
