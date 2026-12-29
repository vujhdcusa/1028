"""示範名單學生的課程：學期與學分照學校公布的修業科目表 PDF（2026-12-28 使用者要求更正）。

原本只有課名取自科目表，學分不是 3 就是 4、學期照順序平均分，「實務專題」會排到專一。
這裡改讀 school/public-sources/修業科目表/ 的 PDF（和修業科目表代理同一支解析程式），跨學期的課每學期一筆。
分數仍然是編的（僅為測試資料）。只給展示站的名單學生用，不影響真實學生。
"""
import random
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app.services import curriculum_parser
from app.services.graduation_check_service import ELECTIVE_CATEGORIES, REQUIRED_CATEGORIES

PDF_DIR = Path(__file__).resolve().parents[2] / "school" / "public-sources" / "修業科目表"
LATEST_YEAR = 114  # 115 學年度的科目表官網還沒放，先照 114
# 科目表第 2 頁「各學期建議選修學分數」（110～114 五份都一樣，合計 39）；專四下是全學期校外實習 9 學分
ELECTIVE_TERM_CREDITS = (0, 0, 0, 3, 3, 3, 9, 9, 6, 6)
INTERNSHIP = "資訊管理企業實習"
# 0 學分的課排在哪幾個學期（0＝專一上）：照各屆 PDF 第 1 頁印「0 學分、1 小時」的格子
ZERO_CREDIT_TERMS = {
    110: {"康寧勞作教育": (0, 1, 2, 3, 4, 5), "服務學習與實踐": (2, 3)},
    111: {"康寧勞作教育": (0, 1, 2, 3, 4), "服務學習與實踐": (2, 3)},
    112: {"康寧勞作教育": (0, 1, 2), "服務學習與實踐": (2,)},
    113: {"康寧勞作教育": (0,)},
}


@lru_cache(maxsize=None)
def official_courses(year):
    """那一屆科目表的 (必修, 選修)；每門是 (課名, 十個學期的學分)。0 學分的課用 None 表示那學期沒開。"""
    year = min(year, LATEST_YEAR)
    parsed = curriculum_parser.parse_pdf((PDF_DIR / f"{year}年度入學五專修業科目表.pdf").read_bytes())
    required, elective = [], []
    for course in parsed["courses"]:
        terms = course.get("term_credits")
        if not terms:
            continue  # 微學分沒有排學期，不放
        zero = ZERO_CREDIT_TERMS.get(year, {}).get(course["name"], ())
        terms = [credit if credit or index in zero else None for index, credit in enumerate(terms)]
        if course["category"] in REQUIRED_CATEGORIES:
            required.append((course["name"], terms))
        elif course["category"] in ELECTIVE_CATEGORIES:
            elective.append((course["name"], terms))
    names = {name for name, _terms in required}
    return required, [item for item in elective if item[0] not in names]


def full_plan(year, student_no):
    """這位學生五年的課：[(學期 0～9, 課名, 學分, 是否選修)]。同一個學號每次算出來都一樣。"""
    required, elective = official_courses(year)
    rng = random.Random(f"roster-{student_no}")
    chosen = [item for item in elective if item[0] == INTERNSHIP]
    for term, needed in enumerate(ELECTIVE_TERM_CREDITS):
        if needed == 9 and chosen and chosen[0][1][term]:
            continue  # 專四下只修全學期實習
        offered = [item for item in elective if item[1][term] == 3 and sum(credit or 0 for credit in item[1]) == 3]
        chosen += rng.sample(offered, needed // 3)
    rows = [(term, name, credit, is_elective)
            for items, is_elective in ((required, False), (chosen, True))
            for name, terms in items for term, credit in enumerate(terms) if credit is not None]
    return sorted(rows, key=lambda row: row[0])


def course_rows(student_id, student_no, year, terms_done, complete=False):
    """要寫進 learning_course_records 的資料；只放已經結束的學期。

    大約一成的學生少修幾門、一成多有 1～2 科不及格，名單才看得出差別。
    complete=True：五年都修完且全部及格（升學統計要有「門檻已達成」的示範學生）。"""
    rng = random.Random(f"score-{student_no}")
    plan = [row for row in full_plan(year, student_no) if complete or row[0] < terms_done]
    failing = set()
    if not complete and plan:
        if rng.random() < 0.1:
            plan = [row for row in plan if rng.random() > 0.12]
        if rng.random() < 0.12:
            # 只挑整份課表裡出現一次的課：畢業預警用課名比對，上下學期都有的課會被當成「已補及格」
            times = Counter(name for _term, name, _credit, _elective in plan)
            once = [index for index, row in enumerate(plan) if times[row[1]] == 1 and row[2]]
            failing = set(rng.sample(once, min(len(once), rng.randint(1, 2))))
    return [{"student_id": student_id, "school_year": term // 2 + 1, "semester": "上" if term % 2 == 0 else "下",
             "course_name": name, "normalized_course_name": "".join(name.split()), "credits": credit,
             "score": rng.randint(40, 59) if index in failing else rng.randint(60, 98),
             "confirmation_status": "confirmed"}
            for index, (term, name, credit, _elective) in enumerate(plan)]
