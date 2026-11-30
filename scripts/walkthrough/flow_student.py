"""學生主線（扮演專三王小明 113534901，第一次認真用）。"""
import sys, time, re
sys.path.insert(0, __import__("os").path.dirname(__file__))
from flow_lib import Flow, login
from playwright.sync_api import sync_playwright
base, out, fake = sys.argv[1], sys.argv[2], sys.argv[3]
VIS_BTNS = "() => [...document.querySelectorAll('button, a.button, input[type=submit]')].filter(e => e.getBoundingClientRect().width > 0).map(e => (e.innerText || e.value || '').trim().replace(/\\s+/g, ' ').slice(0, 24)).filter(Boolean)"
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, tag in ((375, 812, "手機"), (1280, 900, "電腦")):
        pg = b.new_page(viewport={"width": w, "height": h}, is_mobile=w < 768, has_touch=w < 1024, locale="zh-TW")
        f = Flow(pg, base, out, f"S_{tag}")
        login(pg, base, "113534901" if w < 768 else "113534902", "/login")
        f.go("/student/dashboard", "登入後到首頁")
        # 1. 上傳成績單
        f.click("成績單", "從側欄找到「成績單」", exact=True, within="#staff-sidebar", nav=10) if w >= 768 else f.go("/student/learning-profile", "（手機）從選單進成績單")
        f.click("上傳成績單", "按「＋ 上傳成績單」", nav=10)
        t0 = time.time()
        pg.locator("form[action$='/learning-profile/documents'] input[type=file]").first.set_input_files(f"{fake}/fake_transcript.png")
        pg.wait_for_timeout(800)
        f.log("選了成績單檔案", t0, note="看得到的按鈕：" + "｜".join(pg.evaluate(VIS_BTNS)[:12]))
        t0 = time.time()
        sub = pg.locator("form[action$='/learning-profile/documents'] button[type=submit], form[action$='/learning-profile/documents'] button:not([type])").filter(visible=True).last
        sub.scroll_into_view_if_needed()
        f.log("往下捲才看得到「上傳」", t0, note=f"上傳鈕在距頂 {round(sub.bounding_box()['y'])}px（螢幕高 {h}）")
        t0 = time.time()
        try:
            with pg.expect_navigation(timeout=60000):
                sub.click()
            f.log("按「上傳」", t0)
        except Exception as exc:
            f.log("按「上傳」", t0, ok=False, note=str(exc)[:80])
        t0 = time.time()
        for _ in range(90):
            if "/review" in pg.url or "確認" in (pg.title() or ""):
                break
            pg.wait_for_timeout(1000)
        f.log("等辨識完成", t0, note=f"停在 {pg.url.replace(base, '')}")
        btns = pg.evaluate(VIS_BTNS)
        conf = next((x for x in btns if re.search(r"確認|儲存", x)), None)
        if conf:
            f.click(conf, f"確認頁按「{conf}」", nav=20)
        else:
            f.note("找確認鈕", "看得到的按鈕：" + "｜".join(btns[:15]))
        # 2. 新增一筆活動（用常用範本）
        f.go("/student/portfolio?category=activity", "到我的檔案 → 活動")
        f.click("新增一筆", "按「＋ 新增一筆」", nav=10)
        f.note("新增表單", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS_BTNS)[:20]))
        tpl = next((x for x in pg.evaluate(VIS_BTNS) if re.search(r"迎新|社團|營隊|志工|活動", x) and len(x) < 14), None)
        if tpl:
            f.click(tpl, f"點常用範本「{tpl}」")
        f.fill("名稱", "測試活動（僅為測試資料）")
        sv = next((x for x in pg.evaluate(VIS_BTNS) if re.search(r"存|新增|送出", x)), None)
        f.click(sv or "儲存", f"按「{sv}」", nav=15) if sv else f.note("找儲存鈕", "找不到")
        # 3. 目標校系 → 看還缺什麼 → 送導師
        f.go("/student/targets?track=twotech", "到二技找學校")
        t0 = time.time()
        row = pg.locator(".target-ranking__list > li summary, .target-program summary, [data-program-row] summary").filter(visible=True).first
        if row.count():
            row.click(); pg.wait_for_timeout(500); f.log("點開第一個校系", t0)
        f.click("設為目標校系", "在展開的校系裡按「設為目標校系」", nav=10)
        f.click("看還缺什麼", "按提示裡的「看還缺什麼」", nav=10)
        f.note("各校備審進度", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS_BTNS)[:25]))
        snd = next((x for x in pg.evaluate(VIS_BTNS) if "送導師" in x or "送給導師" in x), None)
        f.click(snd or "送導師確認", f"按「{snd}」", nav=15)
        f.save()
        pg.close()
    b.close()
