"""備審 A4 頁面（參考學長姐的備審作品）：封面、客製目錄、簡歷表、自傳、求學歷程（代表課程 → 課程延伸成果）、
企業實習、社團、作品集、報考動機與未來規劃。資料只用學生已確認的，順序依校系簡章加權。"""

import math
import re

from app.services import autobiography_comment_service, autobiography_layouts, package_exclusion, package_service, prospectus_toc
from app.services.autobiography_service import clean_paragraph_format, latest_draft, paper_materials_for, paper_notes_for, photo_parts, PAPER_NOTE_MAX_LENGTH, PAPER_PHOTO_CAPTION_MAX_LENGTH
from app.services.journey_service import build_journey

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


# 功能 S-63、S-66、S-67、T-19｜共用程式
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


# 讀寫的資料表：自傳段落意見、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、使用者帳號
# 功能 S-63、S-66、S-67、T-19｜共用程式
def build(student, program, *, keep_empty=False, draft=None):
    """回傳備審 A4 頁面要用的所有資料。keep_empty＝True（自傳頁 A4 編輯）時連空段落也放上紙面，可以直接打字。
    draft：還沒起稿時用來預覽範例 A4 的暫時草稿（不存資料庫，id 是 None）；沒給就用最新一版。"""
    journey = build_journey(student)
    years = study_years(journey)
    draft = draft if draft is not None else latest_draft(student, program)
    bio, plan, heading = package_service._draft_parts(student, program, draft=draft, keep_empty=keep_empty)
    draft_paragraphs = draft.content_json.get("paragraphs", []) if draft else []
    indexes = {id(paragraph): index for index, paragraph in enumerate(draft_paragraphs)}
    resume = package_service.paper_resume(student, program, draft)
    def paper_paragraph(paragraph):
        parts, trailing = photo_parts(paragraph)
        return {"title": heading(paragraph), "text": paragraph["text"], "index": indexes[id(paragraph)],
                "hint": paragraph.get("hint", ""), "images": paragraph.get("images", []),
                "placed": bool(paragraph.get("image_positions")), "parts": parts, "trailing": trailing,
                "format": clean_paragraph_format(paragraph.get("format"))}

    bio_paragraphs = [paper_paragraph(p) for p in bio]
    plan_paragraphs = [paper_paragraph(p) for p in plan]
    chapters = package_service.package_chapters(program)
    page = 3  # 1 封面、2 目錄
    toc = []
    grouped = prospectus_toc.outline(program, chapters) is not None
    for position, chapter in enumerate(chapters, start=1):
        pages = 1
        if chapter["code"] == "04":
            pages = max(1, math.ceil(sum(len(p["text"]) for p in bio_paragraphs) / CHARS_PER_PAGE))
        toc.append({"no": chapter.get("no", "") if grouped else f"{position:02d}", "group": chapter.get("group"), "code": chapter["code"], "title": chapter["title"],
                    "weight": chapter["weight"], "weight_item": chapter.get("weight_item", ""), "page": page, "pages": pages})
        page += pages
    toc_groups = prospectus_toc.outline(program, toc)
    for group in toc_groups or []:
        group["text"] = prospectus_toc.group_text(group) if group["no"] else ""
        if group["no"] and group["chapters"]:
            group["chapters"][0]["group_text"] = group["text"]
    records = package_service._confirmed_records(student, required=package_exclusion.required_keys(program))
    chapter_items = {chapter["code"]: [{"title": record.title, "detail": record.description or ""} for record in records
                                       if set(chapter["keys"]) & package_exclusion.chapter_keys(record)]
                     for chapter in chapters if chapter["code"] in ("07", "08", "09", "10", "31", "32")}
    own_chapter = {chapter["code"] for chapter in chapters}
    layout_key = autobiography_layouts.selected(draft)
    return {
        "cover": package_service.cover_details(student, program, draft),
        "toc": toc, "draft_id": draft.id if draft else None, "materials": paper_materials_for(student, program, draft), "resume": resume, "bio": bio_paragraphs, "plan": plan_paragraphs, "years": years,
        "transcript_scans": package_service.transcript_scans(student, program),  # 12-03：成績單掃描圖放進第 03 章
        "resume_sections": [(key, title, "32" if key == "leaderships" and "32" in own_chapter else code)
                            for key, title, code in package_service.RESUME_SECTIONS],
        "chapter_items": chapter_items, "toc_groups": toc_groups, "toc_suggested": prospectus_toc.SUGGESTED,
        "limits": [(text, bool(limit) and page - 1 > limit) for text, limit in prospectus_toc.limits(program)], "resume_item_limit": package_service.RESUME_ITEM_LIMIT,
        "paper_notes": paper_notes_for(draft), "paper_note_max_length": PAPER_NOTE_MAX_LENGTH,
        "paper_photo_caption_max_length": PAPER_PHOTO_CAPTION_MAX_LENGTH,
        "has_draft": bool(bio_paragraphs or plan_paragraphs),
        "page_feedback": autobiography_comment_service.portfolio_feedback(student, program) if draft and draft.id else {},
        "autobiography_layout": layout_key,
        "package_layout": autobiography_layouts.LAYOUTS[layout_key],
        "excluded_note": bool(package_exclusion.required_keys(program) is not None),
    }
