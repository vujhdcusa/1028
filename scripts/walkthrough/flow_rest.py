"""其餘真人流程：學生寫自傳→送導師；導師收到→確認或退回；科助開獎狀→主任核准→學生收到；管理員新增學生帳號；訪客。"""
import sys, time, re
sys.path.insert(0, __import__("os").path.dirname(__file__))
from flow_lib import Flow, login
from playwright.sync_api import sync_playwright
base, out = sys.argv[1], sys.argv[2]
VIS = "() => [...document.querySelectorAll('button, a.button, input[type=submit], summary')].filter(e => e.getBoundingClientRect().width > 0).map(e => (e.innerText || e.value || e.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 24)).filter(Boolean)"
NOTIF = "() => [...document.querySelectorAll('.notif-item, [data-notification], .notifications li')].slice(0, 4).map(e => e.innerText.trim().replace(/\\s+/g, ' ').slice(0, 70))"
with sync_playwright() as p:
    b = p.chromium.launch()
    W, H = 1280, 900
    # ===== 學生：寫自傳 → 送導師（林小美 113534902，剛加了目標 33）=====
    pg = b.new_page(viewport={"width": W, "height": H}, locale="zh-TW"); f = Flow(pg, base, out, "S2_電腦")
    login(pg, base, "113534902", "/login")
    f.go("/student/targets/33", "回到各校備審進度")
    f.click("下一步：② 寫自傳", "按「下一步：② 寫自傳」", nav=15)
    f.note("自傳頁", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:30]))
    gen = next((x for x in pg.evaluate(VIS) if re.search(r"開始寫|產生|起稿|建立", x)), None)
    if gen:
        f.click(gen, f"按「{gen}」", nav=40)
        f.note("起稿後", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:30]))
    send = next((x for x in pg.evaluate(VIS) if re.search(r"^送出|送給導師|送導師", x)), None)
    if send:
        f.click(send, f"按工具列「{send}」")
        f.note("送出前檢查", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[-12:]))
        go = next((x for x in pg.evaluate(VIS)[::-1] if re.search(r"送出|送給導師|確定|還是送", x)), None)
        if go:
            f.click(go, f"在檢查視窗按「{go}」", nav=20)
    else:
        f.note("找送導師", "找不到（卡住）")
    f.save(); pg.close()
    # ===== 導師：看到待審 → 進學生頁 → 退回並留言 =====
    pg = b.new_page(viewport={"width": W, "height": H}, locale="zh-TW"); f = Flow(pg, base, out, "T_電腦")
    login(pg, base, "teacher01", "/staff/login")
    f.go("/teacher/dashboard", "導師登入後的工作台")
    f.click("待審", "按「待審 N 件」", nav=10)
    f.note("學生頁", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:40]))
    t0 = time.time()
    box = pg.locator("textarea[name=comment]").filter(visible=True)
    if box.count():
        box.first.scroll_into_view_if_needed(); box.first.fill("自傳第二段可以多寫專題中你負責的部分（僅為測試資料）")
        f.log("在「給學生的建議」寫留言", t0)
        ret = next((x for x in pg.evaluate(VIS) if re.search(r"需要修改|退回", x)), None)
        f.click(ret or "需要修改", f"按「{ret}」", nav=15)
    else:
        f.log("找留言欄", t0, ok=False, note="學生頁上沒有看得到的送審留言欄（卡住）")
    f.go("/teacher/autobiographies", "到「學生自傳」一覽確認狀態")
    f.save(); pg.close()
    # ===== 學生收到退回 =====
    pg = b.new_page(viewport={"width": W, "height": H}, locale="zh-TW"); f = Flow(pg, base, out, "S3_電腦")
    login(pg, base, "113534902", "/login")
    f.go("/notifications", "學生打開通知")
    f.note("通知內容", "；".join(pg.evaluate(NOTIF)))
    first = pg.locator(".notif-item a, .notif-item__link").first
    if first.count():
        t0 = time.time()
        with pg.expect_navigation(timeout=10000):
            first.click()
        pg.wait_for_timeout(500); f.log("點第一則通知", t0)
    f.save(); pg.close()
    # ===== 科助開獎狀 → 主任核准 =====
    pg = b.new_page(viewport={"width": W, "height": H}, locale="zh-TW"); f = Flow(pg, base, out, "A_電腦")
    login(pg, base, "staff01", "/staff/login")
    f.go("/staff/dashboard", "科助工作台")
    f.click("電子獎狀", "從側欄找「電子獎狀」", within="#staff-sidebar", nav=10)
    f.click("開立", "按「開立」", nav=10)
    f.note("開立表單", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:30]))
    t0 = time.time()
    stu = pg.locator("input[list], input[name*=student], input[name*=username]").filter(visible=True).first
    if stu.count():
        stu.fill("113534902"); pg.wait_for_timeout(500); f.log("填學生學號 113534902", t0)
    f.fill("名稱", "測試服務證明（僅為測試資料）")
    snd = next((x for x in pg.evaluate(VIS) if "主任核准" in x or "送出" in x), None)
    f.click(snd or "送出", f"按「{snd}」", nav=15)
    f.save(); pg.close()
    pg = b.new_page(viewport={"width": W, "height": H}, locale="zh-TW"); f = Flow(pg, base, out, "C_電腦")
    login(pg, base, "chief01", "/staff/login")
    f.go("/staff/dashboard", "主任工作台")
    f.note("工作台上待辦", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:30]))
    f.go("/staff/certificates", "主任到電子獎狀")
    t0 = time.time()
    chk = pg.locator("input[type=checkbox][name*=cert]").filter(visible=True)
    f.log("看待核准清單", t0, note=f"可勾選 {chk.count()} 張")
    if chk.count():
        chk.first.check()
        f.click("核准勾選的獎狀", "勾一張後按「核准勾選的獎狀」", nav=15)
    f.save(); pg.close()
    # ===== 管理員新增一個學生帳號 =====
    pg = b.new_page(viewport={"width": W, "height": H}, locale="zh-TW"); f = Flow(pg, base, out, "M_電腦")
    login(pg, base, "admin", "/admin/login")
    f.go("/admin", "管理員登入後")
    f.click("帳號管理", "從側欄找「帳號管理」", within="#staff-sidebar", nav=10)
    f.note("帳號管理", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:30]))
    f.save(); pg.close()
    # ===== 訪客 =====
    for w, h, tag in ((375, 812, "手機"), (1280, 900, "電腦")):
        pg = b.new_page(viewport={"width": w, "height": h}, is_mobile=w < 768, has_touch=w < 1024, locale="zh-TW"); f = Flow(pg, base, out, f"G_{tag}")
        f.go("/", "訪客打開首頁")
        f.click("登入", "按右上角「登入」", nav=10)
        f.note("登入頁", "看得到的按鈕：" + "｜".join(pg.evaluate(VIS)[:20]))
        f.save(); pg.close()
    b.close()
