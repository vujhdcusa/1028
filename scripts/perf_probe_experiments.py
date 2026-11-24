r"""針對性實驗（2026-11-25，W10）：在 perf_probe.py 找出的卡頓頁面上，注入 CSS 或刪規則逐項關掉可疑效果，看哪一項才是主因。
用法：.venv\Scripts\python.exe scripts\perf_probe_experiments.py（埠號 5731，量完自動關站，約 8 分鐘）。只量測、不改程式。"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
import sys, json
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(ROOT / "scripts"))
import perf_probe as pp
from playwright.sync_api import sync_playwright
PORT=5731; base=f"http://127.0.0.1:{PORT}"
DROP_RULES = "document.addEventListener('DOMContentLoaded',()=>{for(const sh of document.styleSheets){let r;try{r=sh.cssRules}catch(e){continue}for(let i=r.length-1;i>=0;i--){const t=r[i].selectorText||'';if(%s)sh.deleteRule(i)}}});"
exps = [
 ("A 學生首頁靜置", "student", "/student/dashboard", 4, [
   ("基準", {}),
   ("關火柴人動畫 .desk__me", {"css": ".desk__me,.desk__me *{animation:none!important}"}),
   ("關方塊動畫", {"css": ".bg-squares span{animation:none!important}"}),
   ("關火柴人＋方塊", {"css": ".desk__me,.desk__me *,.bg-squares span{animation:none!important}"}),
   ("關所有 CSS 動畫", {"css": "*,*::before,*::after{animation:none!important}"}),
 ]),
 ("B 實習履歷捲動", "student", "/student/internship-resume", 4, [
   ("基準", {}),
   ("關方塊", {"css": ".bg-squares{display:none!important}"}),
   ("滑鼠指標事件關（沒有 :hover）", {"css": "html,body{pointer-events:none!important}"}),
   ("刪掉含 :has( 的規則", {"js": DROP_RULES % "t.includes(':has(')"}),
   ("刪掉含 :hover 的規則", {"js": DROP_RULES % "t.includes(':hover')"}),
   ("backdrop-filter 全關", {"css": "*{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}"}),
   ("background-attachment 改 scroll", {"css": "html,body,[data-ui]{background-attachment:scroll!important}"}),
 ]),
 ("C 教職員側欄收合", "teacher", "/teacher/dashboard", 4, [
   ("基準", {}),
   ("關 transition", {"css": "*,*::before,*::after{transition:none!important}"}),
   ("側欄與頂欄 backdrop-filter 關", {"css": ".topbar,.sidebar{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}"}),
   ("關方塊", {"css": ".bg-squares{display:none!important}"}),
 ]),
 ("D 固定背景捲動（6 倍）", "student", "/student/targets", 6, [
   ("基準", {}),
   ("background-attachment 改 scroll", {"css": "html,body,[data-ui]{background-attachment:scroll!important}"}),
   ("backdrop-filter 全關", {"css": "*{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}"}),
   ("關方塊＋固定背景改 scroll", {"css": ".bg-squares{display:none!important} html,body,[data-ui]{background-attachment:scroll!important}"}),
 ]),
 ("D2 固定背景捲動（6 倍）", "student", "/student/dashboard", 6, [
   ("基準", {}),
   ("background-attachment 改 scroll", {"css": "html,body,[data-ui]{background-attachment:scroll!important}"}),
 ]),
]
site=pp.start_site(PORT); out=[]
try:
  with sync_playwright() as pw:
    br=pw.chromium.launch(channel="msedge",headless=True,args=["--disable-background-timer-throttling","--disable-renderer-backgrounding"])
    for title,role,path,rate,conds in exps:
        print("==",title,path,rate,flush=True)
        for name,v in conds:
            ctx=pp.new_context(br,base,role,{"css":v.get("css")} if v.get("css") else {})
            if v.get("js"): ctx.add_init_script(v["js"])
            rs=[pp.measure_page(ctx,base,path,rate) for _ in range(2)]  # 量兩次取較小的任務時間
            ctx.close()
            best=min(rs,key=lambda r:r["interact"]["task_ms"])
            i=best["interact"];s=best["idle"]
            line=dict(exp=title,cond=name,idle_task=s["task_ms"],idle_layout=s["layout_count"],idle_rs=s["recalc_style_count"],idle_fps=s["fps"],int_task=i["task_ms"],int_style=i["recalc_style_ms"],int_layout=i["layout_ms"],int_fps=i["fps"],drop=i["dropped_frames"],worst=i["worst_frame_ms"],lt=i["longtask_count"],ltmax=i["longtask_max_ms"],ltsum=i["longtask_total_ms"])
            out.append(line); print(json.dumps(line,ensure_ascii=False),flush=True)
    br.close()
finally:
    site.terminate()
json.dump(out,open(ROOT / "docs" / "05_交接與專案管理" / "效能量測_針對性實驗_2026-11-25.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
