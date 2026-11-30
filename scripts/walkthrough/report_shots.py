"""報告書與簡報用的最新系統畫面（12-01）。只在拋棄式站跑。
電腦 1280×800 淺色、整個畫面；每張再用 375 寬開一次檢查（左右超出、主控台錯誤、浮動元件蓋住內容），375 的截圖放 375/ 子資料夾給人看。
截圖前：關掉導覽邀請、程式位置鈕；核對頁、獎懲確認頁把學號（7 位以上數字）與學生姓名換成「●●●」。"""
import json, os, re, sys, time
from pathlib import Path
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright

base, out, fake = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
only = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
(out / "375").mkdir(parents=True, exist_ok=True)
ACC = {"訪客": None, "學生": ("111534903", "/login"), "導師": ("teacher01", "/staff/login"), "科主任": ("chief01", "/staff/login"),
       "科助": ("staff01", "/staff/login"), "管理者": ("admin", "/admin/login")}
INIT = "try { localStorage.setItem('ui-perf', 'full'); localStorage.setItem('ui-theme', 'light'); } catch (e) {}"
CLEAN = """() => { if (!document.getElementById('shot-clean')) { const s = document.createElement('style'); s.id = 'shot-clean';
  s.textContent = '.tour-invite, .code-loc, .data-toast { display: none !important; } *, *::before, *::after { animation-duration: 0s !important; animation-delay: 0s !important; transition: none !important; caret-color: transparent !important; }';
  document.head.appendChild(s); }

  document.querySelectorAll('dialog[open]').forEach(d => { if (!d.matches('[data-keep-open]')) d.close(); }); }"""
MASK = """(name) => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { let v = n.nodeValue.replace(/\\d{7,}/g, '●●●'); if (name) v = v.split(name).join('●●●'); n.nodeValue = v; }
  document.querySelectorAll('input, textarea').forEach(i => { let v = i.value.replace(/\\d{7,}/g, '●●●'); if (name) v = v.split(name).join('●●●'); i.value = v; });
  document.querySelectorAll('img').forEach(i => i.style.filter = 'blur(2.5px)'); }"""
CHECK = """() => { const vw = innerWidth, vh = innerHeight;
  const covers = [...document.querySelectorAll('body *')].filter(e => { const s = getComputedStyle(e); if (!['fixed', 'sticky'].includes(s.position) || s.display === 'none' || s.visibility === 'hidden' || +s.opacity < .1) return false;
    const r = e.getBoundingClientRect(); return r.width * r.height > vw * vh * 0.12 && r.top < vh * 0.8 && r.bottom > vh * 0.2 && r.height < vh * 0.95; })
    .map(e => (typeof e.className === 'string' ? e.className.split(' ')[0] : e.tagName) + ' ' + Math.round(e.getBoundingClientRect().width) + 'x' + Math.round(e.getBoundingClientRect().height));
  const dialogs = [...document.querySelectorAll('dialog[open], [role=dialog]:not([hidden])')].filter(d => d.getBoundingClientRect().width > 0).map(d => d.id || d.className);
  return {hOverflow: document.documentElement.scrollWidth - vw, covers, dialogs, screens: +(document.documentElement.scrollHeight / vh).toFixed(1), h1: (document.querySelector('h1')?.innerText || '').trim().slice(0, 24)}; }"""


def login(pg, role):
    if not ACC[role]:
        return
    user, portal = ACC[role]
    pg.goto(base + portal); tok = pg.locator("input[name=csrf_token]").first.get_attribute("value")
    pg.request.post(base + portal, form={"username": user, "password": "demo1234", "csrf_token": tok or ""})


def go(path):
    def f(pg):
        pg.goto(base + path, wait_until="load"); pg.wait_for_timeout(900)
    return f


def gap_readiness(pg):
    go("/student/targets/24")(pg)
    pg.evaluate("() => { const d = document.querySelector('details.readiness-explain'); if (d) { d.open = true; d.scrollIntoView({block: 'start'}); window.scrollBy(0, -90); } }")
    pg.wait_for_timeout(400)


def bio_page(pg):
    go("/student/autobiography?program_id=24")(pg)
    b = pg.get_by_role("button", name="好，我知道了").filter(visible=True)
    if b.count():
        try: b.first.click(timeout=2000)
        except Exception: pass
    pg.wait_for_timeout(300)


def review_track(pg):
    """各校備審進度頁的「導師確認」區：寫好 → 送導師 → 導師回覆 → 確認（張小華已送出第 1 版）。"""
    go("/student/targets/24#review")(pg)
    pg.evaluate("() => { const t = document.getElementById('review'); if (t) { t.open = true; t.scrollIntoView({block: 'start'}); window.scrollBy(0, -90); } }")
    pg.wait_for_timeout(500)


def chief_students(pg):
    go("/staff/students")(pg)
    pg.evaluate("() => { const p = document.querySelector('.pager, nav[aria-label*=頁], [data-pager]'); if (p) { const r = p.getBoundingClientRect(); window.scrollTo(0, Math.max(0, scrollY + r.bottom - innerHeight + 24)); } }")
    pg.wait_for_timeout(400)


def download_hint(pg):
    go("/student/targets/24")(pg)
    pg.route(re.compile(r".*(\.docx|/download|word).*", re.I), lambda route: (time.sleep(4), route.continue_()))
    link = pg.locator("a:has-text('下載 Word'), button:has-text('下載 Word')").filter(visible=True).first
    link.scroll_into_view_if_needed(); link.click(no_wait_after=True)
    pg.wait_for_timeout(1200)


def processing(pg):
    go("/student/learning-profile/upload?type=transcript")(pg)
    pg.locator("form[action$='/learning-profile/documents'] input[type=file]").first.set_input_files(str(fake / "fake_transcript.png"))
    pg.wait_for_timeout(500)
    btn = pg.locator("form[action$='/learning-profile/documents'] button[type=submit], form[action$='/learning-profile/documents'] button:not([type])").filter(visible=True).last
    with pg.expect_navigation(timeout=30000):
        btn.click()
    pg.wait_for_timeout(2500)
    STATE["processing_url"] = pg.url


def review_page(pg):
    url = STATE.get("processing_url", "")
    if url:
        pg.goto(url.replace("/processing", "/review") if "/processing" in url else url)
    for _ in range(60):
        if "/review" in pg.url:
            break
        pg.wait_for_timeout(1000); pg.reload()
    pg.wait_for_timeout(900)
    pg.evaluate(MASK, "張小華")


def award_confirm(pg):
    go("/student/award-records")(pg)
    rows = [("2025/12/30", "嘉獎", 1, "1141學期協助資管科國中社團活動共2次"), ("2025/06/13", "嘉獎", 1, "1132學期擔任班級資訊股長認真負責"),
            ("2024/12/20", "小功", 1, "1131學期參加全國技藝競賽網頁設計職類獲得佳作"), ("2024/06/20", "嘉獎", 2, "1122學期升旗全勤（個人）"),
            ("2023/12/15", "嘉獎", 1, "1121學期協助資管科迎新活動")]
    text = "學號\t姓名\t獎懲日期\t獎懲名稱\t數量\t獎懲事由\t銷過\n" + "\n".join(f"111534903\t張小華\t{d}\t{n}\t{c}\t{r}\t" for d, n, c, r in rows)
    pg.locator("textarea[name=pasted_table]").fill(text)
    with pg.expect_navigation():
        pg.get_by_role("button", name="整理並核對").click()
    pg.wait_for_timeout(800)
    STATE["award_review"] = pg.url
    pg.evaluate(MASK, "張小華")


def award_again(pg):
    pg.goto(STATE.get("award_review", base + "/student/award-records")); pg.wait_for_timeout(800); pg.evaluate(MASK, "張小華")


def send_review(pg):
    """17 拍完後真的按「送導師確認」，讓導師端有張小華的送審（避開報告 Y06）。"""
    bio_page(pg)
    pg.on("dialog", lambda d: d.accept())
    form = pg.locator("#review-track form[action*='/review']").first
    if form.count():
        with pg.expect_navigation():
            pg.evaluate("() => { const f = document.querySelector(\"#review-track form[action*='/review']\"); f.requestSubmit(); }")
    print("   張小華已送導師確認：", pg.url.replace(base, ""))


def teacher_portfolio(pg):
    go("/teacher/autobiographies")(pg)
    href = pg.locator("a:has-text('看完整備審')").first.get_attribute("href")
    go(href)(pg)


SHOTS = [
    ("01", "訪客", "公開首頁", go("/")), ("02", "訪客", "登入頁", go("/login")),
    ("03", "學生", "五年首頁", go("/student/dashboard")), ("04", "學生", "我的資料總覽", go("/student/my-data")),
    ("05", "學生", "上傳資料", go("/student/learning-profile/upload?type=transcript")),
    ("06", "學生", "成績單辨識中", processing), ("07", "學生", "確認辨識結果", review_page),
    ("08", "學生", "檢定證照", go("/student/learning-profile/credentials")), ("09", "學生", "實習履歷", go("/student/internship-resume")),
    ("10", "學生", "畢業門檻積木", go("/student/graduation-check")), ("11", "學生", "二技目標校系", go("/student/targets?track=twotech")),
    ("12", "學生", "推薦排序", go("/student/matching")), ("13", "學生", "升學路線比較", go("/student/pathways")),
    ("14", "學生", "準備度與缺件", gap_readiness), ("15", "學生", "各校備審進度", go("/student/workbench")),
    ("16", "學生", "備審A4與自傳", bio_page), ("17", "學生", "送導師確認區", review_track),
    ("18", "學生", "下載備審", download_hint), ("19", "學生", "匯入獎懲確認頁", award_confirm),
    ("20", "導師", "工作台", go("/teacher/dashboard")), ("21", "導師", "學生名單", go("/teacher/roster")),
    ("22", "導師", "畢業門檻", go("/teacher/graduation")), ("23", "導師", "學生自傳一覽", go("/teacher/autobiographies")),
    ("24", "導師", "完整備審審閱", teacher_portfolio), ("25", "導師", "實習履歷一覽", go("/teacher/internship-resumes")),
    ("26", "科主任", "年級總覽", go("/grade-overview")), ("27", "科主任", "全年級學生", go("/staff/students")), ("27b", "科主任", "全年級學生分頁", chief_students),
    ("28", "科主任", "科助權限", go("/staff/assistant-permissions")),
    ("29", "科助", "表單管理", go("/staff/forms")), ("30", "科助", "職務電子證明書開立", go("/staff/certificates/new")),
    ("31", "管理者", "系統總覽", go("/admin/dashboard")), ("32", "管理者", "批次新增學生", go("/admin/accounts/batch-students")),
    ("33", "管理者", "升學管道與簡章Agent", go("/admin/agent")), ("34", "管理者", "AI設定", go("/admin/ai")),
    ("35", "管理者", "功能開關", go("/admin/feature-switches")),
]
STATE = {}
results = []
with sync_playwright() as p:
    b = p.chromium.launch()
    ctxs = {}
    def ctx_for(role, w):
        key = (role, w)
        if key not in ctxs:
            c = b.new_context(viewport={"width": w, "height": 800 if w > 800 else 812}, is_mobile=w < 768, has_touch=w < 1024,
                              locale="zh-TW", color_scheme="light", device_scale_factor=1 if w > 800 else 2)
            c.add_init_script(INIT)
            pg = c.new_page(); login(pg, role)
            errs = []; pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:100]))
            pg.on("console", lambda m, errs=errs: errs.append(m.text[:100]) if m.type == "error" else None)
            ctxs[key] = (c, pg, errs)
        return ctxs[key]
    for no, role, name, prep in SHOTS:
        if only and no not in only:
            continue
        rec = {"no": no, "role": role, "name": name}
        for w in (1280, 375):
            c, pg, errs = ctx_for(role, w)
            errs.clear()
            try:
                if w == 375 and prep in (processing, award_confirm):
                    # 會新增資料的步驟：375 只重開同一頁看版面，不再送一次
                    pg.goto(STATE.get("processing_url" if prep is processing else "award_review", base), wait_until="load"); pg.wait_for_timeout(900)
                    if prep is award_confirm: pg.evaluate(MASK, "張小華")
                elif w == 375 and prep is review_page:
                    pg.goto(base + "/student/learning-profile"); pg.wait_for_timeout(300); review_page(pg)
                else:
                    prep(pg)
                pg.evaluate(CLEAN); pg.wait_for_timeout(250)
                chk = pg.evaluate(CHECK)
                fn = f"{no}_{role}_{name}.png"
                pg.screenshot(path=str(out / fn) if w == 1280 else str(out / "375" / fn.replace(".png", "_375.png")))
                rec[str(w)] = {**chk, "errors": list(errs), "url": pg.url.replace(base, "")}
            except Exception as exc:
                rec[str(w)] = {"error": str(exc)[:160]}
            try: pg.unroute_all()
            except Exception: pass
        if no == "17" and not only:
            _, pg, _ = ctx_for("學生", 1280); send_review(pg)
        results.append(rec)
        r1, r3 = rec.get("1280", {}), rec.get("375", {})
        print(no, role, name, "｜1280", r1.get("h1") or r1.get("error", "")[:60], "遮", r1.get("covers"), "｜375 超出", r3.get("hOverflow"), "遮", r3.get("covers"), "框", r3.get("dialogs"), "錯", (r1.get("errors") or []) + (r3.get("errors") or []), r3.get("error", "")[:60], flush=True)
    b.close()
old = json.loads((out / "shots.json").read_text(encoding="utf-8")) if only and (out / "shots.json").exists() else []
keep = [r for r in old if r["no"] not in {x["no"] for x in results}]
(out / "shots.json").write_text(json.dumps(sorted(keep + results, key=lambda r: r["no"]), ensure_ascii=False, indent=1), encoding="utf-8")
