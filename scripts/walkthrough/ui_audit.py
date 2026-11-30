"""系統測試員的自動巡檢：每個角色從首頁跟著站內連結走，每頁拍六種組合，量測版面問題，並做「同類頁面要長得一樣」的跨頁比對。
只讀不改：只開瀏覽器看頁面，不送出任何表單（登入除外）。

用法（在專案根目錄）：
  .venv\\Scripts\\python.exe .claude\\skills\\ui-tester\\scripts\\ui_audit.py --base http://127.0.0.1:5067 --out instance\\ui-audit\\2026-11-25
  --quick       只拍電腦 1280 淺色＋手機 375 淺色（約快三倍）
  --roles       逗號分隔，預設 public,student,teacher,chief,staff,admin
  --max-pages   每個角色最多幾頁（預設 30）
輸出：
  report.json      每頁每組合的量測值
  自動發現.md       依規則排好的問題清單（編號 U001…），給測試員逐條看圖判斷
  pages/P###_<組合>.png         每頁截圖（只拍第一屏；長頁另存 _scroll.jpg：從頭捲到底一屏一張的捲動帶）
  sheets/P###.jpg               同一頁六種組合拼成一張，左上角寫頁碼
  sheets/比對_登入頁.jpg、比對_頂端列.jpg  同類頁面並排
"""
import argparse
import json
import os
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urljoin, urlparse

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ACCOUNTS = {  # 展示帳號（假資料，密碼公開於登入頁）
    "student": ("111534903", "/login"),
    "student2": ("113534901", "/login"),
    "teacher": ("teacher01", "/staff/login"),
    "chief": ("chief01", "/staff/login"),
    "staff": ("staff01", "/staff/login"),
    "admin": ("admin", "/admin/login"),
}
HOMES = {"public": ["/", "/login", "/staff/login", "/admin/login"], "student": ["/student/dashboard"],
         "student2": ["/student/dashboard"], "teacher": ["/teacher/dashboard"], "chief": ["/staff/dashboard"],
         "staff": ["/staff/dashboard"], "admin": ["/admin"]}
# 主線頁一定要測（2026-11-25：只跟連結走時漏掉了自傳編輯頁）。{program} 會換成學生的第一個目標校系編號。
MUST = {"student": ["/student/dashboard", "/student/learning-profile", "/student/targets", "/student/targets/{program}",
                    "/student/autobiography?program_id={program}", "/student/portfolio-view/{program}", "/student/portfolio",
                    "/student/graduation-check", "/student/internship-resume", "/notifications"],
        "teacher": ["/teacher/dashboard", "/teacher/roster", "/teacher/students/7", "/teacher/reviews", "/calendar"],
        "chief": ["/staff/dashboard", "/staff/certificates"], "staff": ["/staff/dashboard", "/forms"],
        "admin": ["/admin", "/admin/accounts", "/admin/programs"]}
SKIP = re.compile(r"logout|/download|\.docx|\.zip|\.pdf|\.xlsx|\.ics|/export|/static/|/uploads?/|mailto:|tel:|/delete|/remove", re.I)
COMBOS_ALL = [("375", 375, 812, "light"), ("375", 375, 812, "dark"), ("768", 768, 1024, "light"),
              ("768", 768, 1024, "dark"), ("1280", 1280, 800, "light"), ("1280", 1280, 800, "dark")]
COMBOS_LIGHT3 = [("375", 375, 812, "light"), ("768", 768, 1024, "light"), ("1280", 1280, 800, "light")]
COMBOS_QUICK = [("1280", 1280, 800, "light"), ("375", 375, 812, "light")]
ALLOWED_FIXED = (".sv2-tabbar", ".assistant__toggle", ".bg-squares", ".skip-link", ".masthead", ".film__stage",
                 ".topbar", "#staff-sidebar", ".sidebar-resizer")  # 教職員版外框：頂端列與左側欄本來就固定
ALLOWED_SCROLL = (".sidebar__scroll",)  # 教職員左側欄選單自己捲動，屬外框  # .film__stage：首頁短片的舞台，刻意黏住

# 在頁面裡量測；回傳 dict。只讀 DOM，不改畫面。
MEASURE_JS = r"""
() => {
  const vw = innerWidth, vh = innerHeight, doc = document.documentElement;
  const cs = el => getComputedStyle(el);
  const visible = el => { const r = el.getBoundingClientRect(); const s = cs(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const label = el => (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '') || el.tagName.toLowerCase();
  const out = {title: document.title, url: location.pathname + location.search,
    scrollHeight: doc.scrollHeight, vh, vw, screens: +(doc.scrollHeight / vh).toFixed(2),
    hOverflow: doc.scrollWidth - vw, innerScrolls: [], fixed: [], squeezed: [], smallTargets: 0, clipped: []};
  // 頁內小捲軸：自己有捲軸的區塊（不含整頁、textarea、下拉）
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el)) continue;
    const s = cs(el);
    if (/(auto|scroll)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 24 && el.clientHeight > 80
        && !['TEXTAREA', 'SELECT'].includes(el.tagName)) {
      out.innerScrolls.push({el: label(el), h: el.clientHeight, content: el.scrollHeight});
    }
    if ((s.position === 'fixed' || s.position === 'sticky') && el.getBoundingClientRect().height > 8) {
      out.fixed.push({el: label(el), pos: s.position, h: Math.round(el.getBoundingClientRect().height)});
    }
  }
  // 直排擠字：窄到一行只能放一兩個字，卻有好幾個字
  for (const el of document.querySelectorAll('a, span, td, th, p, li, b, strong, label, h1, h2, h3, button')) {
    if (!visible(el) || el.children.length > 2) continue;
    const t = (el.innerText || '').trim(); if (t.length < 4) continue;
    const r = el.getBoundingClientRect(), fs = parseFloat(cs(el).fontSize) || 16;
    if (r.width < fs * 2.2 && r.height > fs * 3.5) out.squeezed.push({el: label(el), text: t.slice(0, 12), w: Math.round(r.width)});
  }
  // 太小的可點元件（手機、平板才算）
  if (vw < 1024) for (const el of document.querySelectorAll('a, button, input:not([type=hidden]), select, summary')) {
    if (!visible(el)) continue; const r = el.getBoundingClientRect();
    if (r.height < 40 && r.width < 300 && (el.innerText || el.value || '').trim()) out.smallTargets++;
  }
  // 文字被切掉
  for (const el of document.querySelectorAll('h1, h2, h3, p, a, button, span, td')) {
    if (!visible(el) || el.children.length) continue; const s = cs(el), rr = el.getBoundingClientRect();
    if (rr.width <= 2 || rr.height <= 2 || /visually-hidden|sr-only/.test(el.className) || s.clip !== 'auto' || s.clipPath !== 'none') continue;  // 給螢幕閱讀器的隱藏文字
    if (s.overflow === 'hidden' && el.scrollWidth > el.clientWidth + 2 && s.textOverflow !== 'ellipsis') out.clipped.push({el: label(el), text: el.innerText.trim().slice(0, 12)});
  }
  // 頂端列簽名：螢幕最上方中間那條（玻璃列）
  let bar = null;
  for (let y = 4; y < 90 && !bar; y += 6) {
    let el = document.elementFromPoint(vw / 2, y);
    while (el && el !== document.body) { const r = el.getBoundingClientRect();
      if (r.width > vw * 0.5 && r.height >= 40 && r.height < 160 && r.top < 40) { bar = el; break; } el = el.parentElement; }
  }
  if (bar) { const r = bar.getBoundingClientRect(), s = cs(bar);
    out.topbar = {el: label(bar), top: Math.round(r.top), h: Math.round(r.height), left: Math.round(r.left), right: Math.round(vw - r.right),
      radius: s.borderTopLeftRadius, bg: s.backgroundColor, blur: s.backdropFilter || s.webkitBackdropFilter || 'none',
      shadow: s.boxShadow === 'none' ? 'none' : 'yes', border: s.borderTopWidth + ' ' + s.borderTopStyle, position: s.position}; }
  // 主內容從哪裡開始
  const main = document.querySelector('main, [role=main], #main, .page');
  if (main) out.contentTop = Math.round(main.getBoundingClientRect().top + scrollY);
  // 登入卡片
  const card = document.querySelector('.auth__card, form input[type=password]')?.closest('.auth__card, .card, form');
  if (card) { const r = card.getBoundingClientRect(); out.loginCard = {top: Math.round(r.top + scrollY), h: Math.round(r.height), w: Math.round(r.width)}; }
  const h1 = document.querySelector('h1'); if (h1) { const r = h1.getBoundingClientRect(); out.h1 = {top: Math.round(r.top + scrollY), size: cs(h1).fontSize, text: h1.innerText.trim().slice(0, 20)}; }
  // 12-01 新增：頁內錨點的目的地是不是被收起來（關著的 details、hidden、分頁、捲動框）
  const hiddenWhy = (t) => { const why = [];
    for (let n = t; n && n !== document.body; n = n.parentElement) {
      if (n.tagName === 'DETAILS' && !n.open && !(n.firstElementChild && n.firstElementChild.tagName === 'SUMMARY' && n.firstElementChild.contains(t))) why.push('關著的details' + label(n));
      if (n.hidden) why.push('hidden' + label(n));
      const s = cs(n);
      if (s.display === 'none') why.push('display:none' + label(n));
      if (n !== t && /(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 24 && n.clientHeight > 80 && !/sidebar__scroll/.test(n.className)) why.push('捲動框' + label(n));
    }
    return why; };
  out.anchorIssues = []; out.hashLinks = [];
  const seenA = new Set();
  for (const a of document.querySelectorAll('a[href*="#"]')) {
    const raw = a.getAttribute('href') || ''; if (raw === '#' || raw.startsWith('#!') || raw.startsWith('javascript')) continue;
    let u; try { u = new URL(raw, location.href); } catch (e) { continue; }
    if (u.origin !== location.origin || !u.hash || u.hash.length < 2) continue;
    if (u.pathname !== location.pathname) { out.hashLinks.push(u.pathname + u.search + u.hash); continue; }
    if (seenA.has(u.hash) || !visible(a)) continue; seenA.add(u.hash);
    let t = null; try { t = document.getElementById(decodeURIComponent(u.hash.slice(1))); } catch (e) {}
    if (!t) { out.anchorIssues.push({link: (a.innerText || '').trim().slice(0, 20), hash: u.hash, why: ['找不到目的地']}); continue; }
    const why = hiddenWhy(t); if (why.length) out.anchorIssues.push({link: (a.innerText || '').trim().slice(0, 20), hash: u.hash, why: why.slice(0, 3)});
  }
  // 12-01 新增：看得到的連結（給「入口藏起來」分析），標記是不是在側欄、頂端列、底部列
  out.links = [];
  for (const a of document.querySelectorAll('a[href]')) {
    if (!visible(a)) continue; const raw = a.getAttribute('href'); let u; try { u = new URL(raw, location.href); } catch (e) { continue; }
    if (u.origin !== location.origin) continue;
    const nav = !!a.closest('nav, aside, #staff-sidebar, .sidebar, .sv2-tabbar, .topbar, header, .masthead');
    const r = a.getBoundingClientRect();
    out.links.push({p: u.pathname + u.search, nav, fold: r.top + scrollY < vh, t: (a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 16)});
  }
  // 12-01 新增：圖示和文字有沒有對齊（同一顆按鈕／選單項裡的 svg、img、i 與文字垂直中心差）
  out.iconMis = [];
  for (const host of document.querySelectorAll('a, button, summary')) {
    if (!visible(host)) continue;
    const icon = host.querySelector(':scope > svg, :scope > img, :scope > i, :scope > .icon, :scope > span > svg, :scope > [class*="icon"]');
    if (!icon || !visible(icon)) continue;
    const ir = icon.getBoundingClientRect(); if (ir.width < 8 || ir.width > 64) continue;
    const hr = host.getBoundingClientRect();
    const txt = (host.innerText || '').trim();
    if (!txt) {
      const dx = Math.abs((ir.left + ir.width / 2) - (hr.left + hr.width / 2)), dy = Math.abs((ir.top + ir.height / 2) - (hr.top + hr.height / 2));
      if ((dx > 2.5 || dy > 2.5) && hr.width < 80) out.iconMis.push({el: label(host), kind: '圖示不在按鈕中間', dx: Math.round(dx), dy: Math.round(dy)});
      continue;
    }
    const range = document.createRange(); let tr = null;
    for (const n of host.childNodes) { if (n.nodeType === 3 && n.textContent.trim()) { range.selectNodeContents(n); tr = range.getBoundingClientRect(); break; }
      if (n.nodeType === 1 && n !== icon && !n.contains(icon) && (n.innerText || '').trim()) { tr = n.getBoundingClientRect(); break; } }
    if (!tr || tr.height === 0 || tr.height > 30) continue;
    const dy = (ir.top + ir.height / 2) - (tr.top + tr.height / 2);
    if (Math.abs(dy) > 2.5) out.iconMis.push({el: label(host), kind: '圖示和文字上下差', dy: Math.round(dy), t: txt.slice(0, 10)});
  }
  return out;
}
"""


def login(page, base, role):
    if role == "public":
        return True
    user, portal = ACCOUNTS[role]
    page.goto(base + portal)
    token = page.locator("input[name=csrf_token]").first.get_attribute("value")
    res = page.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": token or ""})
    return res.ok


DISCOVERY = []


def crawl(browser, base, role, limit):
    """從角色首頁出發，跟著畫面上的站內連結走（廣度優先），回傳網址清單。"""
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    page = ctx.new_page()
    login(page, base, role)
    program = ""
    if role.startswith("student"):
        page.goto(base + "/student/targets")
        hrefs = page.eval_on_selector_all("a[href*='/student/targets/']", "els => els.map(a => a.getAttribute('href'))")
        ids = [m.group(1) for h in hrefs for m in [re.search(r"/student/targets/(\d+)", h or "")] if m]
        program = ids[0] if ids else ""
    must = [u.replace("{program}", program) for u in MUST.get(role.replace("student2", "student"), [])
            if program or "{program}" not in u]
    queue, seen, found = [(q, 0, True) for q in list(HOMES[role]) + must], set(), []
    host = urlparse(base).netloc
    while queue and len(found) < limit:
        path, depth, vianav = queue.pop(0)
        key = re.sub(r"\d+", "#", path)  # 同一種頁面（只差編號）只看一次；查詢字串也算
        if key in seen:
            continue
        seen.add(key)
        try:
            resp = page.goto(base + path, wait_until="domcontentloaded", timeout=20000)
        except Exception:
            continue
        if not resp or resp.status >= 400 or urlparse(page.url).netloc != host:
            continue
        if role != "public" and "/login" in page.url:
            continue
        final = urlparse(page.url).path + (("?" + urlparse(page.url).query) if urlparse(page.url).query else "")
        found.append(final)
        DISCOVERY.append({"role": role, "path": final, "asked": path, "depth": depth, "nav": vianav})
        if role == "public":
            continue
        for href, innav in page.eval_on_selector_all("a[href]", "els => els.map(a => [a.getAttribute('href'), !!a.closest('nav, aside, #staff-sidebar, .sidebar, .sv2-tabbar, .topbar, header, .masthead')])"):
            if not href or href.startswith("#") or SKIP.search(href):
                continue
            u = urlparse(urljoin(page.url, href))
            if u.netloc == host:
                queue.append((u.path + (("?" + u.query) if u.query else ""), depth + 1, innav))
    ctx.close()
    return found


def shoot(browser, base, role, paths, combos, out, start):
    rows = []
    for name, w, h, scheme in combos:
        ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=scheme, locale="zh-TW",
                                  is_mobile=w < 768, has_touch=w < 1024)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:160]))
        page.on("console", lambda m: errors.append(m.text[:160]) if m.type == "error" else None)
        login(page, base, role)
        for i, path in enumerate(paths):
            pid = f"P{start + i:03d}"
            errors.clear()
            try:
                page.goto(base + path, wait_until="load", timeout=30000)
                page.wait_for_timeout(600)
                m = page.evaluate(MEASURE_JS)
            except Exception as exc:
                rows.append({"pid": pid, "role": role, "path": path, "combo": f"{name}-{scheme}", "error": str(exc)[:200]})
                continue
            shot = out / "pages" / f"{pid}_{name}-{scheme}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot))
            if m["screens"] > 1.05 and name in ("1280", "375") and scheme == "light":
                scroll_strip(page, h, m["scrollHeight"], shot.with_name(shot.stem + "_scroll.jpg"), pid, path)
            m.update({"pid": pid, "role": role, "path": path, "combo": f"{name}-{scheme}", "width": w, "scheme": scheme,
                      "console": list(errors), "shot": str(shot)})
            rows.append(m)
            print(f"{pid} {role:8} {name}-{scheme:5} {path[:60]}  捲 {m['screens']} 屏  錯誤 {len(errors)}", flush=True)
        ctx.close()
    return rows


def scroll_strip(page, vh, total, target, pid, path):
    """像使用者一樣從頭捲到底：每次往下一屏拍一張（最多 12 張，平均分佈），拼成一張捲動帶。"""
    n = min(12, int(total / vh) + 1)
    tiles = []
    for i in range(n):
        y = int(i * (total - vh) / (n - 1)) if n > 1 else 0
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(250)
        tmp = target.with_name(target.stem + f"_{i}.png")
        page.screenshot(path=str(tmp))
        im = Image.open(tmp).convert("RGB")
        im.thumbnail((420, 420))
        tiles.append(im)
        tmp.unlink()
    page.evaluate("window.scrollTo(0, 0)")
    cols = 6 if tiles[0].width < tiles[0].height else 4
    rows_n = (len(tiles) + cols - 1) // cols
    w, h = tiles[0].width, tiles[0].height
    sheet = Image.new("RGB", (cols * (w + 6) + 6, rows_n * (h + 6) + 56), (90, 90, 90))
    ImageDraw.Draw(sheet).text((8, 8), f"{pid} {path[:60]}  捲 {round(total / vh, 1)} 屏（由左到右、由上到下）",
                               font=ImageFont.truetype(r"C:\Windows\Fonts\msjhbd.ttc", 28), fill="white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (6 + (i % cols) * (w + 6), 50 + (i // cols) * (h + 6)))
    sheet.save(target, quality=78)


def judge(rows):
    """把量測值轉成待人工確認的問題（U 編號）。規則對應 references/準則.md。"""
    issues = []

    def add(rule, pid, path, combo, what):
        issues.append({"rule": rule, "pid": pid, "path": path, "combo": combo, "what": what})

    for r in rows:
        if "error" in r:
            add("開不了", r["pid"], r["path"], r["combo"], r["error"])
            continue
        p, c = r["pid"], r["combo"]
        if r["hOverflow"] > 1:
            add("A1 左右捲動", p, r["path"], c, f"多出 {r['hOverflow']}px")
        bad = [f for f in r["fixed"] if not any(a.lstrip(".#") in f["el"] for a in ALLOWED_FIXED)]
        if bad:
            add("A2 固定元件", p, r["path"], c, "、".join(f"{f['el']}({f['pos']},{f['h']}px)" for f in bad[:4]))
        scrolls = [s for s in r["innerScrolls"] if not any(a in s["el"] for a in ALLOWED_SCROLL)]
        if scrolls:
            add("S2 頁內小捲軸", p, r["path"], c, "、".join(f"{s['el']} {s['h']}/{s['content']}px" for s in scrolls[:4]))
        if r["squeezed"]:
            add("A7 直排擠字", p, r["path"], c, "、".join(f"「{s['text']}」寬{s['w']}px" for s in r["squeezed"][:4]))
        if r["clipped"]:
            add("A5 文字被切", p, r["path"], c, "、".join(f"「{s['text']}」" for s in r["clipped"][:4]))
        if r.get("anchorIssues"):
            add("N1 按了看不到", p, r["path"], c, "、".join(f"「{x['link']}」{x['hash']}→{'／'.join(x['why'])}" for x in r["anchorIssues"][:4]))
        if r.get("iconMis"):
            add("N3 圖示沒對齊", p, r["path"], c, "、".join(f"{x['el']} {x['kind']} {x.get('dy', '')}{'/' + str(x['dx']) if 'dx' in x else ''}px" for x in r["iconMis"][:4]))
        if r["console"]:
            add("主控台錯誤", p, r["path"], c, r["console"][0])
        if r.get("smallTargets", 0) >= 3:
            add("A3 點擊太小", p, r["path"], c, f"{r['smallTargets']} 個按鈕或連結高度不到 40px")
        if r["width"] in (1280, 375) and r["scheme"] == "light":
            if r["screens"] > 6:
                add("S1 頁面太長", p, r["path"], c, f"要捲 {r['screens']} 個螢幕高")
            elif 1.0 < r["screens"] <= 1.25:
                add("S3 只差一點也要捲", p, r["path"], c, f"內容只比一屏多 {round((r['screens'] - 1) * r['vh'])}px")

    # 跨頁一致：同寬同深淺下，頂端列樣子要一樣（同角色群組內比對）
    groups = defaultdict(list)
    for r in rows:
        if "topbar" in r:
            # 依網址分組：公開頁（首頁、登入、公開證書）不管是誰打開都算公開頁
            pub = r["path"] in ("/", "") or "/login" in r["path"] or r["path"].startswith(("/certificates", "/announcements/public"))
            fam = "public" if pub else ("student" if r["role"].startswith("student") else "staff")
            groups[(fam, r["combo"])].append(r)
    for (fam, combo), rs in groups.items():
        sig = lambda r: (r["topbar"]["h"], r["topbar"]["top"], r["topbar"]["left"], r["topbar"]["radius"], r["topbar"]["blur"] != "none")
        common = statistics.mode([sig(r) for r in rs])
        for r in rs:
            if sig(r) != common:
                t = r["topbar"]
                add("U1 頂端列不一致", r["pid"], r["path"], combo,
                    f"{t['el']} 高{t['h']} 距頂{t['top']} 左{t['left']} 圓角{t['radius']} 模糊{'有' if t['blur'] != 'none' else '無'}；多數頁是 高{common[0]} 距頂{common[1]} 左{common[2]} 圓角{common[3]}")
    # 登入頁之間比對：卡片位置、高度、標題位置
    logins = defaultdict(list)
    for r in rows:
        if "/login" in r["path"] and "loginCard" in r:
            logins[r["combo"]].append(r)
    for combo, rs in logins.items():
        if len(rs) < 2:
            continue
        tops = [x["loginCard"]["top"] for x in rs]
        hs = [x["loginCard"]["h"] for x in rs]
        if max(tops) - min(tops) > 24 or max(hs) - min(hs) > 60:
            add("U2 登入頁版型不一致", "、".join(x["pid"] for x in rs), "、".join(x["path"] for x in rs), combo,
                "卡片距頂 " + "／".join(map(str, tops)) + "px，高 " + "／".join(map(str, hs)) + "px")
    for n, it in enumerate(issues, 1):
        it["id"] = f"U{n:03d}"
    return issues


def sheets(rows, out):
    font = ImageFont.truetype(r"C:\Windows\Fonts\msjhbd.ttc", 30)
    by_pid = defaultdict(list)
    for r in rows:
        if "shot" in r:
            by_pid[r["pid"]].append(r)
    for pid, rs in by_pid.items():
        tiles = []
        for r in rs:
            im = Image.open(r["shot"]).convert("RGB")
            im.thumbnail((520, 700))
            canvas = Image.new("RGB", (im.width, im.height + 44), (30, 30, 30))
            canvas.paste(im, (0, 44))
            ImageDraw.Draw(canvas).text((8, 6), r["combo"], font=font, fill="white")
            tiles.append(canvas)
        w = sum(t.width for t in tiles) + 12 * (len(tiles) + 1)
        h = max(t.height for t in tiles) + 90
        sheet = Image.new("RGB", (w, h), (120, 120, 120))
        d = ImageDraw.Draw(sheet)
        d.rectangle([0, 0, w, 66], fill=(200, 30, 30))
        d.text((14, 12), f"{pid}  {rs[0]['role']}  {rs[0]['path'][:70]}", font=font, fill="white")
        x = 12
        for t in tiles:
            sheet.paste(t, (x, 78))
            x += t.width + 12
        (out / "sheets").mkdir(exist_ok=True)
        sheet.save(out / "sheets" / f"{pid}.jpg", quality=80)
    # 同類頁面並排：所有頁的頂端 120px（1280 淺色）、所有登入頁（1280 淺色）
    for name, pick, crop in (("比對_頂端列", lambda r: r["combo"] == "1280-light", 130),
                             ("比對_登入頁", lambda r: r["combo"] == "1280-light" and "/login" in r["path"], None)):
        rs = [r for r in rows if "shot" in r and pick(r)]
        if not rs:
            continue
        tiles = []
        for r in rs:
            im = Image.open(r["shot"]).convert("RGB")
            if crop:
                im = im.crop((0, 0, im.width, crop))
            else:
                im.thumbnail((640, 640))
            lab = Image.new("RGB", (im.width, im.height + 40), (30, 30, 30))
            lab.paste(im, (0, 40))
            ImageDraw.Draw(lab).text((8, 4), f"{r['pid']} {r['path'][:60]}", font=font, fill="white")
            tiles.append(lab)
        if crop:
            w = max(t.width for t in tiles)
            sheet = Image.new("RGB", (w, sum(t.height + 6 for t in tiles)), (120, 120, 120))
            y = 0
            for t in tiles:
                sheet.paste(t, (0, y))
                y += t.height + 6
        else:
            sheet = Image.new("RGB", (sum(t.width + 10 for t in tiles), max(t.height for t in tiles)), (120, 120, 120))
            x = 0
            for t in tiles:
                sheet.paste(t, (x, 0))
                x += t.width + 10
        sheet.save(out / "sheets" / f"{name}.jpg", quality=80)


def write_md(issues, rows, out, base):
    pages = {}
    for r in rows:
        pages.setdefault(r["pid"], (r["role"], r["path"]))
    lines = [f"# 自動發現（{base}）", "", "腳本只會量，不會判斷好不好用。每一條都要打開截圖看過，再寫進測試報告。", "",
             f"共 {len(pages)} 頁、{len(rows)} 張截圖、{len(issues)} 條待確認。", "", "## 待確認問題", "",
             "| 編號 | 規則 | 頁 | 組合 | 量到的 |", "| --- | --- | --- | --- | --- |"]
    for it in issues:
        lines.append(f"| {it['id']} | {it['rule']} | {it['pid']} `{it['path'][:50]}` | {it['combo']} | {it['what']} |")
    lines += ["", "## 頁碼對照", "", "| 頁 | 角色 | 網址 | 1280 淺色要捲幾屏 |", "| --- | --- | --- | --- |"]
    for pid, (role, path) in sorted(pages.items()):
        sc = next((r["screens"] for r in rows if r["pid"] == pid and r.get("combo") == "1280-light" and "screens" in r), "")
        lines.append(f"| {pid} | {role} | `{path}` | {sc} |")
    (out / "自動發現.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--roles", default="public,student,teacher,chief,staff,admin")
    ap.add_argument("--max-pages", type=int, default=30)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--light3", action="store_true", help="只拍淺色三種寬度")
    ap.add_argument("--rejudge", action="store_true", help="不重拍，用 out 裡的 report.json 重新判斷（改規則後用）")
    a = ap.parse_args()
    if a.rejudge:
        out = Path(a.out)
        rows = json.loads((out / "report.json").read_text(encoding="utf-8"))["rows"]
        issues = judge(rows)
        (out / "report.json").write_text(json.dumps({"rows": rows, "issues": issues}, ensure_ascii=False, indent=1), encoding="utf-8")
        sheets(rows, out)
        write_md(issues, rows, out, a.base)
        print(f"重新判斷：{len(issues)} 條待確認")
        return
    port = urlparse(a.base).port
    if port in (5013, 5019, 5021, 5031, 5097):
        sys.exit("不能巡檢展示站埠（5013、5019、5021、5031、5097）：請複製資料庫另開測試站。")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
    combos = COMBOS_QUICK if a.quick else (COMBOS_LIGHT3 if a.light3 else COMBOS_ALL)
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        n = 1
        for role in a.roles.split(","):
            paths = crawl(browser, a.base, role, a.max_pages)
            print(f"== {role}：{len(paths)} 頁", flush=True)
            rows += shoot(browser, a.base, role, paths, combos, out, n)
            n += len(paths)
        browser.close()
    issues = judge(rows)
    (out / "report.json").write_text(json.dumps({"rows": rows, "issues": issues}, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "discovery.json").write_text(json.dumps(DISCOVERY, ensure_ascii=False, indent=1), encoding="utf-8")
    sheets(rows, out)
    write_md(issues, rows, out, a.base)
    print(f"完成：{len(rows)} 張截圖、{len(issues)} 條待確認 → {out / '自動發現.md'}")


if __name__ == "__main__":
    main()
