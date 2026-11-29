"""依角色產生使用案例圖（人形＋功能橢圓），樣式參考歷屆專題報告書。
2026-11-30 版：人形在中間、橢圓分左右兩欄，字級加大（投影用）。

修改方式：只要改下面 ROLES 的內容，再執行
    python D-01-use-case-by-role_2026-11-30.py
就會重新產生 D-01-use-case-<角色>_2026-11-30.svg 與 .png。

每個功能寫成 (主標題, 括號說明, 是否為後續功能)：
- 括號說明可留空字串 ""。
- 後續功能（例如 Phase 2）會畫成虛線橢圓。
"""
import os
import subprocess
from html import escape

ROLES = [
    {
        "file": "D-01-use-case-student_2026-11-30",
        "actor": "學生",
        "color": "#DBEAFE",
        "title": "學生",
        "items": [
            ("選目標校系", "二技、插大、地圖找學校；加目標不跳頁", False),
            ("看準備度", "基本分 20＋依簡章配分 80；點入看缺少", False),
            ("看引導卡片與公告", "首頁提示下一步；二技公告與老師的提醒", False),
            ("上傳學習資料", "成績單、證照；本機 OCR 後逐項核對確認", False),
            ("我的資料總覽", "分類卡：成績單、證照、獎狀、實習、學習檔案", False),
            ("新增經歷", "可套常用範本與名稱建議", False),
            ("貼上匯入學校資料", "成績、獎懲、缺曠；缺曠合計不送 AI", False),
            ("畢業門檻積木牆", "三張證照、必修、選修、總學分共 6 塊", False),
            ("備審資料", "各校備審進度、缺件比對、備審 A4 與自傳", False),
            ("送審與查看老師註解", "回覆註解、依建議修改後重新送審", False),
            ("查看送審狀態", "看各狀態件數；被退回的看原因並去修改", False),
            ("看招生時程月曆", "點日期看詳情；可訂閱 ICS", False),
            ("產出備審資料", "下載 Word 或 ZIP，先顯示準備下載提示", False),
            ("怎麼操作與下載表單", "網頁導覽、常見問題；下載科辦上架的表單", False),
            ("登出", "", False),
        ],
    },
    {
        "file": "D-01-use-case-teacher_2026-11-30",
        "actor": "班導師",
        "color": "#DCFCE7",
        "title": "班導師（虛線為後續功能）",
        "items": [
            ("工作台", "待審、已退回、已確認件數；班上誰需要關心", False),
            ("學生名單", "只能看本班學生；畢業門檻、目標校系", False),
            ("學生資料檢視", "頁首標示學生姓名學號；學習資料與缺件", False),
            ("學生自傳", "各校系自傳版本、修改者、送審狀態", False),
            ("實習履歷", "唯讀；專四前顯示開放說明", False),
            ("段落註解與修改自傳", "註解記錄是哪位老師；修改後學生要重新送審", False),
            ("確認送審版本", "確認或請學生修改；撤回要寫原因", False),
            ("二技公告與提醒學生", "看到四、五年級學生並可發提醒", False),
            ("查看本班缺曠合計", "只在本機計算，不送給 AI", False),
            ("表單下載與行事曆", "科辦上架、開放給老師的表單", False),
            ("切換身分", "兼科辦身分的老師在帳號選單切換", False),
            ("班級統計", "預計申請學校、完成度與缺件；Phase 2", True),
            ("登出", "", False),
        ],
    },
    {
        "file": "D-01-use-case-staff-assistant_2026-11-30",
        "actor": "科助",
        "color": "#EDE9FE",
        "title": "科助（各項科主任可在「科助權限」關掉）",
        "items": [
            ("表單管理", "建立、更新、改版；新表單待科主任核准上架", False),
            ("轉科案件核對", "核對班級與學年度，有錯附原因退回", False),
            ("確認轉學生抵免進度", "學生記錄進度，科辦確認", False),
            ("全年級學生", "成績、證照、缺曠、獎懲；看不到自傳與履歷", False),
            ("年級總覽", "專一到專五的統計，只算已確認的資料", False),
            ("達成率與預警", "按班、年級、入學學年度；名單與 Excel", False),
            ("發布校內公告", "有日期的公告進對象的行事曆", False),
            ("查看自己的操作紀錄", "科助只看得到自己的", False),
            ("登出", "", False),
        ],
    },
    {
        "file": "D-01-use-case-staff-chief_2026-11-30",
        "actor": "科主任",
        "color": "#EDE9FE",
        "title": "科主任（含副主任、代理主任）",
        "items": [
            ("核准表單上架", "新表單核准上架；重新上架、下架", False),
            ("轉科案件確認", "科助核對後由主任確認結案", False),
            ("確認轉學生抵免進度", "學生記錄進度，科辦或科主任確認", False),
            ("指派導師班級", "新增、移除導師負責的班級", False),
            ("科助權限與導師權限", "逐項開關科助、導師可以做的事", False),
            ("全年級學生唯讀檢視", "含自傳與實習履歷；標示延畢生", False),
            ("延畢生送審確認", "沒有班級的延畢生，代替導師確認或退回", False),
            ("達成率與預警", "點數字看名單；匯出 Excel 並留紀錄", False),
            ("年級總覽與學期回顧", "專一到專五的統計，只算已確認的資料", False),
            ("發布校內公告", "有日期的公告進對象的行事曆", False),
            ("查看全科辦操作紀錄", "看得到科助與全科辦的紀錄", False),
            ("登出", "", False),
        ],
    },
    {
        "file": "D-01-use-case-admin_2026-11-30",
        "actor": "系統\n管理者",
        "color": "#EDE9FE",
        "title": "系統管理者（開發者）",
        "items": [
            ("帳號與班級管理", "停用、改密碼、指派導師；帳號清單標延畢", False),
            ("身分組", "給老師、科辦帳號兼另一身分；本人可切換", False),
            ("批次新增學生", "上傳 CSV 或 Excel，預覽錯誤後確認建立", False),
            ("Google 登入設定", "只收學校信箱；學號第 4～6 碼 534 才自動建帳", False),
            ("校系與課程規則維護", "二技校系、學校地圖、修業科目表、證照規則", False),
            ("升學管道與簡章 Agent", "核對 AI 查到的招生資料，核准後發布公告", False),
            ("資管科最新活動 Agent", "排程每天、每週或關閉；立即更新；單則不顯示", False),
            ("轉科送核與建帳", "依學號查詢，沒有就建帳，送科助與主任核對", False),
            ("AI、OCR 設定與執行紀錄", "辨識裝置、AI 金鑰；次數與失敗，遮蔽姓名學號", False),
            ("功能開關", "電子獎狀、雙重驗證、新版版面等；只關不刪", False),
            ("顯示程式位置", "每頁列出路由、模板、樣式檔，點一下複製路徑", False),
            ("操作與登入紀錄查詢", "查看重要操作與資料異動；可依角色篩選", False),
            ("登出", "", False),
        ],
    },
]

FONT = "Microsoft JhengHei, Noto Sans TC, Arial, sans-serif"
STROKE = "#374151"
# 2026-11-30：改成人形在中間、功能橢圓分左右兩欄（橫式），字級加大，投影到大螢幕才看得清楚。
OVAL_W, ROW_H, GAP, TOP, SIDE, MID = 560, 92, 14, 90, 50, 360
W = SIDE * 2 + OVAL_W * 2 + MID
TITLE_PX, NOTE_PX, USABLE = 26, 19, 510


def _text_width(text, px):
    """估計文字寬度：中文一個字一格，英數約半格。"""
    return sum(px if ord(ch) > 0x2E80 else px * 0.55 for ch in text)


def _fit(text, px):
    """太長就把字級縮小到放得進橢圓（最小 14）。"""
    while px > 14 and _text_width(text, px) > USABLE:
        px -= 1
    return px


def svg_for(role):
    items = role["items"]
    left_n = (len(items) + 1) // 2
    rows = left_n
    content_h = rows * ROW_H + (rows - 1) * GAP
    h = TOP + content_h + 50
    cx, cy = W / 2, TOP + content_h / 2  # 人形中心
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
        f'font-family="{FONT}">',
        f'<rect width="{W}" height="{h}" fill="#FFFFFF"/>',
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{STROKE}"/></marker></defs>',
        f'<rect x="20" y="20" width="{W - 40}" height="{h - 40}" fill="none" stroke="#9CA3AF" stroke-width="1.5" rx="6"/>',
        f'<text x="40" y="58" font-size="22" fill="#374151">資管科智慧學習歷程系統－{escape(role["title"])}</text>',
    ]
    head_r = 66
    hy = cy - 70
    out.append(f'<circle cx="{cx}" cy="{hy}" r="{head_r}" fill="{role["color"]}" stroke="{STROKE}" stroke-width="3"/>')
    lines = role["actor"].split("\n")
    for k, line in enumerate(lines):
        dy = (k - (len(lines) - 1) / 2) * 32
        out.append(f'<text x="{cx}" y="{hy + dy + 10}" font-size="28" font-weight="bold" text-anchor="middle" '
                   f'fill="#111827">{escape(line)}</text>')
    body_top = hy + head_r
    out.append(f'<ellipse cx="{cx}" cy="{body_top + 52}" rx="38" ry="52" fill="#FFFFFF" stroke="{STROKE}" stroke-width="3"/>')
    hand_y = body_top + 45
    for sx in (-1, 1):
        out.append(f'<path d="M{cx + sx * 36},{hand_y} L{cx + sx * 78},{hand_y + 28}" stroke="{STROKE}" stroke-width="3" fill="none"/>')
        out.append(f'<circle cx="{cx + sx * 84}" cy="{hand_y + 32}" r="8" fill="#FFFFFF" stroke="{STROKE}" stroke-width="3"/>')
    leg_top = body_top + 100
    for sx in (-1, 1):
        x = cx + sx * 20
        out.append(f'<path d="M{x},{leg_top} L{x},{leg_top + 45} L{x + sx * 20},{leg_top + 45}" '
                   f'stroke="{STROKE}" stroke-width="3" fill="none"/>')
    for idx, (title, note, later) in enumerate(items):
        side = -1 if idx < left_n else 1
        row = idx if idx < left_n else idx - left_n
        y = TOP + row * (ROW_H + GAP)
        my = y + ROW_H / 2
        ox = SIDE if side < 0 else W - SIDE - OVAL_W
        ax, ay = cx + side * 92, hand_y + 32  # 箭頭起點：人形的左手或右手
        tip = ox + OVAL_W + 4 if side < 0 else ox - 4
        dash = ' stroke-dasharray="8 5"' if later else ""
        color = "#6B7280" if later else "#111827"
        out.append(f'<path d="M{ax},{ay} L{tip},{my}" stroke="{STROKE}" stroke-width="2" fill="none" '
                   f'marker-end="url(#arrow)"{dash}/>')
        out.append(f'<rect x="{ox}" y="{y}" width="{OVAL_W}" height="{ROW_H}" rx="{ROW_H / 2}" '
                   f'fill="#FFFFFF" stroke="{STROKE}" stroke-width="2.5"{dash}/>')
        tx = ox + OVAL_W / 2
        tpx = _fit(title, TITLE_PX)
        if note:
            npx = _fit("（" + note + "）", NOTE_PX)
            out.append(f'<text x="{tx}" y="{my - 6}" font-size="{tpx}" font-weight="bold" '
                       f'text-anchor="middle" fill="{color}">{escape(title)}</text>')
            out.append(f'<text x="{tx}" y="{my + 26}" font-size="{npx}" text-anchor="middle" '
                       f'fill="#374151">（{escape(note)}）</text>')
        else:
            out.append(f'<text x="{tx}" y="{my + 9}" font-size="{tpx}" font-weight="bold" '
                       f'text-anchor="middle" fill="{color}">{escape(title)}</text>')
    out.append("</svg>")
    return "\n".join(out), h


def to_png(svg_path, png_path, width, height):
    """用 Mermaid CLI 內建的 Chrome（puppeteer）把 SVG 轉成 PNG。"""
    script = os.path.join(os.path.dirname(svg_path), "_svg2png.cjs")
    with open(script, "w", encoding="utf-8") as f:
        f.write(
            "const path=require('path');\n"
            "const pp=require(path.join(process.env.APPDATA,'npm','node_modules','@mermaid-js','mermaid-cli',"
            "'node_modules','puppeteer'));\n"
            "(async()=>{const [svg,png,w,h]=process.argv.slice(2);"
            "const b=await pp.launch({headless:'new',args:['--no-sandbox','--disable-setuid-sandbox','--disable-gpu']});const p=await b.newPage();"
            "await p.setViewport({width:+w,height:+h,deviceScaleFactor:2});"
            "await p.goto('file:///'+path.resolve(svg).replace(/\\\\/g,'/'));"
            "await p.screenshot({path:png,clip:{x:0,y:0,width:+w,height:+h}});await b.close();})();\n"
        )
    try:
        subprocess.run(["node", script, svg_path, png_path, str(width), str(height)], check=True)
    finally:
        os.remove(script)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    for role in ROLES:
        svg, h = svg_for(role)
        svg_path = os.path.join(here, role["file"] + ".svg")
        with open(svg_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        to_png(svg_path, os.path.join(here, role["file"] + ".png"), W, h)
        print("產生", role["file"])
