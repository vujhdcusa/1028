"""抓出系統裡所有「小字說明」（2026-11-30 使用者：列出來看過後全部收進「?」）。只讀不改。

每種身分從巡檢走過的頁面清單逐頁打開（電腦 1280 寬），等共用腳本跑完後收集：
- 已經收進「?」的說明（.info-tip__body、details 的 info-tip）
- 還直接印在畫面上的小字說明：p.muted、.small、.lead、.hint、區塊標題下的說明段落等
另外記這頁有沒有「?」按鈕。輸出 Markdown 清單。

用法：.venv\\Scripts\\python.exe scripts\\collect_help_texts.py --base http://127.0.0.1:5112 --pages <report.json> --out docs\\05_交接與專案管理\\小字說明清單_2026-11-30.md
"""
import argparse
import json
import os
from collections import OrderedDict

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright  # noqa: E402

ACCOUNTS = {"student": ("111534903", "/login"), "teacher": ("teacher01", "/staff/login"), "chief": ("chief01", "/staff/login"),
            "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login")}
ROLE_NAMES = OrderedDict([("student", "學生"), ("teacher", "導師"), ("chief", "科主任"), ("staff", "科助"), ("admin", "系統管理員")])

COLLECT = r"""() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').replace(/\?看說明/g, '').trim();
  const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !el.closest('[hidden]'); };
  const where = el => {
    if (el.closest('.work-heading, .band, header.page-head, .page-head') || el.getBoundingClientRect().top + scrollY < 260) return '頁首';
    let n = el; while (n && n !== document.body) { let p = n.previousElementSibling; while (p) { if (/^H[2-4]$/.test(p.tagName)) return '區塊「' + clean(p.textContent).slice(0, 20) + '」'; const h = p.querySelector && p.querySelector('h2,h3,h4'); if (h) return '區塊「' + clean(h.textContent).slice(0, 20) + '」'; p = p.previousElementSibling; } n = n.parentElement; const h = n && n.querySelector(':scope > h2, :scope > h3, :scope > header h2, :scope > div > h2'); if (h) return '區塊「' + clean(h.textContent).slice(0, 20) + '」'; }
    return '頁面中段';
  };
  const main = document.querySelector('main') || document.body;
  const tipped = [...document.querySelectorAll('.info-tip__body, details[data-info-tip] p, details.g2-help p')].map(p => clean(p.textContent)).filter(t => t.length >= 6);
  const sel = 'p.muted, p.small, .small:not(a):not(button):not(span), p.lead, .lead, .hint, .help, .help-text, .note, .notice-muted, .work-panel__head p, .section-head p, .card__desc, .desc, figcaption, .caption, .sub, .subtitle, header p';
  const seen = new Set(); const shown = [];
  main.querySelectorAll(sel).forEach(el => {
    if (el.closest('.info-tip__body, .info-tip-dialog, details:not([open]), nav, .breadcrumb, .crumbs, table, form button, .assistant, .code-loc, footer, [role=dialog]')) return;
    if (el.querySelector('input, select, textarea, button')) return;
    if (!visible(el)) return;
    const t = clean(el.textContent);
    if (t.length < 8 || t.length > 400 || seen.has(t)) return;
    // 只留「成句的說明」：要有中文標點；資料名稱（證照名、校系代碼）、短的狀態數字（放進履歷 14 筆）、連結文字不算
    if (!/[，。；：、？！]/.test(t)) return;
    if (/\d/.test(t) && t.length < 26) return;
    if (/→\s*$/.test(t) && t.length < 26) return;
    if (el.closest('li, .card, .chip, .tag, .badge') && t.length < 20) return;
    if ([...seen].some(s => s.includes(t))) return;
    seen.add(t); shown.push({where: where(el), text: t});
  });
  const h1 = document.querySelector('main h1, h1');
  return {title: h1 ? clean(h1.textContent).replace(/\?/g, '').trim() : document.title, hasTip: !!document.querySelector('.info-tip__btn, details.g2-help summary, details[data-info-tip] summary'), tipped, shown};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--pages", required=True, help="ui_audit 的 report.json，用它走過的頁面")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    rows = json.load(open(args.pages, encoding="utf-8"))["rows"]
    pages = OrderedDict((r, []) for r in ROLE_NAMES)
    for x in rows:
        if x["role"] in pages and x["width"] == 1280 and x["scheme"] == "light" and x["path"] not in pages[x["role"]] and x["path"] != "/":
            pages[x["role"]].append(x["path"])
    result = OrderedDict()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for role, paths in pages.items():
            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-TW")
            page = ctx.new_page()
            user, portal = ACCOUNTS[role]
            page.goto(args.base + portal)
            token = page.locator("input[name=csrf_token]").first.get_attribute("value")
            page.request.post(args.base + portal, form={"username": user, "password": "demo1234", "csrf_token": token or ""})
            result[role] = []
            for path in paths:
                try:
                    page.goto(args.base + path, wait_until="load", timeout=30000)
                    page.wait_for_timeout(300)
                    info = page.evaluate(COLLECT)
                    info["path"] = path
                    result[role].append(info)
                    print(role, path, len(info["shown"]), len(info["tipped"]))
                except Exception as exc:
                    print("失敗", role, path, exc)
            ctx.close()
        browser.close()
    write(result, args.out)


def write(result, out):
    L = ["# 系統小字說明清單（2026-11-30）", "",
         "> 用程式在測試站逐頁打開（電腦 1280 寬）抓出來的。分兩類：**還印在畫面上的**（要收進「?」的候選），和**已經收進「?」的**。",
         "> 每頁標出目前有沒有「?」按鈕。看過後告訴 Claude 哪些要收、哪些要留在畫面上（例如表單欄位旁的必要提示、錯誤或警告），沒有「?」的頁會補上。", ""]
    total_shown = sum(len(i["shown"]) for v in result.values() for i in v)
    total_tipped = sum(len(i["tipped"]) for v in result.values() for i in v)
    no_tip = sum(1 for v in result.values() for i in v if i["shown"] and not i["hasTip"])
    L.append(f"總計：還印在畫面上 **{total_shown}** 段、已在「?」裡 {total_tipped} 段；有小字但還沒有「?」的頁 **{no_tip}** 頁。")
    seen_pages = set()
    n = 0
    for role, items in result.items():
        L.append(f"\n## {ROLE_NAMES[role]}端\n")
        for info in items:
            key = (info["title"], info["path"].split("?")[0])
            if not info["shown"] and not info["tipped"]:
                continue
            if key in seen_pages and role in ("chief", "staff"):
                continue
            seen_pages.add(key)
            L.append(f"### {info['title']}　`{info['path']}`　{'已有「?」' if info['hasTip'] else '**沒有「?」**'}")
            for s in info["shown"]:
                n += 1
                L.append(f"{n}. 〔{s['where']}〕{s['text']}")
            if info["tipped"]:
                L.append("- 已在「?」裡：" + "／".join(t[:60] + ("…" if len(t) > 60 else "") for t in info["tipped"]))
            L.append("")
    open(out, "w", encoding="utf-8").write("\n".join(L))
    print("完成", out, "畫面上", total_shown, "已收", total_tipped)


if __name__ == "__main__":
    main()
