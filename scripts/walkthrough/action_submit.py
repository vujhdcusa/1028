"""會改資料的按鈕逐種實點（12-01 使用者：「全部照做」）。只在拋棄式測試站跑。
每一種（身分＋送往網址＋按鈕文字）：開例子頁 → 表單填假資料 → 送出（確認視窗按「確定」）→ 記錄：
HTTP 狀態、錯誤頁、最後停在哪、畫面回饋（flash／role=status／alert）、資料庫哪些表變了、花幾秒、截圖。
對外連線（寄信、上網抓資料、連 Google）只開頁看畫面不按。開關類按兩次（恢復原狀）。"""
import hashlib, json, os, re, sqlite3, sys, time
from collections import OrderedDict
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright

base, actions_json, db_path, out = sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4])
FAKE = Path(sys.argv[5])
out.mkdir(parents=True, exist_ok=True); (out / "shots").mkdir(exist_ok=True)
ACCOUNTS = {"student": ("111534903", "/login"), "teacher": ("teacher01", "/staff/login"), "chief": ("chief01", "/staff/login"),
            "staff": ("staff01", "/staff/login"), "admin": ("admin", "/admin/login"), "blank": ("111534501", "/login")}
EXTERNAL = re.compile(r"/account/backup-email|/admin/agent/patrol|/admin/curriculum/check|/admin/im-news/refresh|/admin/schools/check-links|"
                      r"/staff/forms/links/check|/staff/forms/sync|/admin/storage/google/test|/admin/agent/schedule/official-import|/google/connect")
LAST = re.compile(r"刪除|移除|停用|退回|駁回|撤回|取消|reset-password|重設密碼|toggle-active|/delete|/remove")
TOGGLE = re.compile(r"開啟中，按一下關閉|目前開啟，按一下關閉|目前關閉，按一下開啟|/switch/|toggle-status")
IGNORE_TABLES = {"audit_logs", "login_logs", "ai_daily_usage", "user_activity", "page_views"}

MARK_JS = r"""([action, text]) => {
  const norm = u => { try { const x = new URL(u, location.href); return x.pathname.replace(/\/\d+(?=\/|$)/g, '/#'); } catch (e) { return u; } };
  const clean = s => (s || '').trim().replace(/\s+/g, ' ').slice(0, 30).replace(/\d+/g, '#');
  for (const f of document.querySelectorAll('form')) {
    if ((f.getAttribute('method') || 'get').toLowerCase() !== 'post') continue;
    if (norm(f.getAttribute('action') || location.href) !== action) continue;
    const subs = [...f.querySelectorAll('button:not([type=button]):not([type=reset]), input[type=submit]')].concat(f.id ? [...document.querySelectorAll(`button[form="${f.id}"]`)] : []);
    const b = subs.find(x => clean(x.innerText || x.value || x.getAttribute('aria-label')) === text) || (text === '' ? subs[0] : null);
    if (!b) continue;
    document.querySelectorAll('[data-sub-btn],[data-sub-form]').forEach(e => { e.removeAttribute('data-sub-btn'); e.removeAttribute('data-sub-form'); });
    b.setAttribute('data-sub-btn', ''); f.setAttribute('data-sub-form', '');
    for (let n = f; n; n = n.parentElement) { if (n.tagName === 'DETAILS') n.open = true; if (n.hidden) n.hidden = false; }
    const filled = [];
    for (const el of f.querySelectorAll('input, textarea, select')) {
      const t = (el.type || '').toLowerCase();
      if (el.disabled || ['hidden', 'submit', 'button', 'file', 'checkbox', 'radio', 'reset'].includes(t)) continue;
      if (el.value && el.value.trim()) continue;
      let v = null;
      if (el.tagName === 'SELECT') { const o = [...el.options].find(o => o.value); if (o) v = o.value; }
      else if (t === 'email') v = 'test-only@example.com';
      else if (t === 'number') v = el.min || '1';
      else if (t === 'date') v = '2026-12-15';
      else if (t === 'datetime-local') v = '2026-12-15T10:00';
      else if (t === 'time') v = '10:00';
      else if (t === 'url') v = 'https://example.com/test-only';
      else if (t === 'password') v = 'demo1234';
      else if (t === 'tel') v = '0900000000';
      else if (t === 'month') v = '2026-12';
      else v = (el.name && /no|學號|username|student/i.test(el.name)) ? '999999901' : '測試（僅為測試資料）';
      if (v !== null) { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); filled.push(el.name || el.id || t); }
    }
    for (const g of new Set([...f.querySelectorAll('input[type=radio][required]')].map(r => r.name))) { const r = f.querySelector(`input[type=radio][name="${g}"]`); if (r && !f.querySelector(`input[type=radio][name="${g}"]:checked`)) r.checked = true; }
    f.querySelectorAll('input[type=checkbox][required]').forEach(c => c.checked = true);
    const files = [...f.querySelectorAll('input[type=file]')].map(x => ({name: x.name, accept: x.accept || '', required: x.required}));
    const r = b.getBoundingClientRect();
    return {ok: true, filled, files, visible: r.width > 0 && r.height > 0, confirm: !!(f.getAttribute('onsubmit') || b.getAttribute('onclick') || f.dataset.confirm || b.dataset.confirm)};
  }
  return {ok: false};
}"""
FEEDBACK_JS = r"""() => {
  const pick = sel => [...document.querySelectorAll(sel)].filter(e => e.getBoundingClientRect().width > 0 && (e.innerText || '').trim()).map(e => e.innerText.trim().replace(/\s+/g, ' ').slice(0, 80));
  const body = document.body.innerText || '';
  return {flash: pick('.flash, .flash-stack p'), status: pick('[role=status]:not(.flash-stack), [role=alert], .alert, .toast, .notice--error, .error, .form-error, .field-error').slice(0, 3),
          h1: (document.querySelector('h1')?.innerText || '').trim().slice(0, 30), title: document.title.slice(0, 40),
          errpage: /Internal Server Error|Bad Request|Method Not Allowed|Not Found|Traceback|CSRF|伺服器發生錯誤|找不到這個頁面/.test(body) ? body.slice(0, 120) : ''};
}"""


def snapshot(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    res = {}
    for (t,) in con.execute("select name from sqlite_master where type='table'"):
        if t in IGNORE_TABLES:
            continue
        h = hashlib.md5()
        n = 0
        for row in con.execute(f'select * from "{t}"'):
            h.update(repr(row).encode()); n += 1
        res[t] = (n, h.hexdigest())
    con.close()
    return res


def diff(a, b):
    out = []
    for t in sorted(set(a) | set(b)):
        if a.get(t) != b.get(t):
            na, nb = (a.get(t) or (0,))[0], (b.get(t) or (0,))[0]
            out.append(f"{t}({nb - na:+d})" if nb != na else f"{t}(改)")
    return out


def login(pg, role):
    user, portal = ACCOUNTS[role]
    pg.goto(base + portal); tok = pg.locator("input[name=csrf_token]").first.get_attribute("value")
    pg.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


def pick_file(accept, name):
    a = (accept + name).lower()
    if "pdf" in a and "image" not in a:
        return FAKE / "doc.pdf"
    if "txt" in a or "csv" in a or "xls" in a:
        return FAKE / "note.txt"
    if "transcript" in a or "成績" in a or "document" in a:
        return FAKE / "fake_transcript.png"
    return FAKE / "photo.png"


acts = json.load(open(actions_json, encoding="utf-8"))
kinds = OrderedDict()
for a in acts:
    if a["kind"] != "form":
        continue
    key = (a["action"], re.sub(r"\d+", "#", a["text"]))
    if key not in kinds:
        kinds[key] = a
order = sorted(kinds.values(), key=lambda a: (["student", "teacher", "staff", "chief", "admin"].index(a["role"]), bool(LAST.search(a["action"] + a["text"]))))
results = []
with sync_playwright() as p:
    b = p.chromium.launch()
    for role in ["student", "teacher", "staff", "chief", "admin"]:
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, locale="zh-TW"); pg = ctx.new_page()
        dialogs = []
        pg.on("dialog", lambda d: (dialogs.append(d.message[:80]), d.accept()))
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:100]))
        login(pg, role)
        for a in [x for x in order if x["role"] == role]:
            text = re.sub(r"\d+", "#", a["text"])
            rec = {"role": role, "action": a["action"], "text": a["text"], "page": a["pages"][0]}
            if EXTERNAL.search(a["action"]):
                rec.update(result="對外連線：只看畫面不按"); results.append(rec); print("略過", a["action"]); continue
            use = role
            if a["action"] == "/account/password":
                if role != "student":
                    rec.update(result="同一張表單，只用空白學生測一次"); results.append(rec); continue
                use = "blank"
            page = pg
            if use != role:
                c2 = b.new_context(viewport={"width": 1280, "height": 900}, locale="zh-TW"); page = c2.new_page()
                page.on("dialog", lambda d: (dialogs.append(d.message[:80]), d.accept())); login(page, use)
            times = 2 if TOGGLE.search(a["action"] + a["text"]) else 1
            for round_ in range(times):
                try:
                    page.goto(base + a["pages"][0], wait_until="load", timeout=30000); page.wait_for_timeout(300)
                    m = page.evaluate(MARK_JS, [a["action"], text])
                    if not m.get("ok"):
                        rec.update(result="例子頁上找不到這顆鈕（資料狀態已變）"); break
                    if a["action"] == "/account/password":
                        page.evaluate("""() => { const f = document.querySelector('[data-sub-form]'); const pw = f.querySelectorAll('input[type=password]'); if (pw[0]) pw[0].value = 'demo1234'; for (let i = 1; i < pw.length; i++) pw[i].value = 'demo5678x'; }""")
                    for fi in m.get("files", []):
                        loc = page.locator(f'[data-sub-form] input[type=file][name="{fi["name"]}"]').first
                        if loc.count():
                            loc.set_input_files(str(pick_file(fi["accept"], fi["name"])))
                    before = snapshot(db_path); dialogs.clear(); errs.clear()
                    statuses = []
                    page.on("response", lambda r: statuses.append((r.status, r.url)) if r.request.method == "POST" else None)
                    t0 = time.time()
                    btn = page.locator("[data-sub-btn]").first
                    try:
                        with page.expect_navigation(timeout=25000, wait_until="load"):
                            if m.get("visible") and btn.is_visible():
                                btn.click(timeout=5000)
                            else:
                                page.evaluate("() => { const f = document.querySelector('[data-sub-form]'); const b = document.querySelector('[data-sub-btn]'); f.requestSubmit(b); }")
                        nav = True
                    except Exception:
                        nav = False
                    page.wait_for_timeout(700)
                    secs = round(time.time() - t0, 1)
                    after = snapshot(db_path)
                    fb = page.evaluate(FEEDBACK_JS)
                    post = [s for s in statuses if "/static/" not in s[1]]
                    shot = out / "shots" / f"{len(results):03d}_{role}.png"
                    page.screenshot(path=str(shot))
                    if round_ == 0:
                        rec.update(nav=nav, status=post[0][0] if post else None, end=page.url.replace(base, "")[:80], secs=secs,
                                   changed=diff(before, after), feedback=fb, dialogs=list(dialogs), jserr=list(errs), shot=str(shot), filled=m.get("filled"))
                    else:
                        rec["restored"] = diff(before, after)
                except Exception as exc:
                    rec.update(result="測試中斷：" + str(exc)[:120]); break
            if page is not pg:
                page.context.close()
            results.append(rec)
            print(role, a["action"][:50], text[:14], rec.get("status"), rec.get("changed"), (rec.get("feedback") or {}).get("flash"), flush=True)
            json.dump(results, open(out / "submit.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        ctx.close()
    b.close()
print("完成", len(results))
