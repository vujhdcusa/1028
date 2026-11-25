"""備審 A4 頁面（參考學長姐的備審作品）：封面、客製目錄、簡歷表、自傳、求學歷程（代表課程 → 課程延伸成果）、
企業實習、社團、作品集、報考動機與未來規劃。資料只用學生已確認的，順序依校系簡章加權。"""

import math
import re

from app.services import package_exclusion
from app.services.autobiography_service import latest_draft, paper_materials_for
from app.services.gap_service import chapter_order
from app.services.journey_service import build_journey
from app.services.package_service import _confirmed_credentials, _confirmed_records, _draft_parts, _image_path

CHARS_PER_PAGE = 700  # 自傳一頁約放這麼多字（用來估目錄頁碼）
TOP_COURSES = 5
OUTCOME_KEYS = ("credential", "competition", "leadership", "activity", "service")
_SCORE = re.compile(r"(\d{1,3}) 分")


def _confirmed(items):
    return [item for item in items if item.get("confirmation_status") == "confirmed"]


def _score(item):
    match = _SCORE.search(item.get("detail") or "")
    return int(match.group(1)) if match else None


GRADE_SUBTITLES = {1: "打好專業基礎", 2: "從基礎走向應用", 3: "建立程式與系統能力", 4: "從課堂走向實作", 5: "銜接升學與職涯"}


def study_years(journey):
    """求學歷程：每個年級的代表課程（成績最高的 5 門）與同年度的課程延伸成果（證照、競賽、幹部、活動、服務）。"""
    years = []
    for year in journey["years"]:
        categories = year["categories"]
        courses = [dict(name=item["title"], score=_score(item)) for item in _confirmed(categories.get("grades", []))
                   if _score(item) is not None]
        courses.sort(key=lambda c: -c["score"])
        outcomes = []
        for key in OUTCOME_KEYS:
            for item in _confirmed(categories.get(key, [])):
                outcomes.append({"kind": key, "title": item["title"], "detail": item.get("detail") or ""})
        if courses or outcomes:
            years.append({"grade": year["grade"], "label": year["label"], "subtitle": GRADE_SUBTITLES.get(year["grade"], ""),
                          "courses": courses[:TOP_COURSES],
                          "outcomes": outcomes})
    return years


def build(student, program, *, keep_empty=False):
    """回傳備審 A4 頁面要用的所有資料。keep_empty＝True（自傳頁 A4 編輯）時連空段落也放上紙面，可以直接打字。"""
    journey = build_journey(student)
    profile = student.student_profile
    years = study_years(journey)
    draft = latest_draft(student, program)
    bio, plan, heading = _draft_parts(student, program, draft=draft, keep_empty=keep_empty)
    draft_paragraphs = draft.content_json.get("paragraphs", []) if draft else []
    indexes = {id(paragraph): index for index, paragraph in enumerate(draft_paragraphs)}
    required = package_exclusion.required_keys(program)
    records = _confirmed_records(student, required=required)
    credentials = _confirmed_credentials(student, required)
    def record_rows(category):
        return [
            {"title": record.title, "detail": record.description or ""}
            for record in records if record.category == category
        ]

    identity = draft.content_json.get("paper_identity", {}) if draft else {}
    resume = {
        "photo": identity.get("photo"),
        "name": identity.get("name") or student.display_name,
        "class_name": identity.get("class_name") or (profile.class_name if profile else ""),
        "student_no": profile.student_no if profile else "",
        "competitions": record_rows("competition"),
        "credentials": [{"title": item.credential_name, "detail": item.level or ""} for item in credentials],
        # 證照證明章自動附上的證照圖片：跟 Word 匯出（package_service._credential_body）同一套規則，
        # 只放已確認、上傳檔是圖片且找得到檔案的（測試報告 T01，2026-11-25）
        "credential_images": [
            {"title": item.credential_name, "document_id": item.source_document.id}
            for item in credentials
            if item.source_document and _image_path(item.source_document.file_path, item.source_document.display_name)
        ],
        "leaderships": record_rows("leadership"),
        "activities": record_rows("activity"),
        "projects": [
            {"title": record.title, "detail": record.description or ""}
            for record in records if "project" in package_exclusion.portfolio_keys(record)
        ],
    }
    bio_paragraphs = [{"title": heading(p), "text": p["text"], "index": indexes[id(p)]} for p in bio]
    plan_paragraphs = [{"title": heading(p), "text": p["text"], "index": indexes[id(p)]} for p in plan]
    chapters = [c for c in chapter_order(program) if c["code"] != "01"]
    chapters.insert(0, {"code": "resume", "title": "簡歷表", "weight": 0})
    page = 3  # 1 封面、2 目錄
    toc = []
    for position, chapter in enumerate(chapters, start=1):
        pages = 1
        if chapter["code"] == "04":
            pages = max(1, math.ceil(sum(len(p["text"]) for p in bio_paragraphs) / CHARS_PER_PAGE))
        elif chapter["code"] == "03":
            chapter = {**chapter, "title": "求學歷程"}
            pages = max(1, len(years))
        toc.append({"no": f"{position:02d}", "code": chapter["code"], "title": chapter["title"],
                    "weight": chapter["weight"], "weight_item": chapter.get("weight_item", ""), "page": page, "pages": pages})
        page += pages
    return {
        "cover": {"year": program.admission_year, "school": program.school_name,
                  "department": program.department_name, "applicant": student.display_name},
        "toc": toc, "draft_id": draft.id if draft else None, "materials": paper_materials_for(student, program, draft), "resume": resume, "bio": bio_paragraphs, "plan": plan_paragraphs, "years": years,
        "has_draft": bool(bio_paragraphs or plan_paragraphs),
        "excluded_note": bool(package_exclusion.required_keys(program) is not None),
    }
