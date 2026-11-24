r"""自動降低特效的功能檢查（2026-11-25，W10）：用 playwright＋Edge 驗證 perf-guard.js 的行為，量完自動關站。
用法：.venv\Scripts\python.exe scripts\perf_guard_check.py
檢查：一般電腦不誤判；6 倍降速連兩次載入會自動降級並出現提示；降級後動畫與毛玻璃真的關閉；提示的「改回全開」有效；
帳號選單的「特效」三段開關有效；系統減少動態時動畫停止。"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import perf_probe as pp
from playwright.sync_api import sync_playwright

PORT = 5731
base = f"http://127.0.0.1:{PORT}"
ok = True


def check(name, cond, extra=""):
    global ok
    ok = ok and bool(cond)
    print(("通過 " if cond else "失敗 ") + name, extra)


INFINITE = "document.getAnimations().filter(a=>a.effect&&a.effect.getComputedTiming().iterations===Infinity&&a.playState==='running').length"
BLUR = "(()=>{const e=document.querySelector('.masthead__inner');const s=e&&getComputedStyle(e);return s?s.backdropFilter:'none'})()"

site = pp.start_site(PORT)
try:
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="msedge", headless=True)
        # 1. 一般電腦：不誤判
        ctx = pp.new_context(br, base, "student")
        pg = ctx.new_page()
        for _ in range(2):
            pg.goto(base + "/student/dashboard")
            pg.wait_for_timeout(6500)
        check("一般電腦連看兩頁不降級", pg.evaluate("document.documentElement.getAttribute('data-perf')") is None)
        check("一般電腦有背景方塊動畫", pg.evaluate(INFINITE) >= 10, pg.evaluate(INFINITE))
        blur_normal = pg.evaluate(BLUR)
        ctx.close()
        # 2. 文書電腦（6 倍降速）：CPU 測速太慢就降級
        ctx = pp.new_context(br, base, "student")
        pg = ctx.new_page()
        cdp = ctx.new_cdp_session(pg)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 6})
        pg.goto(base + "/student/dashboard")
        pg.wait_for_timeout(6500)
        check("文書電腦（6 倍降速）CPU 測速太慢，載入一次就自動降級", pg.evaluate("document.documentElement.getAttribute('data-perf')") == "lite")
        check("降級後出現提示", pg.locator(".perf-toast").count() == 1)
        check("降級後沒有無限循環動畫", pg.evaluate(INFINITE) == 0, pg.evaluate(INFINITE))
        check("降級後毛玻璃關閉", pg.evaluate(BLUR) in ("none", ""), f"一般={blur_normal} 降級={pg.evaluate(BLUR)}")
        check("降級後折射濾鏡關閉", pg.evaluate("document.documentElement.classList.contains('lens')") is False)
        pg.locator(".perf-toast button", has_text="改回全開").click()
        check("按「改回全開」恢復", pg.evaluate("document.documentElement.getAttribute('data-perf')") is None
              and pg.evaluate("localStorage.getItem('ui-perf')") == "full")
        pg.goto(base + "/student/dashboard")
        pg.wait_for_timeout(6500)
        check("全開後即使掉格也不再降級", pg.evaluate("document.documentElement.getAttribute('data-perf')") is None)
        ctx.close()
        # 3. 帳號選單的「特效」開關
        ctx = pp.new_context(br, base, "teacher")
        pg = ctx.new_page()
        pg.goto(base + "/teacher/dashboard")
        pg.wait_for_timeout(800)
        seg = pg.locator("[data-perf-set]")
        pg.evaluate("document.querySelector('.sv2-prefs')&&document.querySelector('#account-menu-panel')&&(document.querySelector('#account-menu-panel').hidden=false)")
        check("教職員帳號選單有「特效」三段開關", seg.count() == 3)
        seg.nth(2).evaluate("b => b.click()")
        check("選「精簡」立刻生效", pg.evaluate("document.documentElement.getAttribute('data-perf')") == "lite"
              and pg.evaluate(INFINITE) == 0)
        pg.reload()
        pg.wait_for_timeout(800)
        check("重新整理仍是精簡", pg.evaluate("document.documentElement.getAttribute('data-perf')") == "lite")
        pg.evaluate("window.perfGuard.setMode('auto')")
        check("改回自動後恢復", pg.evaluate("document.documentElement.getAttribute('data-perf')") is None)
        ctx.close()
        # 3b. 學生帳號選單的「特效」三段開關
        ctx = pp.new_context(br, base, "student")
        pg = ctx.new_page()
        pg.goto(base + "/student/dashboard")
        pg.wait_for_timeout(800)
        seg = pg.locator('.sv2-seg[data-k="ui-perf"] button')
        check("學生帳號選單有「特效」三段開關", seg.count() == 3)
        seg.nth(2).evaluate("b => b.click()")
        check("學生選「精簡」立刻生效", pg.evaluate("document.documentElement.getAttribute('data-perf')") == "lite"
              and pg.evaluate("document.documentElement.getAttribute('data-glass')") == "solid")
        seg.nth(0).evaluate("b => b.click()")
        check("學生改回自動後恢復", pg.evaluate("document.documentElement.getAttribute('data-perf')") is None)
        ctx.close()
        # 4. 系統減少動態
        ctx = pp.new_context(br, base, "student", {"reduced_motion": True})
        pg = ctx.new_page()
        pg.goto(base + "/student/dashboard")
        pg.wait_for_timeout(2500)
        check("系統減少動態時無限循環動畫為 0", pg.evaluate(INFINITE) == 0, pg.evaluate(INFINITE))
        check("系統減少動態不會把毛玻璃關掉", pg.evaluate(BLUR) == blur_normal, pg.evaluate(BLUR))
        ctx.close()
        br.close()
finally:
    site.terminate()
print("全部通過" if ok else "有失敗項目")
sys.exit(0 if ok else 1)
