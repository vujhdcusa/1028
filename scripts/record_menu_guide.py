"""錄每個選單的操作動畫：滑鼠移到左側選單→點下去→頁面打開→依序指出這頁 1～3 個重點（用頁面本來的導覽說明）。
用法：python rec.py 輸出資料夾 [角色,角色] [每個角色最多幾個]"""
import os, sys, json, io
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw, ImageFont

B = "http://127.0.0.1:5150"
OUT = sys.argv[1]
ONLY = sys.argv[2].split(",") if len(sys.argv) > 2 and sys.argv[2] else None
LIMIT = int(sys.argv[3]) if len(sys.argv) > 3 else 999
ROLES = [("student", "學生", "111534903", "/login", "/student/dashboard"),
         ("teacher", "導師", "teacher01", "/login", None),
         ("chief", "科主任", "chief01", "/login", None),
         ("staff", "科助", "staff01", "/login", None),
         ("admin", "系統管理員", "admin", "/admin/login", None)]
W, H = 1280, 800
GW = 640
BAR = 58
GH = int(H * GW / W) + BAR
FONT = ImageFont.truetype(r"C:\Windows\Fonts\msjh.ttc", 18)
MAX_STEPS = 3

CUR_JS = r"""()=>{ if(document.getElementById('gcur'))return;
 const c=document.createElement('div');c.id='gcur';
 c.innerHTML='<svg width="30" height="30" viewBox="0 0 24 24"><path d="M3 2l7 19 2.6-7.4L20 11z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
 c.style.cssText='position:fixed;left:640px;top:400px;z-index:2147483647;pointer-events:none;transform:translate(-3px,-2px)';
 document.body.appendChild(c);
 const r=document.createElement('div');r.id='gring';
 r.style.cssText='position:fixed;z-index:2147483646;pointer-events:none;border:3px solid #e8590c;border-radius:10px;display:none;box-shadow:0 0 0 4px rgba(232,89,12,.18)';
 document.body.appendChild(r);
 const k=document.createElement('div');k.id='gclick';
 k.style.cssText='position:fixed;z-index:2147483646;pointer-events:none;width:36px;height:36px;margin:-18px 0 0 -18px;border-radius:50%;background:rgba(232,89,12,.4);display:none';
 document.body.appendChild(k);
 const s=document.createElement('style');
 s.textContent='.tour,.tour-invite{display:none!important} *{transition-duration:0s!important;animation-duration:0s!important;caret-color:transparent}';
 document.head.appendChild(s);}"""

STEPS_JS = r"""(maxSteps)=>{const vis=e=>{const r=e.getBoundingClientRect();return r.width>8&&r.height>8&&r.top>=60&&r.bottom<=790&&r.left>200&&getComputedStyle(e).visibility!='hidden'};
 const main=document.querySelector('main')||document.body;
 const hh=(main.querySelector('h1')||document.querySelector('h1')); let h1='';
 if(hh){const c=hh.cloneNode(true); c.querySelectorAll('button,a,.sr-only,.visually-hidden,[aria-hidden=true]').forEach(x=>x.remove()); h1=c.textContent.replace(/\s+/g,' ').trim().slice(0,30);}
 let list=[...main.querySelectorAll('[data-tour]')].filter(vis).sort((a,b)=>(+a.dataset.tourOrder||99)-(+b.dataset.tourOrder||99));
 // 第一步常是整個頁首；後面還有步驟時略過太大的區塊，讓滑鼠指到真正能按的地方
 let steps=list.map(e=>({e,text:e.dataset.tour.replace(/\s+/g,' ').trim()})).slice(0,maxSteps);
 if(!steps.length){const e=[...main.querySelectorAll('a.button,button.button,.button,button[type=submit],input[type=file],select,input[type=search],table')].filter(vis)[0];
   if(e) steps=[{e,text:''}];}
 return {h1, steps:steps.map((s,i)=>{s.e.setAttribute('data-gpick',String(i));const r=s.e.getBoundingClientRect();
   return {i,text:s.text,x:r.x,y:r.y,width:r.width,height:r.height,tag:s.e.tagName}})}}"""

ITEMS_JS = r"""()=>{const out=[];document.querySelectorAll('nav.sidebar__scroll a[href^="/"]').forEach(a=>{
 const g=a.closest('details,section,.sidebar__group');
 const gh=g?(g.querySelector('summary,h2,h3,.sidebar__group-title')||{}).textContent:'';
 out.push({label:a.textContent.replace(/\s+/g,' ').trim(),href:a.getAttribute('href'),group:(gh||'').replace(/\s+/g,' ').trim()})});return out}"""


def setcur(pg, x, y, click=False):
    pg.evaluate("([x,y,c])=>{const g=document.getElementById('gcur');g.style.left=x+'px';g.style.top=y+'px';"
                "const k=document.getElementById('gclick');k.style.display=c?'block':'none';k.style.left=x+'px';k.style.top=y+'px';}",
                [x, y, click])


def ring(pg, box):
    pg.evaluate("(b)=>{const r=document.getElementById('gring');if(!b){r.style.display='none';return}r.style.display='block';"
                "r.style.left=(b.x-5)+'px';r.style.top=(b.y-5)+'px';r.style.width=(b.width+10)+'px';r.style.height=(b.height+10)+'px';}", box)


def wrap(text, width):
    lines, line = [], ""
    for ch in text:
        if FONT.getlength(line + ch) > width:
            lines.append(line)
            line = ch
        else:
            line += ch
    return lines + ([line] if line else [])


def shot(pg, cap):
    im = Image.open(io.BytesIO(pg.screenshot())).convert("RGB").resize((GW, GH - BAR), Image.LANCZOS)
    fr = Image.new("RGB", (GW, GH), "#1f2937")
    fr.paste(im, (0, 0))
    lines = wrap(cap, GW - 24) if cap else []
    if len(lines) > 2:
        lines = [lines[0], lines[1][:-1] + "…"]
    top = GH - BAR + (18 if len(lines) == 1 else 6)
    for i, line in enumerate(lines):
        ImageDraw.Draw(fr).text((12, top + i * 24), line, fill="#ffffff", font=FONT)
    return fr


def move(pg, frames, a, b, cap, n=7):
    for i in range(1, n + 1):
        t = i / n
        t = t * t * (3 - 2 * t)
        setcur(pg, a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        frames.append((shot(pg, cap), 60))


def prep(pg):
    pg.wait_for_load_state("networkidle")
    pg.wait_for_timeout(250)
    pg.evaluate(CUR_JS)


def save_gif(frames, path):
    pal = frames[-1][0].convert("P", palette=Image.ADAPTIVE, colors=96)
    imgs = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f, _ in frames]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=[d for _, d in frames], loop=0, optimize=True, disposal=1)


manifest = []
with sync_playwright() as p:
    br = p.chromium.launch()
    for role, rname, u, lp, start in ROLES:
        if ONLY and role not in ONLY:
            continue
        ctx = br.new_context(viewport={"width": W, "height": H}, color_scheme="light", locale="zh-TW")
        pg = ctx.new_page()
        pg.goto(B + lp)
        pg.locator(f"form:has(input[name=username][value='{u}']) button[type=submit]").first.click()
        pg.wait_for_load_state("networkidle")
        home = start or pg.url.replace(B, "")
        pg.goto(B + home)
        prep(pg)
        items = pg.evaluate(ITEMS_JS)
        os.makedirs(os.path.join(OUT, role), exist_ok=True)
        for n, it in enumerate(items[:LIMIT], 1):
            name = f"{n:02d}"
            try:
                pg.goto(B + home)
                prep(pg)
                a = pg.locator(f'nav.sidebar__scroll a[href="{it["href"]}"]').first
                a.scroll_into_view_if_needed()
                bx = a.bounding_box()
                frames = []
                cap1 = f"{rname}｜點左側選單「{it['label']}」"
                setcur(pg, 700, 430)
                frames.append((shot(pg, cap1), 500))
                tgt = (bx["x"] + min(60, bx["width"] / 2), bx["y"] + bx["height"] / 2)
                move(pg, frames, (700, 430), tgt, cap1, 8)
                ring(pg, bx)
                frames.append((shot(pg, cap1), 400))
                setcur(pg, *tgt, click=True)
                frames.append((shot(pg, cap1), 250))
                a.click()
                prep(pg)
                setcur(pg, *tgt)
                info = pg.evaluate(STEPS_JS, MAX_STEPS)
                h1 = info["h1"] or it["label"]
                frames.append((shot(pg, f"打開「{h1}」"), 1000))
                pos = tgt
                hints = []
                for st in info["steps"]:
                    pt = (st["x"] + min(st["width"] / 2, 140), st["y"] + min(st["height"] / 2, 22))
                    hint = st["text"] or f"「{h1}」的主要功能在這裡"
                    hints.append(hint)
                    ring(pg, None)
                    move(pg, frames, pos, pt, hint, 7)
                    if st["tag"] not in ("INPUT", "SELECT", "TABLE"):
                        try:
                            pg.hover(f'[data-gpick="{st["i"]}"]', timeout=1200)
                        except Exception:
                            pass
                    ring(pg, {k: st[k] for k in ("x", "y", "width", "height")})
                    setcur(pg, *pt, click=True)
                    frames.append((shot(pg, hint), 200))
                    setcur(pg, *pt)
                    frames.append((shot(pg, hint), 1500 + min(len(hint), 40) * 40))
                    pos = pt
                if not info["steps"]:
                    frames.append((shot(pg, f"打開「{h1}」"), 1500))
                key = frames[-1][0]
                key.save(os.path.join(OUT, role, name + ".png"), optimize=True)
                save_gif(frames, os.path.join(OUT, role, name + ".gif"))
                manifest.append({"role": role, "role_name": rname, "no": n, "group": it["group"] or it["label"], "label": it["label"],
                                 "href": it["href"], "title": h1, "hints": hints, "gif": f"{role}/{name}.gif",
                                 "png": f"{role}/{name}.png", "frames": len(frames),
                                 "seconds": round(sum(d for _, d in frames) / 1000, 1)})
                print(role, name, it["label"], "→", h1, "|", " / ".join(h[:18] for h in hints), flush=True)
            except Exception as e:
                print("FAIL", role, name, it["label"], repr(e)[:160], flush=True)
                manifest.append({"role": role, "role_name": rname, "no": n, "group": it["group"] or it["label"], "label": it["label"],
                                 "href": it["href"], "error": repr(e)[:200]})
        ctx.close()
    br.close()

mp = os.path.join(OUT, "manifest.json")
old = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else []
done_roles = {m["role"] for m in manifest}
old = [m for m in old if m["role"] not in done_roles]
json.dump(old + manifest, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
