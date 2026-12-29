"""把學生的六類學習資料整理成「專一到專五」的五年資料夾。

學年欄位可能填年級（1～5）或民國學年度（例如 113），兩種都接受。
"""

from datetime import date

from app.models import CredentialRecord, LearningCourseRecord, Portfolio

CATEGORY_KEYS = ["grades", "credential", "activity", "competition", "service", "leadership"]

CATEGORY_LABELS = {
    "grades": "成績與學分",
    "credential": "證照",
    "activity": "活動",
    "competition": "競賽",
    "service": "服務學習",
    "leadership": "幹部經歷",
    "project": "專題與作品集",
    "internship": "實習",
    "coursework": "學習檔案",
    "award": "獎狀",
    "works": "作品集",  # 2026-11-28：自己貼 GitHub 連結的作品，和學校規範的實務專題分開
}

# 實習與學習檔案：可傳簡報檔、可貼雲端連結、可請 AI 整理，也都算專題作品。各處都用這個常數，不要再寫死。
LEARNING_OUTCOME_CATEGORIES = ("internship", "coursework", "works")

# 由學生自行新增的經歷與作品（成績與證照來自上傳的文件）
EXPERIENCE_CATEGORIES = ["activity", "competition", "service", "leadership", "project", "internship", "coursework", "award", "works"]

# 不在五年地圖六個欄裡的經歷分類，地圖上放到哪一欄。
MAP_FOLDER_OF = {"project": "activity", "internship": "activity", "coursework": "activity", "award": "competition", "works": "activity"}

GRADE_LABELS = {1: "專一", 2: "專二", 3: "專三", 4: "專四", 5: "專五"}


# 很多功能都會用到（共 79 個功能），改這裡會影響全站，改之前先跑完整測試
def academic_year_of(day):
    """民國學年度：每年 8 月 1 日開始新學年。"""
    year = day.year - 1911
    return year if day.month >= 8 else year - 1


# 很多功能都會用到（共 40 個功能），改這裡會影響全站，改之前先跑完整測試
def grade_for(school_year, admission_year):
    """把年級或民國學年度換算成 1～5 年級；無法判斷時回傳 None。"""
    if school_year is None:
        return None
    if 1 <= school_year <= 5:
        return school_year
    if admission_year is None:
        return None
    grade = school_year - admission_year + 1
    return grade if 1 <= grade <= 5 else None


# 依入學年度算出目前是幾年級
# 很多功能都會用到（共 59 個功能），改這裡會影響全站，改之前先跑完整測試
def current_grade(admission_year, today=None):
    if admission_year is None:
        return None
    grade = academic_year_of(today or date.today()) - admission_year + 1
    return min(max(grade, 1), 5)


def _empty_categories():
    return {key: [] for key in CATEGORY_KEYS}


# 整理學生每學期的歷程（成績、活動、證照、獎懲）
# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 很多功能都會用到（共 31 個功能），改這裡會影響全站，改之前先跑完整測試
def build_journey(student, today=None, *, include_evidence=False):
    profile = student.student_profile
    admission_year = profile.admission_year if profile else None
    folders = {grade: _empty_categories() for grade in GRADE_LABELS}
    unsorted = _empty_categories()

    def place(grade, category, item):
        (folders[grade] if grade else unsorted)[category].append(item)

    courses = LearningCourseRecord.query.filter_by(student_id=student.id).order_by(LearningCourseRecord.id).all()
    for course in courses:
        place(grade_for(course.year_for_placement, admission_year), "grades", {
            "id": f"course-{course.id}",  # 來源＋資料庫編號：改標題也不會變（首頁拼圖桌的片靠它固定位置）
            "title": course.course_name,
            "document_id": course.source_document_id,
            "confirmation_status": course.confirmation_status,
            "detail": " · ".join(part for part in (
                f"{course.credits} 學分" if course.credits is not None else "",
                f"{course.score} 分" if course.score is not None else (course.status_mark or ""),
            ) if part),
        })

    credentials = CredentialRecord.query.filter_by(student_id=student.id).order_by(CredentialRecord.id).all()
    for credential in credentials:
        year = academic_year_of(credential.issue_date) if credential.issue_date else None
        place(grade_for(year, admission_year), "credential", {
            "id": f"credential-{credential.id}",
            "title": credential.credential_name,
            "document_id": credential.source_document_id,
            "confirmation_status": credential.confirmation_status,
            "detail": credential.level or "",
        })

    portfolios = Portfolio.active().filter_by(student_id=student.id).order_by(Portfolio.id).all()
    unsorted_count = 0
    for record in portfolios:
        if record.category not in EXPERIENCE_CATEGORIES:
            unsorted_count += 1
            continue
        # 五年地圖只有六個欄：專題、實習、學習檔案放「活動」，獎狀放「競賽」，明細前面標出原本的分類。
        folder_key = MAP_FOLDER_OF.get(record.category, record.category)
        place(grade_for(record.school_year, admission_year), folder_key, {
            "id": f"portfolio-{record.id}",
            "title": record.title,
            "confirmation_status": record.status,
            "category": record.category,  # 原始分類（走查 R7：首頁便條用原本的名稱）
            "detail": (f"{CATEGORY_LABELS[record.category]} · " if record.category in MAP_FOLDER_OF else "") + (record.description or ""),
            "source": "" if record.source == "student" else record.source_label,
            "attachments": [
                (evidence.id, evidence.display_name, evidence.preview_kind)
                for evidence in record.evidence_items if evidence.is_available and evidence.file_path and not evidence.external_url
            ] if include_evidence else [],
        })

    def counted(items):  # 姓名不符、還在等導師確認的看得到，但不算「已經有了」
        return sum(item.get("confirmation_status") != "awaiting_teacher" for item in items)

    totals = {key: 0 for key in CATEGORY_KEYS}
    years = []
    for grade, categories in folders.items():
        count = 0
        for key, items in categories.items():
            totals[key] += counted(items)
            count += len(items)
        years.append({"grade": grade, "label": GRADE_LABELS[grade], "categories": categories, "count": count})
    for key, items in unsorted.items():
        totals[key] += counted(items)
        unsorted_count += len(items)

    return {
        "current_grade": current_grade(admission_year, today),
        "admission_year": admission_year,
        "years": years,
        "unsorted": unsorted,
        "unsorted_count": unsorted_count,
        "totals": totals,
        "missing_categories": [key for key in CATEGORY_KEYS if totals[key] == 0],
    }
