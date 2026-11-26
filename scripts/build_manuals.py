"""產生各角色的紙本「系統使用手冊」（Word）。格式參考政府電子採購系統使用手冊：
封面 → 版本更新歷史 → 文件審核歷史 → 目錄 → 圖目次 → 壹簡介 → 貳系統概述 → 參作業概述 → 肆工作說明（功能說明、工作程序，每步一張圖）。

用法：python scripts/build_manuals.py  （截圖來源見 SHOTS、CLICK；輸出到 docs/05_交接與專案管理/操作手冊/）
目錄與圖目次是 Word 欄位，產生後要用 Word 開啟「更新功能變數」才會有頁碼（scripts 會另外用 Word 自動更新）。
系統管理員版暫緩（使用者 11-26：管理端有嚴重 bug，修完再做）。
"""
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "instance" / "manuals" / "shots"
CLICK = Path(r"D:\democase\ai\.worktrees\fix-autobio-nudge\instance\full-click-test")
OUT = ROOT / "docs" / "05_交接與專案管理" / "操作手冊"
SYSTEM = "資管科智慧學習歷程系統"
UNIT = "康寧大學資訊管理科 畢業專題小組"
DATE_ROC = "115 年 11 月 26 日"
DATE_SHORT = "115/11/26"
KAI = "標楷體"


def shot(name):
    return SHOTS / name


def click(name):
    return CLICK / f"{name}-1280.png"


# ---------- 各角色內容 ----------
COMMON_ENV = [
    "使用者操作本系統時，需要一部可連上校園網路（或網際網路）的電腦、平板或手機，透過網頁瀏覽器操作，不需安裝任何軟體。",
    "瀏覽器建議使用 Chrome 或 Edge 最新版；電腦螢幕解析度建議 1280 × 800 以上。手機與平板也可以使用，畫面會自動調整。",
    "上傳成績單、證照等檔案時，可接受 PDF、PNG、JPG 圖檔；單一檔案以 10MB 為限。",
]

MANUALS = {
    "student": {
        "title": "學生版",
        "who": "學生",
        "purpose": "本手冊說明學生如何使用本系統整理五年的學習資料、檢查畢業門檻、選擇二技目標校系，並撰寫自傳、送導師確認，最後產出備審資料。",
        "goal": "協助學生把散落在各處的成績、證照、競賽、幹部、服務與獎懲紀錄集中整理，並依目標校系的評分項目準備備審資料，減少升學前臨時整理的負擔。",
        "scope": "本手冊涵蓋學生端「我的五年、我的資料、畢業門檻、目標與備審、我的待辦」等功能，以及表單下載與行事曆。自傳編輯畫面將於後續版本改版，屆時另行更新本手冊。",
        "duties": [
            ("學生", "上傳並確認自己的成績單、證照與各項經歷；選擇目標校系；撰寫自傳並送導師確認；下載備審資料。"),
            ("班級導師", "查看本班學生資料，確認或退回學生送出的備審資料。"),
        ],
        "flow": "學生登入 → 上傳成績單與證照並確認 → 補上活動、競賽、幹部、服務與學校獎懲 → 查看畢業門檻 → 選目標校系 → 撰寫自傳 → 送導師確認 → 依導師意見修改後重送 → 下載備審 Word 檔。",
        "trouble": [
            "忘記密碼或登入不了：請洽班級導師或科辦公室，由系統管理員協助重設。",
            "同一台電腦短時間輸錯密碼太多次會被暫時擋下，請等 15 分鐘後再試。",
            "辨識結果有錯：在確認頁直接修改正確內容後再按確認；系統只會存你確認過的資料。",
            "導師看不到你的資料：請導師或科辦確認你的班級設定是否正確。",
        ],
        "functions": [
            ("我的五年", "首頁。以拼圖與卡片呈現五年累積的資料，可拖曳查看；下方有新增成績、證照、活動等捷徑。"),
            ("我的資料", "成績單與證照的上傳、辨識與確認；活動與獎懲、專題與作品集、我的檔案。"),
            ("畢業門檻", "依入學學年度的修業科目表，逐學期檢查學分與必修是否達標。"),
            ("目標與備審", "瀏覽二技、插大校系，加入正式志願（最多 5 個）、查看各評分項目準備情形、撰寫自傳、送導師確認與下載備審。"),
            ("我的待辦", "系統整理出你接下來可以做的事。"),
        ],
        "steps": [
            ("登入系統", [
                (shot("student_00_login.png"), "學生登入頁", "開啟系統網址，進入「學生登入」頁。可按「使用學校 Google 帳號登入」，或展開帳號密碼登入，輸入學號與密碼後按「登入」。"),
            ]),
            ("查看我的五年", [
                (shot("student_01.png"), "我的五年首頁", "登入後進入「我的五年」。畫面中的每一張卡片代表一筆資料，可以拖曳查看或點開；下方「＋成績」「＋證照」等按鈕可直接新增資料。"),
            ]),
            ("上傳成績單與證照", [
                (shot("student_06.png"), "上傳成績單", "點選「我的資料 > ＋成績」，選擇成績單檔案（可旋轉、裁切），送出後系統在本機辨識文字，圖片不會送到外部服務。"),
                (click("41-證照辨識候選"), "證照辨識結果確認", "證照上傳後會顯示辨識出的名稱與級別。請核對內容，有錯直接修改。"),
                (click("42-確認證照入庫"), "證照確認完成", "按「確認」後，證照才會正式列入你的資料，導師與備審資料也會看到。"),
            ]),
            ("新增活動與經歷", [
                (click("02-經歷新增"), "新增活動經歷", "點選「我的資料 > 活動與獎懲」，選擇「＋手動記活動」「＋競賽」「＋服務」或「＋幹部」，填寫名稱、日期與說明後按「確認並儲存」；還沒寫完可以「先存成草稿」。"),
                (click("04-經歷上傳佐證"), "上傳佐證檔案", "在經歷的編輯頁可上傳獎狀、照片等佐證檔案。"),
            ]),
            ("匯入學校獎懲紀錄", [
                (click("81-貼上獎懲後核對"), "貼上獎懲紀錄後核對", "點選「活動與獎懲 > 從學校獎懲記錄匯入」，把學校系統的獎懲表格複製貼上，系統會整理成表格讓你核對。"),
                (click("82-確認匯入獎懲"), "確認匯入獎懲", "核對無誤後按確認，獎懲紀錄就會出現在你的資料中，導師端也看得到。"),
            ]),
            ("查看畢業門檻", [
                (shot("student_03.png"), "畢業門檻", "點選「畢業門檻」，可依學期查看學分與必修是否達標。結果僅供學習規劃，正式結果以教務處審查為準。"),
            ]),
            ("選擇目標校系", [
                (shot("student_15.png"), "目標校系", "點選「目標與備審 > 目標校系」，可依地區、類別瀏覽二技與插大校系，並查看招生時程。"),
                (click("53a-新增正式志願"), "加入正式志願", "在校系上按加入，即成為正式志願（最多 5 個）。"),
                (click("53b-調整志願順序"), "調整志願順序", "可用上下移動調整志願順序；不要的志願可以移除。"),
                (shot("student_04.png"), "校系評分項目準備情形", "點進某一個志願，可看到該校系各評分項目的占比與你目前的準備情形，下方可撰寫自傳與下載備審。"),
            ]),
            ("撰寫自傳並送導師確認", [
                (click("10-自傳送審"), "送導師確認", "在自傳頁完成內容並儲存後，按「送導師確認」，導師會收到通知。"),
                (click("12-學生讀取導師留言"), "查看導師留言", "導師若選擇「需要修改」，你會收到通知，在同一頁可看到導師的留言。"),
                (click("13-自傳修改儲存"), "修改自傳", "依留言修改自傳並儲存，系統會另存新版本，舊版本保留。"),
                (click("14-自傳重送"), "重新送出", "修改完成後按「依留言改好了，重新送出」。"),
            ]),
            ("下載備審資料", [
                (click("16-下載備審Word"), "下載備審 Word 檔", "導師確認後，在校系頁按「下載 Word 備審」，即可取得依該校系章節排好的備審資料，可再用 Word 編修與列印。"),
            ]),
            ("行事曆", [
                (click("52a-新增個人行程"), "新增個人行程", "點選右上帳號選單中的行事曆，可新增自己的行程；畢業檢核日期由教務處公告，你新增的行程只有你看得到。"),
            ]),
        ],
    },
    "teacher": {
        "title": "導師版",
        "who": "班級導師",
        "purpose": "本手冊說明班級導師如何查看本班學生的學習資料、畢業門檻與目標校系，並確認或退回學生送出的備審資料。",
        "goal": "讓導師在同一個畫面掌握本班學生的資料完整度與備審進度，集中處理待確認的備審，並能匯出班級資料。",
        "scope": "本手冊涵蓋導師端「工作台、學生名單、畢業門檻、目標校系、學期回顧」，以及表單下載與行事曆。",
        "duties": [
            ("班級導師", "查看本班學生資料；確認或退回學生送出的備審資料並留下修改建議；提醒學生準備目標校系。"),
            ("學生", "依導師留言修改後重新送出。"),
            ("科主任／系統管理員", "設定導師負責的班級。"),
        ],
        "flow": "導師登入 → 工作台查看待確認件數 → 學生名單開啟學生 → 查看資料與自傳 → 選擇「確認」或「需要修改」並留言 → 學生修改重送 → 再次確認。",
        "trouble": [
            "名單中少了某位學生：請科主任或系統管理員確認「導師班級」的班級名稱與學生資料是否一字不差。",
            "登入不了：請洽系統管理員；同一台電腦短時間輸錯太多次會被暫時擋下 15 分鐘。",
            "按鈕沒反應或畫面異常：請重新整理頁面，仍無法使用時請記下時間與畫面，告知系統管理員。",
        ],
        "functions": [
            ("工作台", "列出負責班級、等你確認的備審與有缺口的學生。"),
            ("學生名單", "本班學生一覽：送審校系、自傳狀態、證照數、待確認件數；可排序、搜尋、匯出 Excel。"),
            ("畢業門檻", "本班學生的畢業門檻檢核結果。"),
            ("目標校系", "本班學生的目標校系（只代表有意願，不等於報名）。"),
            ("學期回顧", "以彙總人數產生本學期回顧草稿；每條建議要選負責人與期限、按「確認成立」才生效。"),
        ],
        "steps": [
            ("登入系統", [
                (shot("teacher_00_login.png"), "教職員登入頁", "開啟系統網址，進入「教職員登入」頁，以學校 Google 帳號或帳號密碼登入。"),
            ]),
            ("查看工作台", [
                (shot("teacher_01.png"), "導師工作台", "登入後進入「工作台」，上方顯示負責班級，優先處理「等你確認的備審」與「有缺口的學生」。"),
            ]),
            ("查看學生名單", [
                (shot("teacher_02.png"), "學生名單", "點選「班級照護 > 學生名單」。按「展開」可看該生摘要，按「前往」或點整列可進入學生資料；「只看有待確認」可篩出要處理的學生；「匯出 Excel」可下載班級總覽。"),
            ]),
            ("確認或退回備審資料", [
                (click("11-導師退回留言"), "送出修改建議", "在學生資料頁查看送審的校系、自傳與佐證，選擇「需要修改」並填寫留言後送出，學生會收到通知。"),
                (click("15-導師檢視並確認"), "確認備審資料", "學生修改重送後，查看新版本內容，選擇「確認」送出，學生即可下載經導師確認的備審資料。"),
            ]),
            ("查看畢業門檻與目標校系", [
                (shot("teacher_03.png"), "畢業門檻", "點選「畢業門檻」，查看本班學生的檢核結果，點「查看」可進入該生的畢業門檻案件。"),
                (shot("teacher_04.png"), "目標校系", "點選「目標校系」，查看本班學生選擇的校系。"),
                (click("105-導師送目標校系提醒"), "提醒學生", "可對尚未準備的學生送出提醒，學生會在通知中看到。"),
            ]),
            ("學期回顧", [
                (shot("teacher_05.png"), "學期回顧", "點選「學期回顧」，按「產生本學期回顧草稿」；每條建議要選負責人與期限並按「確認成立」才生效。"),
            ]),
            ("表單下載與行事曆", [
                (shot("teacher_06.png"), "表單下載", "點選「資源 > 表單下載」，可搜尋並下載科辦上架的表單。"),
                (click("51a-新增個人行程"), "行事曆", "點選「資源 > 行事曆」，可新增、修改、刪除自己的行程，只有自己看得到。"),
            ]),
        ],
    },
    "chief": {
        "title": "科主任版",
        "who": "科主任",
        "purpose": "本手冊說明科主任如何掌握全年級學生的學習狀況與預警、管理導師班級與科助權限、審核表單，以及查看科辦操作紀錄。",
        "goal": "讓科主任以年級、班級為單位掌握畢業門檻、證照、備審進度與預警名單，並作為科務會議資料。",
        "scope": "本手冊涵蓋科主任端「工作台、年級總覽、達成率與預警、全年級學生、學期回顧、轉學生、導師班級、科助權限、表單管理、操作紀錄」與行事曆。",
        "duties": [
            ("科主任", "查看全科資料與預警名單；指派導師班級；設定科助可使用的功能；核准表單上架；查看科辦操作紀錄。"),
            ("科助", "協助表單上傳與轉學生作業，表單須經科主任核准才上架。"),
            ("導師", "處理本班學生備審確認。"),
        ],
        "flow": "科主任登入 → 工作台查看待處理事項 → 達成率與預警查看全科狀況、匯出 Excel → 全年級學生查看個別學生（唯讀）→ 導師班級指派 → 表單管理核准科助上傳的表單。",
        "trouble": [
            "導師說看不到學生：到「導師班級」確認班級名稱與學生資料一字不差。",
            "科助看不到某個功能：到「科助權限」確認該功能是否開啟。",
            "查看學生詳細資料會留下操作紀錄；缺曠只存學期合計、不送外部服務。",
        ],
        "functions": [
            ("工作台", "列出待處理事項。"),
            ("年級總覽", "以年級看專一到專五的成績、證照、獎項與上傳檔案；只算學生已確認的資料。"),
            ("達成率與預警", "按班級、年級或入學學年度看畢業門檻、證照、備審與預警，點數字可看名單；可匯出 Excel。"),
            ("全年級學生", "查看全年級學生的證照、成績、缺曠合計、獎懲、畢業狀況與自傳（唯讀）。"),
            ("學期回顧", "全科學期回顧草稿，確認成立後生效。"),
            ("轉學生", "轉學生抵免進度，由科辦與主任確認。"),
            ("導師班級", "指派班級給導師；同一班可有多位導師。"),
            ("科助權限", "設定科助可使用的功能；關閉的項目科助看不到入口。"),
            ("表單管理", "新增表單分類、核准科助上傳的表單、修改與下架。"),
            ("操作紀錄", "查看科辦每個人的動作，方便核對。"),
        ],
        "steps": [
            ("登入系統", [
                (shot("chief_00_login.png"), "教職員登入頁", "開啟系統網址，進入「教職員登入」頁，以學校 Google 帳號或帳號密碼登入。"),
            ]),
            ("查看工作台與年級總覽", [
                (shot("chief_01.png"), "科主任工作台", "登入後進入「工作台」，查看待處理事項。"),
                (shot("chief_02.png"), "年級總覽", "點選「年級總覽」，以年級查看專一到專五的資料累積情形。"),
            ]),
            ("達成率與預警", [
                (shot("chief_03.png"), "達成率與預警", "點選「達成率與預警」，可依班級、年級或入學學年度篩選，點數字查看名單；「匯出全年級 Excel」「依班級匯出 Excel」可作為科務會議資料。"),
            ]),
            ("查看全年級學生", [
                (shot("chief_04.png"), "全年級學生", "點選「全年級學生」，可篩選、匯出並開啟個別學生的詳細資料（唯讀）；每次開啟都會留下操作紀錄。"),
            ]),
            ("指派導師班級", [
                (shot("chief_07.png"), "導師班級", "點選「導師班級」，選擇導師與班級後按「新增指派」；不再負責時按「移除」。班級名稱須與學生資料完全相同。"),
            ]),
            ("設定科助權限", [
                (shot("chief_08.png"), "科助權限", "點選「科助權限」，勾選科助可以使用的功能後按「儲存設定」；每次切換都會留下操作紀錄。"),
            ]),
            ("表單管理與核准", [
                (click("30-主任建立表單分類"), "新增表單分類", "點選「表單管理」，按「新增分類」建立表單分類。"),
                (click("32-主任核准表單"), "核准表單上架", "科助上傳的表單會列在待核准，確認內容後核准，表單即上架，學生與老師在「表單下載」看得到。"),
                (click("34-主任修改表單名稱"), "修改或下架表單", "已上架的表單可修改名稱或下架。"),
            ]),
            ("學期回顧、轉學生與操作紀錄", [
                (shot("chief_05.png"), "學期回顧", "點選「學期回顧」，產生全科回顧草稿，每條建議確認成立後生效。"),
                (shot("chief_06.png"), "轉學生", "點選「轉學生」，查看與確認轉學生抵免進度（不代表學校正式審核結果）。"),
                (shot("chief_10.png"), "操作紀錄", "點選「操作紀錄」，可篩選查看科辦人員的動作。"),
            ]),
        ],
    },
    "staff": {
        "title": "科助版",
        "who": "科辦助理",
        "purpose": "本手冊說明科辦助理如何查看年級與全科資料（含開會用的缺曠合計與獎懲）、上傳表單、處理轉學生作業，以及查看自己的操作紀錄。",
        "goal": "協助科辦以彙總數字掌握全科狀況，並處理表單與轉學生等行政作業。",
        "scope": "本手冊涵蓋科助端「工作台、年級總覽、達成率與預警、轉學生、表單管理、操作紀錄」與行事曆。科助可使用的功能由科主任在「科助權限」設定，畫面可能因設定而不同。",
        "duties": [
            ("科助", "查看彙總資料；上傳表單（須經科主任核准）；處理轉學生作業。"),
            ("科主任", "核准表單上架；設定科助權限。"),
        ],
        "flow": "科助登入 → 工作台查看待處理事項 → 表單管理上傳表單 → 等科主任核准上架 → 轉學生作業 → 操作紀錄核對自己的動作。",
        "trouble": [
            "看不到某個功能：請科主任確認「科助權限」是否開啟。",
            "缺曠合計與獎懲開放給科助檢視，供科務會議使用；科主任可在「科助權限」關閉。缺曠只存學期合計、不送外部服務。",
            "登入不了：請洽系統管理員；同一台電腦短時間輸錯太多次會被暫時擋下 15 分鐘。",
        ],
        "functions": [
            ("工作台", "列出待處理事項。"),
            ("年級總覽", "以年級看專一到專五的資料累積情形（只算學生已確認的資料）。"),
            ("達成率與預警", "按班級、年級或入學學年度看畢業門檻、證照、備審與預警，可匯出 Excel；可看到的範圍依科主任在「科助權限」的設定。"),
            ("轉學生", "轉學生抵免進度。"),
            ("表單管理", "上傳表單、檢查連結；上傳後須經科主任核准才上架。"),
            ("操作紀錄", "只列自己的動作。"),
        ],
        "steps": [
            ("登入系統", [
                (shot("staff_00_login.png"), "教職員登入頁", "開啟系統網址，進入「教職員登入」頁，以學校 Google 帳號或帳號密碼登入。"),
            ]),
            ("查看工作台與彙總資料", [
                (shot("staff_01.png"), "科助工作台", "登入後進入「工作台」，查看待處理事項。"),
                (shot("staff_02.png"), "年級總覽", "點選「年級總覽」，以年級查看資料累積情形。"),
                (shot("staff_03.png"), "達成率與預警", "點選「達成率與預警」，查看全科狀況，可匯出 Excel 作為科務會議資料。"),
            ]),
            ("上傳表單", [
                (click("31-科助上傳表單"), "上傳表單", "點選「表單管理」，選擇分類並上傳表單檔案。上傳後進入「待核准」，由科主任核准後才會上架。"),
            ]),
            ("轉學生作業", [
                (shot("staff_04.png"), "轉學生", "點選「轉學生」，查看與處理轉學生抵免進度。"),
            ]),
            ("操作紀錄與行事曆", [
                (shot("staff_06.png"), "操作紀錄", "點選「操作紀錄」，查看自己的操作，方便核對。"),
                (shot("staff_07.png"), "行事曆", "點選「行事曆」，可新增自己的行程，只有自己看得到。"),
            ]),
        ],
    },
}


# ---------- Word 工具 ----------
def set_font(run, size=12, bold=False, color=None):
    run.font.name = "Times New Roman"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), KAI)
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def para(doc, text="", size=12, bold=False, align=None, indent=None, after=6, style=None):
    p = doc.add_paragraph(style=style)
    if text:
        set_font(p.add_run(text), size, bold)
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_after = Pt(after)
    pf.line_spacing = 1.5
    if indent is not None:
        pf.first_line_indent = Cm(indent)
    return p


def field(paragraph, instr, placeholder="（請在 Word 按右鍵「更新功能變數」）"):
    run = paragraph.add_run()
    for kind in ("begin", None, "separate"):
        if kind is None:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = instr
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        run._r.append(el)
    set_font(paragraph.add_run(placeholder), 12)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    paragraph.add_run()._r.append(end)


def heading(doc, text, level):
    p = doc.add_heading(level=level)
    set_font(p.add_run(text), {1: 18, 2: 15, 3: 13}[level], bold=True, color="000000")
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    return p


def table(doc, headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(headers):
        cell = t.rows[0].cells[i]
        cell.text = ""
        set_font(cell.paragraphs[0].add_run(h), 12, bold=True)
        shade = OxmlElement("w:shd")
        shade.set(qn("w:val"), "clear")
        shade.set(qn("w:fill"), "D9E2F3")
        cell._tc.get_or_add_tcPr().append(shade)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            set_font(cells[i].paragraphs[0].add_run(v), 12)
    for row in t.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
    return t


def header_footer(section, subtitle):
    hp = section.header.paragraphs[0]
    hp.text = ""
    set_font(hp.add_run(f"系統使用手冊　{SYSTEM}（{subtitle}）"), 10)
    fp = section.footer.paragraphs[0]
    fp.text = ""
    fp.paragraph_format.tab_stops.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT)
    set_font(fp.add_run("第 "), 10)
    run = fp.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("separate", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.text = text
        run._r.append(el)
    set_font(fp.add_run("1"), 10)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    fp.add_run()._r.append(end)
    set_font(fp.add_run(" 頁\t" + UNIT), 10)


def caption(doc, text):
    p = doc.add_paragraph(style="Caption")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(p.add_run("圖 4-"), 11)
    run = p.add_run()
    for kind, txt in (("begin", None), (None, " SEQ 圖 \\* ARABIC "), ("separate", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = txt
        run._r.append(el)
    set_font(p.add_run("1"), 11)
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    p.add_run()._r.append(end)
    set_font(p.add_run(f"：{text}"), 11)
    for r in p.runs:
        r.font.color.rgb = RGBColor(0, 0, 0)
        r.italic = False
    return p


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


CN = "壹貳參肆伍"
SUB = "一二三四五六七八九十"


def build(role, m):
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2.2)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), KAI)
    normal.font.size = Pt(12)

    # 封面
    for _ in range(5):
        para(doc)
    para(doc, f"「{SYSTEM}」", 22, True, WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "系統使用手冊", 28, True, WD_ALIGN_PARAGRAPH.CENTER, after=24)
    para(doc, m["title"], 20, True, WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "版本：1.0", 16, False, WD_ALIGN_PARAGRAPH.CENTER, after=120)
    para(doc, UNIT, 16, False, WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, DATE_ROC, 16, False, WD_ALIGN_PARAGRAPH.CENTER)

    # 內文節（封面不加頁首頁尾）
    body = doc.add_section(WD_SECTION.NEW_PAGE)
    body.header.is_linked_to_previous = False
    body.footer.is_linked_to_previous = False
    sec.different_first_page_header_footer = True
    header_footer(body, m["title"])

    para(doc, "版本更新歷史", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    table(doc, ["版本", "日期", "撰寫人員", "修正依據", "修正說明"],
          [["1.0", DATE_SHORT, "專題小組", "初版", "無"]], [1.6, 2.4, 2.6, 3.4, 6.6])
    para(doc)
    para(doc, "文件審核歷史", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    table(doc, ["版本", "日期", "審核人", "核驗人"], [["1.0", DATE_SHORT, "", ""]], [2.0, 3.0, 5.8, 5.8])
    page_break(doc)

    para(doc, "目　錄", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    field(para(doc), 'TOC \\o "1-2" \\h \\z \\u')
    page_break(doc)
    para(doc, "圖　目　次", 16, True, WD_ALIGN_PARAGRAPH.CENTER)
    field(para(doc), 'TOC \\h \\z \\c "圖"')
    page_break(doc)

    heading(doc, "壹、簡介", 1)
    heading(doc, "一、文件目的", 2)
    para(doc, m["purpose"], indent=0.85)
    heading(doc, "二、文件範圍", 2)
    para(doc, m["scope"], indent=0.85)

    heading(doc, "貳、系統概述", 1)
    heading(doc, "一、系統目標", 2)
    para(doc, m["goal"], indent=0.85)
    heading(doc, "二、系統範圍", 2)
    para(doc, "本系統依使用者分為學生、導師、科主任、科助與系統管理員五種角色，各角色登入後只看得到自己權限內的功能與資料。"
              "所有確認、送審、修改等動作都會留下操作紀錄；AI 產生的結果只是輔助，必須經人工確認才生效。", indent=0.85)
    heading(doc, "三、系統環境", 2)
    for line in COMMON_ENV:
        para(doc, line, indent=0.85)

    heading(doc, "參、作業概述", 1)
    heading(doc, "一、使用者職責", 2)
    for i, (who, duty) in enumerate(m["duties"]):
        para(doc, f"（{SUB[i]}）{who}：{duty}", indent=None)
    heading(doc, "二、作業程序", 2)
    para(doc, m["flow"], indent=0.85)
    heading(doc, "三、電腦設備使用規則", 2)
    para(doc, "請勿與他人共用帳號；使用公用電腦時，操作完畢請按右上角帳號選單的「登出」，並關閉瀏覽器。", indent=0.85)
    heading(doc, "四、異常狀況處理", 2)
    for line in m["trouble"]:
        para(doc, "◆" + line)

    heading(doc, "肆、工作說明", 1)
    heading(doc, "一、功能說明", 2)
    para(doc, "目前提供的主要功能如下：", indent=0.85)
    for i, (name, desc) in enumerate(m["functions"]):
        para(doc, f"（{SUB[i]}）{name}", bold=True, after=0)
        para(doc, desc, indent=0.85)
    heading(doc, "二、工作程序", 2)
    para(doc, "本章以圖文說明各項功能的操作流程。", indent=0.85)
    missing = []
    for i, (title, figs) in enumerate(m["steps"]):
        heading(doc, f"（{SUB[i]}）{title}", 3)
        for image, cap, text in figs:
            if not Path(image).exists():
                missing.append(str(image))
                continue
            pic = doc.add_paragraph()
            pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pic.paragraph_format.keep_with_next = True
            pic.add_run().add_picture(str(image), width=Cm(15.5))
            caption(doc, cap)
            para(doc, text, indent=0.85, after=12)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"系統使用手冊_{m['title']}_v1.0_2026-11-26.docx"
    doc.save(path)
    return path, missing


if __name__ == "__main__":
    for role, m in MANUALS.items():
        path, missing = build(role, m)
        print(path.name, "缺圖：", missing or "無")
