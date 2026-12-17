"""各校「備審資料怎麼準備」白話建議（2026-11-20）。

只收學校簡章明確寫的規定，改寫成學生看得懂的句子；每條附出處頁碼。
沒有出處的經驗談不放這裡。新學年度簡章公告後要重新核對，並更新 checked 日期。

鍵是志願代碼（admission_rule_versions.program_code）。
每條建議：{"text": 白話說明, "page": 出處頁碼（簡章印刷頁碼）}。

其他學校的技優甄審建議由 scripts/build_portfolio_tips.py 從聯招會簡章整理成
portfolio_tips_<學年度>_skill.json（現在有 115、116），以「學校｜科系｜招生類別」對應。
換新學年度：多放一個新的檔案就好，不用改這支程式；校系用自己那一年的，那一年還沒有才用最近的舊簡章。
"""
import json
import re
from functools import lru_cache
from pathlib import Path

NUTC_DAY_SOURCE = "國立臺中科技大學 114 學年度二技日間部申請入學簡章"
NUTC_DAY_URL = "https://admission.nutc.edu.tw/var/file/16/1016/img/3447/960023343.pdf"
NUTC_SKILL_SOURCE = "116 學年度科技校院二年制技優保送及甄審入學招生簡章（聯招會）"
NUTC_SKILL_URL = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"
NUTC_SKILL_SOURCE_115 = "115 學年度二技技優保送及甄審入學招生簡章"
NUTC_SKILL_URL_115 = "https://admission.nutc.edu.tw/var/file/16/1016/img/3572/397031185.pdf"

# 中科大日間部申請入學：全校共同的上傳規定（簡章第 5、6 頁）
_NUTC_DAY_UPLOAD = [
    {"text": "全部用網路上傳，只收 PDF；每一項資料各做成一個 PDF，每個 10MB 以下。", "page": "第5頁"},
    {"text": "在超商掃描的 PDF 可能讀不到，上傳前先用電腦「另存新檔」成 PDF 一次。", "page": "第5頁"},
    {"text": "書面審查資料要照系上列的順序合併成一個 PDF，最前面自己加一頁「目錄」，方便老師評分。", "page": "第6頁"},
    {"text": "按下「確認」之後就不能修改或補傳；確認前逐頁檢查，也別把甲系的資料傳到乙系。", "page": "第6頁"},
]

PORTFOLIO_TIPS = {
    # 中科大資管系，二技技優甄審（管理類四），簡章第 64 頁
    "208001": {
        "school": "國立臺中科技大學 資訊管理系",
        "channel": "技優甄審",
        "source": NUTC_SKILL_SOURCE,
        "source_url": NUTC_SKILL_URL,
        "page": "第64頁", "pdf_page": 72,
        "checked": "2026-12-17",
        "summary": "這個管道只看書面資料（占 100%），沒有筆試，備審就是全部。",
        "tips": [
            {"text": "要交五樣：歷年成績單（含排名）、專題作品、專業與語文證照、簡歷自傳讀書計畫、其他有幫助的資料（如競賽、社團）。", "page": "第64頁"},
            {"text": "配分：成績 30%、個人特質與專業技能 50%（自傳＋專業與語文證照）、其他 20%。自傳和證照合起來最重，先把這兩樣做好。", "page": "第64頁"},
            {"text": "同分時先比「其他有助於審查之資料」，所以競賽、社團、服務這些不要漏放。", "page": "第64頁"},
            {"text": "系上說課程是進階資管，要有程式設計或資料庫的基礎；在自傳或專題裡具體寫出你寫過什麼程式、做過什麼資料庫。", "page": "第64頁"},
            {"text": "交出去的資料不會退還，自己留一份。", "page": "第64頁"},
        ],
    },
    # 中科大資訊應用菁英班，二技技優甄審（管理類四），簡章第 64 頁
    "208002": {
        "school": "國立臺中科技大學 資訊應用菁英班",
        "channel": "技優甄審",
        "source": NUTC_SKILL_SOURCE,
        "source_url": NUTC_SKILL_URL,
        "page": "第64頁", "pdf_page": 72,
        "checked": "2026-12-17",
        "summary": "這個管道只看書面資料（占 100%），沒有筆試，備審就是全部。",
        "tips": [
            {"text": "要交的五樣和資管系相同：成績單（含排名）、專題作品、專業與語文證照、簡歷自傳讀書計畫、其他有幫助的資料。", "page": "第64頁"},
            {"text": "配分：成績 25%、個人特質與專業技能 50%（自傳＋證照）、其他 25%；「其他」比資管系多，競賽和社團更值得整理。", "page": "第64頁"},
            {"text": "同分時先比「其他有助於審查之資料」。", "page": "第64頁"},
            {"text": "要有程式設計或資料庫的基礎，在自傳或專題裡寫出具體例子。", "page": "第64頁"},
        ],
    },
    # 中科大資管系，二技日間部申請入學（114 學年度簡章第 24 頁；新學年度公告後要再核對）
    "DAY-NUTC-IM": {
        "school": "國立臺中科技大學 資訊管理系",
        "channel": "日間部申請入學",
        "source": NUTC_DAY_SOURCE,
        "source_url": NUTC_DAY_URL,
        "checked": "2026-11-20",
        "summary": "總成績是統測 20%＋書面審查 80%，備審資料比統測重要得多。",
        "tips": [
            {"text": "書審裡成績單占 40%；專題作品、競賽成果、證照與其他能力證明合起來占 60%。把力氣放在專題、競賽和證照。", "page": "第24頁"},
            {"text": "這個管道的應繳資料沒有列自傳；與其寫長自傳，不如把專題和證照整理清楚、附上說明。", "page": "第24頁"},
            {"text": "系上要求要有程式設計或資料庫的基礎，專題說明裡寫出你用了什麼語言、做了哪些資料表。", "page": "第24頁"},
            {"text": "同分時先比書面資料審查成績，再比統測。", "page": "第24頁"},
            *_NUTC_DAY_UPLOAD,
        ],
    },
    # 中科大資訊應用菁英班，二技日間部申請入學（114 學年度簡章第 25 頁）
    "DAY-NUTC-IAE": {
        "school": "國立臺中科技大學 資訊應用菁英班",
        "channel": "日間部申請入學",
        "source": NUTC_DAY_SOURCE,
        "source_url": NUTC_DAY_URL,
        "checked": "2026-11-20",
        "summary": "總成績是統測 10%＋書面審查 90%，幾乎全看備審資料。",
        "tips": [
            {"text": "書審裡成績單占 30%；專題作品、競賽成果、證照與其他能力證明合起來占 70%。", "page": "第25頁"},
            {"text": "這個管道的應繳資料沒有列自傳；把專題、競賽和證照整理清楚、附上說明更重要。", "page": "第25頁"},
            {"text": "系上要求要有程式設計或資料庫的基礎，專題說明裡寫出具體做了什麼。", "page": "第25頁"},
            *_NUTC_DAY_UPLOAD,
        ],
    },
    # 中科大資訊工程系，二技日間部申請入學（114 學年度簡章第 27 頁）
    "DAY-NUTC-CSIE": {
        "school": "國立臺中科技大學 資訊工程系",
        "channel": "日間部申請入學",
        "source": NUTC_DAY_SOURCE,
        "source_url": NUTC_DAY_URL,
        "checked": "2026-11-20",
        "summary": "總成績是統測 20%＋書面審查 80%，備審資料比統測重要得多。",
        "tips": [
            {"text": "書審裡成績單占 40%；專題作品、競賽成果、證照與其他能力證明合起來占 60%。", "page": "第27頁"},
            {"text": "這個管道的應繳資料沒有列自傳；重點放在專題、競賽和證照。", "page": "第27頁"},
            {"text": "系上說課程是進階資訊工程，要有程式設計或資料庫的基礎。", "page": "第27頁"},
            {"text": "同分時先比書面資料審查成績，再比統測。", "page": "第27頁"},
            *_NUTC_DAY_UPLOAD,
        ],
    },
}

# 115 學年度的中科大技優甄審（管理員把全站切到 115 時用這一份）
PORTFOLIO_TIPS_115 = {
    "208001": {
        "school": "國立臺中科技大學 資訊管理系",
        "channel": "技優甄審",
        "source": NUTC_SKILL_SOURCE_115,
        "source_url": NUTC_SKILL_URL_115,
        "checked": "2026-11-20",
        "summary": "這個管道只看書面資料（占 100%），沒有筆試，備審就是全部。",
        "tips": [
            {"text": "要交五樣：歷年成績單（含排名）、專題作品、專業與語文證照、簡歷自傳讀書計畫、其他有幫助的資料（如競賽、社團）。", "page": "第64頁"},
            {"text": "配分：成績 30%、個人特質與專業技能 50%（自傳＋專業與語文證照）、其他 20%。自傳和證照合起來最重，先把這兩樣做好。", "page": "第64頁"},
            {"text": "同分時先比「其他有助於審查之資料」，所以競賽、社團、服務這些不要漏放。", "page": "第64頁"},
            {"text": "系上說課程是進階資管，要有程式設計或資料庫的基礎；在自傳或專題裡具體寫出你寫過什麼程式、做過什麼資料庫。", "page": "第64頁"},
            {"text": "交出去的資料不會退還，自己留一份。", "page": "第64頁"},
        ],
    },
    # 中科大資訊應用菁英班，二技技優甄審（管理類四），簡章第 64～65 頁
    "208002": {
        "school": "國立臺中科技大學 資訊應用菁英班",
        "channel": "技優甄審",
        "source": NUTC_SKILL_SOURCE_115,
        "source_url": NUTC_SKILL_URL_115,
        "checked": "2026-11-20",
        "summary": "這個管道只看書面資料（占 100%），沒有筆試，備審就是全部。",
        "tips": [
            {"text": "要交的五樣和資管系相同：成績單（含排名）、專題作品、專業與語文證照、簡歷自傳讀書計畫、其他有幫助的資料。", "page": "第65頁"},
            {"text": "配分：成績 25%、個人特質與專業技能 50%（自傳＋證照）、其他 25%；「其他」比資管系多，競賽和社團更值得整理。", "page": "第65頁"},
            {"text": "同分時先比「其他有助於審查之資料」。", "page": "第65頁"},
            {"text": "要有程式設計或資料庫的基礎，在自傳或專題裡寫出具體例子。", "page": "第65頁"},
        ],
    },
}


def norm_school(name):
    """「長庚學校財團法人長庚科技大學」→「長庚科技大學」；臺／台視為相同。"""
    name = re.sub(r"^.*學校財團法人", "", name or "")
    return name.replace("臺", "台").strip()


def norm_dept(name):
    """「資訊管理系(臺北校區)」「護理系（嘉義分部）」「資訊管理系（臺北）」對到同一個寫法。"""
    name = re.sub(r"[（(]([^）)]*?)(校區|分部)?[）)]", r"\1", name or "")
    return re.sub(r"\s", "", name).replace("臺", "台")


def norm_category(name):
    """「08管理類（四）」與「管理類四」相同。"""
    return re.sub(r"^\d+|[（）()\s]", "", name or "")


def key_of(school, dept, category):
    return f"{norm_school(school)}|{norm_dept(dept)}|{norm_category(category)}"


@lru_cache(maxsize=1)
def _skill_tips():
    """聯招會技優甄審簡章整理出的各校系建議（scripts/build_portfolio_tips.py 產生）：{學年度: {對應鍵: 建議}}。"""
    files = Path(__file__).parent.glob("portfolio_tips_*_skill.json")
    return {int(path.stem.split("_")[2]): json.loads(path.read_text(encoding="utf-8")) for path in files}


def bundled_years():
    """程式附的、人工核對過的學年度。"""
    return sorted(_skill_tips())


def _made_tips():
    """管理員「一鍵更新」從新簡章整理出來的；格式相同。"""
    from app.services import prospectus_pages
    return prospectus_pages.tips()


def years():
    return sorted({*_skill_tips(), *_made_tips()})


def brochure_year(tips):
    """「116 學年度…簡章」→ 116；看不出來回傳 0。"""
    found = re.search(r"(\d{3}) 學年度", tips["source"])
    return int(found[1]) if found else 0


def tips_for(program):
    """回傳這個志願的白話建議；沒有資料就回傳 None。

    人工整理的以志願代碼對應，技優甄審簡章整理的以學校＋科系＋招生類別對應。
    用校系自己那一學年度的簡章；還沒有就用最近的舊簡章（畫面會註明是哪一年）。同一年的，人工整理的優先。
    日間部申請入學、進修部的規定和技優甄審不同，招生類別對不上就不會套用。
    """
    if program is None:
        return None
    code = str(program.program_code)
    key = key_of(program.school_name, program.department_name, program.admission_category)
    found = [group[code] for group in (PORTFOLIO_TIPS, PORTFOLIO_TIPS_115) if code in group]
    found += [tips[key] for group in (_skill_tips(), _made_tips()) for tips in group.values() if key in tips]
    limit = program.admission_year or 999
    # 不比校系新的簡章裡挑最近的；只有比較新的可用時（例如 114 的校系），挑最接近的那一年
    best = min(found, key=lambda tips: (brochure_year(tips) > limit, abs(brochure_year(tips) - limit)), default=None)
    return best and {**best, "year": brochure_year(best)}
