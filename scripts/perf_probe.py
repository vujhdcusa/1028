"""效能量測腳本（2026-11-25，W10）：用系統內建 Edge 模擬「一般電腦」與「文書電腦」，量各角色主要頁面的卡頓。

用法（在專案根目錄，用專案的 .venv）：
    D:\\democase\\ai\\.venv\\Scripts\\python.exe scripts\\perf_probe.py            # 全部量測，約 30～40 分鐘
    D:\\democase\\ai\\.venv\\Scripts\\python.exe scripts\\perf_probe.py --quick    # 每角色只量 3 頁、只量 4 倍，幾分鐘
    D:\\democase\\ai\\.venv\\Scripts\\python.exe scripts\\perf_probe.py --roles student --rates 4 --no-variants

做了什麼：
1. 自己另起一個全新的假資料站（預設埠號 5731，記憶體資料庫，量完自動關掉）；不連任何現有站台。
   假資料站只會多加一個「科助」帳號（assistant_demo），其餘照 app/demo.py。
2. 只用 playwright＋系統內建 Edge（channel="msedge"），不下載任何東西。
3. 用 CDP `Emulation.setCPUThrottlingRate` 模擬 CPU 降速：1 倍＝一般電腦，4、6 倍＝文書電腦。
4. 每頁量三個階段：載入、靜置 2 秒（只剩背景動畫）、互動（捲到底再回頂＋該頁的拖曳／點擊）。
   記錄：長任務（超過 50 毫秒）次數與最長時間、畫面數（每秒）、掉格數與最長一格、
   版面重算次數與樣式重算次數（CDP Performance.getMetrics）、元素數量。
5. 學生端另外比較（預設 4 倍）：玻璃（清透）模式、深淺色、背景方塊動畫、減少動態、折射濾鏡各自開關的差異。

限制（寫報告時要一併說明）：
- 用的是無頭模式 Edge，GPU 合成與真實電腦有差；CPU 降速只降主執行緒，不降 GPU，因此偏重量測「JavaScript／樣式／版面」，
  玻璃（backdrop-filter）與折射濾鏡這類吃 GPU 的效果，在真實的文書電腦（內顯、記憶體小）可能比這裡更嚴重。
- 量測時電腦上若有別的工作在跑，數字會偏高；同一組條件請看相對差異，不要看單一絕對值。
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PORT = 5731
PASSWORD = "demo2026"
PERF_MODE = ""  # --perf-mode 設定：full＝特效全開（不自動降級）、lite＝精簡、空白＝照預設（自動）

# 各角色要量的頁面：(路徑, 互動種類清單)
PAGES = {
    "student": [
        "/student/dashboard", "/student/learning-profile", "/student/graduation-check", "/student/targets",
        "/student/portfolio", "/student/files", "/student/attendance-records", "/student/internship-resume",
        "/student/autobiography/overview", "/student/agent/issues", "/calendar", "/forms", "/notifications", "/help",
    ],
    "teacher": [
        "/teacher/dashboard", "/teacher/roster", "/teacher/graduation", "/teacher/targets", "/teacher/term-review",
        "/teacher/students/1", "/calendar", "/forms", "/notifications", "/help",
    ],
    "assistant": [  # 科助：科辦帳號但職稱為科助
        "/staff/dashboard", "/staff/students", "/staff/classes", "/staff/certificates", "/staff/forms",
        "/grade-overview", "/calendar",
    ],
    "chief": [  # 主任：科辦帳號、職稱主任
        "/staff/dashboard", "/grade-overview", "/staff/meeting", "/staff/students", "/staff/classes",
        "/staff/term-review", "/staff/transfer-students", "/staff/forms", "/staff/activity", "/calendar",
        "/staff/assistant-permissions", "/staff/certificates",
    ],
    "admin": [
        "/admin/dashboard", "/admin/accounts", "/admin/classes", "/admin/curriculum", "/admin/programs",
        "/admin/schools", "/admin/agent", "/admin/audit-logs", "/admin/login-logs", "/admin/ai-runs", "/admin/ai",
        "/admin/ocr", "/admin/storage", "/admin/security-check", "/admin/announcements", "/admin/google-workspace",
    ],
}
LOGIN = {  # 角色 → (登入頁, 快速登入帳號)
    "student": ("/login", "student_demo"),
    "teacher": ("/staff/login", "teacher_demo"),
    "assistant": ("/staff/login", "assistant_demo"),
    "chief": ("/staff/login", "staff_demo"),
    "admin": ("/admin/login", "admin_demo"),
}
QUICK_PAGES = {
    "student": ["/student/dashboard", "/student/targets", "/calendar"],
    "teacher": ["/teacher/dashboard", "/teacher/roster", "/calendar"],
    "assistant": ["/staff/dashboard", "/staff/students", "/calendar"],
    "chief": ["/staff/dashboard", "/grade-overview", "/calendar"],
    "admin": ["/admin/dashboard", "/admin/accounts", "/admin/audit-logs"],
}

# 學生端比較條件：名稱 → 設定（localStorage 鍵值、額外 CSS、是否減少動態）
VARIANTS = {
    "基準（預設）": {},
    "玻璃：不透明（ui-glass-v=100）": {"ls": {"ui-glass-v": "100"}},
    "玻璃：全清透（ui-glass-v=0）": {"ls": {"ui-glass-v": "0"}},
    "玻璃：預設值 40": {"ls": {"ui-glass-v": "40"}},
    "折射濾鏡關（ui-lens=off）": {"ls": {"ui-lens": "off"}},
    "淺色": {"ls": {"ui-theme": "light"}},
    "深色": {"ls": {"ui-theme": "dark"}},
    "背景方塊關（CSS 隱藏）": {"css": ".bg-squares{display:none!important}"},
    "減少動態開（系統設定）": {"reduced_motion": True},
    "全部特效關（不透明＋無濾鏡＋無方塊＋減少動態）": {
        "ls": {"ui-glass-v": "100", "ui-lens": "off"}, "css": ".bg-squares{display:none!important}", "reduced_motion": True},
}
VARIANT_PAGES = ["/student/dashboard", "/student/targets", "/calendar"]

INIT_JS = r"""
(() => {
  window.__lt = [];
  try {
    new PerformanceObserver((list) => { for (const e of list.getEntries()) window.__lt.push([e.startTime, e.duration]); })
      .observe({ type: "longtask", buffered: true });
  } catch (e) { window.__ltError = String(e); }
  window.__raf = []; window.__rafOn = false;
  const tick = (t) => { if (window.__rafOn) window.__raf.push(t); requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  window.__perfStart = () => { window.__lt.length = 0; window.__raf.length = 0; window.__rafOn = true; };
  window.__perfStop = () => {
    window.__rafOn = false;
    const f = window.__raf.slice(), gaps = [];
    for (let i = 1; i < f.length; i++) gaps.push(f[i] - f[i - 1]);
    const span = f.length > 1 ? f[f.length - 1] - f[0] : 0;
    return {
      longtasks: window.__lt.slice(),
      frames: f.length, span: span,
      gaps: gaps,
    };
  };
})();
"""

# 假資料站：照 app/demo.py，多加一個科助帳號；量完由主程式關掉
SERVER_CODE = r"""
import sys
from pathlib import Path
root = Path(sys.argv[1]); port = int(sys.argv[2])
sys.path.insert(0, str(root)); sys.path.insert(0, str(root / "scripts"))
from app import demo
from app.extensions import db
from app.models import User
app = demo.create_local_demo_app()
app.config["DEMO_ACCOUNTS"] = list(app.config["DEMO_ACCOUNTS"]) + [
    {"role": "staff", "label": "科助", "username": "assistant_demo", "password": "demo2026", "name": "合成科助"}]
with app.app_context():
    u = User(username="assistant_demo", display_name="合成科助", role="staff", job_title="科助")
    u.set_password("demo2026")
    db.session.add(u); db.session.commit()
app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
"""


def start_site(port: int) -> subprocess.Popen:
    log = tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False, encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-c", SERVER_CODE, str(ROOT), str(port)], stdout=log, stderr=log,
                            env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/login", timeout=2)
            return proc
        except Exception:
            if proc.poll() is not None:
                raise SystemExit(f"假資料站啟動失敗，紀錄：{log.name}")
            time.sleep(1)
    proc.kill()
    raise SystemExit("假資料站 120 秒內沒起來")


def percentile(values, q):
    if not values:
        return 0
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * q))]


def summarize(raw: dict, wall_ms: float) -> dict:
    gaps = raw["gaps"]
    lt = [d for _, d in raw["longtasks"]]
    return {
        "longtask_count": len(lt),
        "longtask_max_ms": round(max(lt), 1) if lt else 0,
        "longtask_total_ms": round(sum(lt), 1),
        "fps": round(raw["frames"] / (raw["span"] / 1000), 1) if raw["span"] > 0 else 0,
        "dropped_frames": sum(1 for g in gaps if g > 33.4),  # 超過 2 格（約 33 毫秒）算掉格
        "worst_frame_ms": round(max(gaps), 1) if gaps else 0,
        "p95_frame_ms": round(percentile(gaps, 0.95), 1),
        "wall_ms": round(wall_ms),
    }


def cdp_metrics(cdp) -> dict:
    return {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}


def metric_delta(a: dict, b: dict) -> dict:
    def d(key, scale=1.0):
        return round((b.get(key, 0) - a.get(key, 0)) * scale, 1)
    return {
        "layout_count": int(d("LayoutCount")),
        "recalc_style_count": int(d("RecalcStyleCount")),
        "layout_ms": d("LayoutDuration", 1000),
        "recalc_style_ms": d("RecalcStyleDuration", 1000),
        "script_ms": d("ScriptDuration", 1000),
        "task_ms": d("TaskDuration", 1000),
    }


def scroll_round_trip(page) -> int:
    """捲到底再回頂，回傳捲動格數。用滑鼠滾輪，和使用者實際操作一樣會觸發合成捲動。"""
    height = page.evaluate("Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)")
    view = page.evaluate("window.innerHeight")
    steps = max(0, min(40, -(-(height - view) // 500)))
    page.mouse.move(720, 450)
    for _ in range(steps):
        page.mouse.wheel(0, 500)
        page.wait_for_timeout(45)
    page.wait_for_timeout(150)
    for _ in range(steps):
        page.mouse.wheel(0, -500)
        page.wait_for_timeout(45)
    page.wait_for_timeout(150)
    return steps


def drag(page, handle, dx, dy, steps=18):
    box = handle.bounding_box()
    if not box:
        return False
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    for i in range(1, steps + 1):
        page.mouse.move(x + dx * i / steps, y + dy * i / steps)
        page.wait_for_timeout(16)
    page.mouse.up()
    return True


def page_interactions(page, path: str) -> list[str]:
    """該頁特有的拖曳／點擊互動；回傳實際做了哪些。"""
    done = []
    page.evaluate("window.scrollTo(0, 0)")
    # 學生首頁：散落的紙張拖曳（pointer 事件＋requestAnimationFrame 重畫＋甩出去的慣性）
    sheets = page.locator("[data-sheet]:visible")
    if sheets.count():
        for i in range(min(3, sheets.count())):
            if drag(page, sheets.nth(i), 180 * (1 if i % 2 == 0 else -1), 90):
                page.wait_for_timeout(500)
        done.append("拖曳散落紙張×3（含甩出慣性）")
    # 五年拼圖桌的片
    pieces = page.locator("[data-year-puzzle] [data-piece]:visible, [data-year-puzzle] .puzzle-piece:visible")
    if pieces.count():
        drag(page, pieces.first, 120, 60)
        done.append("拖曳拼圖片")
    # 志願排序握把
    grip = page.locator("[data-preference-grip]:visible")
    if grip.count():
        drag(page, grip.first, 0, 70, steps=14)
        page.wait_for_timeout(400)
        done.append("拖曳志願排序握把")
    # 側欄收合（教職員）
    toggle = page.locator("[data-sidebar-collapse]:visible")
    if toggle.count():
        for _ in range(4):
            toggle.first.click()
            page.wait_for_timeout(420)
        done.append("側欄收合／展開×4")
    # 月曆：滑過格子（hover 樣式）
    cells = page.locator(".smonth__cell:visible")
    if cells.count():
        page.locator("#schedule-month").scroll_into_view_if_needed()
        for i in range(min(cells.count(), 21)):
            box = cells.nth(i).bounding_box()
            if box:
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=3)
                page.wait_for_timeout(20)
        done.append("月曆滑過 21 格")
    # 帳號選單（學生端：外觀設定面板）開關
    menu = page.locator("[data-account-menu] summary:visible, .masthead__account:visible").first
    if menu.count():
        try:
            for _ in range(2):
                menu.click(timeout=800)
                page.wait_for_timeout(250)
            done.append("開關帳號選單×2")
        except Exception:
            pass
    return done


def measure_page(context, base, path, rate, label_cond="") -> dict:
    page = context.new_page()
    cdp = context.new_cdp_session(page)
    cdp.send("Performance.enable")
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": rate})
    result = {"path": path, "rate": rate}
    try:
        t0 = time.perf_counter()
        page.goto(base + path, wait_until="load", timeout=60000)
        result["load_ms"] = round((time.perf_counter() - t0) * 1000)
        page.wait_for_timeout(800)
        # 載入期長任務（buffered 觀察者會補上載入時的）
        load_lt = page.evaluate("window.__lt.map(x => x[1])")
        result["load_longtask_count"] = len(load_lt)
        result["load_longtask_max_ms"] = round(max(load_lt), 1) if load_lt else 0
        result["elements"] = page.evaluate("document.getElementsByTagName('*').length")
        result["dom_depth_max"] = page.evaluate(
            "(()=>{let m=0;for(const e of document.querySelectorAll('*')){let d=0,n=e;while(n=n.parentElement)d++;if(d>m)m=d;}return m;})()")
        result["animated_squares"] = page.evaluate("document.querySelectorAll('.bg-squares span').length")
        result["backdrop_filter_elements"] = page.evaluate(
            "[...document.querySelectorAll('body *')].filter(e=>{const s=getComputedStyle(e);return (s.backdropFilter&&s.backdropFilter!=='none')||(s.webkitBackdropFilter&&s.webkitBackdropFilter!=='none')}).length")
        result["filter_elements"] = page.evaluate(
            "[...document.querySelectorAll('body *')].filter(e=>{const s=getComputedStyle(e);return s.filter&&s.filter!=='none'}).length")

        # 階段二：靜置 2 秒（只剩背景動畫與常駐腳本）
        a = cdp_metrics(cdp)
        page.evaluate("window.__perfStart()")
        t0 = time.perf_counter()
        page.wait_for_timeout(2000)
        raw = page.evaluate("window.__perfStop()")
        result["idle"] = {**summarize(raw, (time.perf_counter() - t0) * 1000), **metric_delta(a, cdp_metrics(cdp))}

        # 階段三：互動（捲動＋該頁拖曳／點擊）
        a = cdp_metrics(cdp)
        page.evaluate("window.__perfStart()")
        t0 = time.perf_counter()
        steps = scroll_round_trip(page)
        scroll_raw_lt = page.evaluate("window.__lt.length")
        extra = page_interactions(page, path)
        raw = page.evaluate("window.__perfStop()")
        result["interact"] = {**summarize(raw, (time.perf_counter() - t0) * 1000), **metric_delta(a, cdp_metrics(cdp)),
                              "scroll_steps": steps, "actions": extra, "scroll_longtasks": scroll_raw_lt}
        result["scroll_height"] = page.evaluate("document.documentElement.scrollHeight")
    except Exception as error:  # 單頁失敗不影響其他頁
        result["error"] = f"{type(error).__name__}: {str(error)[:200]}"
    finally:
        try:
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
        except Exception:
            pass
        page.close()
    return result


def new_context(browser, base, role, variant=None):
    variant = variant or {}
    context = browser.new_context(viewport={"width": 1440, "height": 900},
                                  reduced_motion="reduce" if variant.get("reduced_motion") else "no-preference",
                                  color_scheme="light", locale="zh-TW")
    context.add_init_script(INIT_JS)
    ls = dict(variant.get("ls") or {})
    if PERF_MODE:  # 2026-11-25：量「特效」開關的三種狀態（auto 會在載入後自動降級，量到的是降級前後混合，通常用 full 或 lite）
        ls.setdefault("ui-perf", PERF_MODE)
    if ls:
        context.add_init_script("try{" + "".join(f"localStorage.setItem({k!r},{v!r});" for k, v in ls.items()) + "}catch(e){}")
    login_path, username = LOGIN[role]
    page = context.new_page()
    page.goto(base + login_path)
    page.locator(f"form:has(input[name=username][value={username}]) button[type=submit]").first.click()
    page.wait_for_load_state()
    page.close()
    if variant.get("css"):
        css = variant["css"]
        context.add_init_script(
            "document.addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');s.textContent="
            + json.dumps(css) + ";document.head.appendChild(s)});")
    return context


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="假資料站埠號（不可用 5013、5019、5021、5097）")
    parser.add_argument("--rates", default="1,4,6", help="CPU 降速倍率，逗號分隔")
    parser.add_argument("--roles", default=",".join(PAGES), help="要量的角色")
    parser.add_argument("--pages", default="", help="只量這些路徑（逗號分隔），例如 /student/dashboard,/teacher/dashboard")
    parser.add_argument("--perf-mode", default="", choices=["", "auto", "full", "lite"], help="帳號選單「特效」設定；full 量純程式修正的效果，lite 量自動降級後的穩定狀態")
    parser.add_argument("--quick", action="store_true", help="每角色只量 3 頁、只量 4 倍、不做學生比較")
    parser.add_argument("--no-variants", action="store_true", help="不做學生端條件比較")
    parser.add_argument("--variant-rate", type=int, default=4, help="學生端條件比較用的降速倍率")
    parser.add_argument("--out", default=str(ROOT / "docs" / "05_交接與專案管理" / "效能量測原始資料_2026-11-25.json"))
    args = parser.parse_args()
    global PERF_MODE
    PERF_MODE = args.perf_mode
    if args.port in (5013, 5019, 5021, 5097):
        raise SystemExit("這些埠號是現有展示站，不可使用")
    rates = [4] if args.quick else [int(x) for x in args.rates.split(",")]
    roles = [r for r in args.roles.split(",") if r in PAGES]

    from playwright.sync_api import sync_playwright

    base = f"http://127.0.0.1:{args.port}"
    site = start_site(args.port)
    data = {"port": args.port, "rates": rates, "pages": [], "variants": [], "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    out_path = Path(args.out)

    def save():
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True,
                                         args=["--disable-background-timer-throttling", "--disable-renderer-backgrounding"])
            data["browser"] = browser.version
            for role in roles:
                pages = QUICK_PAGES[role] if args.quick else PAGES[role]
                if args.pages:
                    pages = [x for x in pages if x in args.pages.split(",")]
                    if not pages:
                        continue
                context = new_context(browser, base, role)
                for rate in rates:
                    for path in pages:
                        r = measure_page(context, base, path, rate)
                        r["role"] = role
                        data["pages"].append(r)
                        it = r.get("interact", {})
                        print(f"[{role}] {rate}x {path}: 元素 {r.get('elements')} 互動 fps {it.get('fps')} "
                              f"長任務 {it.get('longtask_count')}（最長 {it.get('longtask_max_ms')}ms） {r.get('error', '')}", flush=True)
                        save()
                context.close()
            if not args.quick and not args.no_variants and "student" in roles:
                for name, variant in VARIANTS.items():
                    context = new_context(browser, base, "student", variant)
                    for path in VARIANT_PAGES:
                        r = measure_page(context, base, path, args.variant_rate)
                        r["variant"] = name
                        data["variants"].append(r)
                        it = r.get("interact", {})
                        print(f"[比較 {name}] {path}: 靜置 fps {r.get('idle', {}).get('fps')} 互動 fps {it.get('fps')} "
                              f"長任務 {it.get('longtask_count')}（最長 {it.get('longtask_max_ms')}ms）", flush=True)
                        save()
                    context.close()
            browser.close()
        data["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save()
    finally:
        site.terminate()  # 量完關站
        try:
            site.wait(10)
        except subprocess.TimeoutExpired:
            site.kill()
    print("完成，原始資料：", out_path)


if __name__ == "__main__":
    main()
