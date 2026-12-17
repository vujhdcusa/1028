"""升學路線比較（B19 二技與插大比較、B20 統測進四技）。

內容只寫有官方出處的規定，出處與查詢日期一起顯示；查證紀錄見
docs/05_交接與專案管理/B17-B20_插大與統測四技_官方資料查證_2026-11-13.md（主專案 ai\\docs）。
學生選「我現在是」之後，畫面依 open_when / soon_when 標出哪條路現在能走。
"""

from datetime import date

from app.services import upkeep_values

CHECKED_ON = "2026-11-13"

LAW_URL = "https://law.moj.gov.tw/LawClass/LawAll.aspx?PCode=H0030032"
TCTE_ORDER_URL = "https://www.tcte.edu.tw/NetServer/116Order/"
TCTE_SELECT_URL = "https://www.tcte.edu.tw/index.php?mod=TVETest%2FSelfSelectSubject"
TCTE_RANGE_URL = "https://www.tcte.edu.tw/doc/116Range_4y/"
TCTE_SCHEDULE_URL = "https://tcvs.tc.edu.tw/p/406-1084-620610,r2327.php"

# 統測日期由管理員在「規則與年度資料」頁維護，預設值與出處在 upkeep_values.DATES。
# 五專生考的是「二技」統測（two）；「四技二專」統測（four）只用在「統測進四技」那條路。
TWO_YEAR_URL = "/student/tcte-2y"

STATUS_BY_GRADE = {1: "y1to3", 2: "y1to3", 3: "y1to3", 4: "y4", 5: "y5"}


# 依年級決定升學路徑的預設狀態
# 功能 S-46｜共用程式
def default_status(grade):
    return STATUS_BY_GRADE.get(grade, "y1to3")


# 整理升學路徑（二技、轉學）的說明與連結
# 功能 S-46｜共用程式
def build_pathways(target_url_twotech, target_url_transfer):
    four = upkeep_values.exam_dates("four")
    return [
        {
            "key": "twotech",
            "title": "二技",
            "open_when": ["grad"],
            "soon_when": ["y5"],
            "facts": [
                ("讀幾年", "兩年，畢業拿學士學位。"),
                ("誰能考", "五專畢業；五專肄業要符合同等學力第 3 條（例如已修畢畢業應修學分 220 學分以上）。"),
                ("怎麼考", "各校簡章規定，多數看書面審查（備審資料）與各項加權。系統的目標校系、準備度就是為這條路做的。"),
            ],
            "dates": [],
            "warning": "",
            "sources": [("入學大學同等學力認定標準第 3 條", LAW_URL)],
            "link": ("看二技目標校系", target_url_twotech),
        },
        {
            "key": "transfer",
            "title": "插大（轉學考）",
            "open_when": ["grad"],
            "soon_when": ["y5"],
            "facts": [
                ("讀幾年", "插入大學二年級或三年級，讀完剩下的年級；插三年級通常再讀兩年。"),
                ("誰能考", "取得專科畢業證書，或修滿規定修業年限（五專為五年）並附成績單。"),
                ("怎麼考", "各校自辦轉學考，筆試、書面審查或面試，每校每系不同；要看考科、考期，自己排準備進度。"),
                ("什麼時候", "暑假轉學考多在 5–7 月報名、6–7 月考試（依 115 學年度範例校）；部分學校另有寒假轉學考。"),
            ],
            "dates": [],
            "warning": "",
            "sources": [("入學大學同等學力認定標準第 4 條", LAW_URL)],
            "link": ("看插大目標校系", target_url_transfer),
        },
        {
            "key": "fouryear",
            "title": "統測進四技",
            "open_when": ["leave"],
            "soon_when": [],
            "facts": [
                ("讀幾年", "從大學一年級讀起，四年；類似降轉，學分能否抵免看各校規定。"),
                ("誰能考", "五專修滿三年級下學期後，休學或退學一年以上，才有大學一年級同等學力。"),
                ("考什麼", "統測。商業與管理群：國文、英文、數學、專業科目(一)（商業概論、數位科技概論、數位科技應用）、專業科目(二)（會計學、經濟學）。"),
                ("116 起", "自主選考：單群類至少選考 2 科，其中至少 1 科是專業科目。"),
            ],
            "dates": [
                (f"{four['year']} 統測報名開始", four["start"]),
                (f"{four['year']} 統測報名截止", four["end"]),
                (f"{four['year']} 統測考試", four["exam"]),
            ],
            "warning": "在學中讀完三年不能直接去考：要先休學或退學滿一年才有報考資格。休學、退學會影響五專學籍，決定前請先和導師、家人討論。",
            "sources": [
                ("入學大學同等學力認定標準第 2 條", LAW_URL),
                ("測驗中心 116 簡章", TCTE_ORDER_URL),
                ("自主選考說明", TCTE_SELECT_URL),
                ("116 考試大綱", TCTE_RANGE_URL),
                ("116 重要日程表（學校轉貼）", TCTE_SCHEDULE_URL),
            ],
            # 11-30 使用者：系統主做二技；四技校系與名額請學生到官方網站自己查（招策會網站不讓自動抓取，只放連結）
            "link": ("到技專校院招生資訊網查四技校系與名額", "https://www.techadmi.edu.tw/"),
        },
    ]


# 功能 S-45｜共用程式
def tcte_notice(today=None):
    """目標校系頁上方的統測提醒（11-27 使用者：我們是技職體系，要告知統測考試時間；二技也要考統測）。"""
    today = today or date.today()
    two = upkeep_values.exam_dates("two")
    start, end, exam = two["start"], two["end"], two["exam"]
    if today > exam:
        return None
    if today < start:
        phase = f"報名還有 {(start - today).days} 天開始"
    elif today <= end:
        phase = f"報名中，{(end - today).days} 天後截止" if today < end else "報名今天截止"
    else:
        phase = f"距離考試還有 {(exam - today).days} 天"
    return {"apply_start": start, "apply_end": end, "exam": exam,
            "phase": phase, "urgent": start <= today <= end, "url": TWO_YEAR_URL}
