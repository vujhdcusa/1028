"""科主任（含副主任）檢視全年級學生的詳細資料（2026-11-19 使用者決定）。

- 唯讀，科主任（`staff_roles.is_chief`）；2026-11-26 起科助也可以（主任可在科助權限「查看全年級學生」關掉）；其他行政人員不行。
- 每次打開學生詳細頁都寫操作紀錄 `staff.student_view`，只記學生編號與看了哪些區塊，不記內容。
- 缺曠只存學期合計；這裡顯示合計，不送外部 AI（規則 2026-11-19 改成：本人、班導、科主任可看）。
"""

from sqlalchemy.orm import contains_eager

from app.extensions import db
from app.models import (CredentialRecord, LearningCourseRecord, PackageReview, SchoolAwardRecord, StudentProfile,
                        TransferCreditRecord, User)
from app.services import award_source, autobiography_service, graduation_case_service, graduation_check_service, read_once, target_preferences
from app.services.journey_service import current_grade
from app.services.package_service import latest_review

GRADE_LABELS = {1: "專一", 2: "專二", 3: "專三", 4: "專四", 5: "專五"}
SECTIONS = ["基本資料", "畢業門檻", "成績", "證照", "缺曠合計", "獎懲", "目標校系與備審", "自傳", "實習履歷", "學生上傳的備審", "學校指定表件", "轉學抵免進度"]
SUMMARY_KEYS = {"met": "ok", "gap": "gap", "waiting": "check", "progress": "progress"}
DEFERRED_FILTER = "延畢"
STATUS_FILTERS = {SUMMARY_KEYS[key]: graduation_check_service.STATUS_LABELS[key][0] for key in SUMMARY_KEYS}


def _item_rows(assessment):
    rows = []
    for key, item in (assessment.get("items") or {}).items():
        result = item.get("result")
        label, tag = graduation_check_service.RESULT_LABELS.get(result, (str(result), "tag--warn"))
        if key == "certificates" and result == "progress":
            label = "尚未達成"  # 主任端走查 2026-11-26：證照不是「修課中」；專四下以前還沒到正式列缺口的時間
        rows.append({"key": key, "label": graduation_case_service.ITEM_LABELS.get(key, key), "status": result,
                     "status_label": label, "tag": tag, "reason": item.get("detail") or ""})
    return rows


# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄、原始文件、系統設定、轉學生抵免進度紀錄
# 功能 F-17、F-19、F-20｜共用程式
def graduation_summary(student, curriculum=None):
    """回傳 (摘要鍵 gap／ok／check／progress, 缺口項目文字清單, 各項目列)。判定一律來自 graduation_check_service.student_status。
    curriculum：名單一次算很多人時，把修業科目表先讀好傳進來，不要每位學生重讀（12-02 多人同時使用測試）。"""
    try:
        status = graduation_check_service.student_status(student, curriculum=curriculum)
    except Exception:  # noqa: BLE001  缺資料的學生不要讓整份清單壞掉
        return "check", [], []
    key = SUMMARY_KEYS[status["key"]]
    return key, [row["text"] for row in status["gap_items"]], _item_rows(status["assessment"])


# 讀寫的資料表：學習歷程產出、備審審查紀錄
# 功能 F-17、F-19｜共用程式
def bio_status(student, targets):
    """自傳狀態（科主任名單用）。沒有自傳草稿就不會是「導師已確認」；字樣和導師端相同，不再寫「已通過」。"""
    reviews = [r for r in (latest_review(student, t.program) for t in targets) if r is not None]
    has_draft = any(autobiography_service.latest_draft(student, t.program) is not None for t in targets)
    if not has_draft:
        # 12-28 大測試 F-26：學生可以還沒寫自傳就先送備審；這一欄是自傳狀態，沒有自傳就寫「未開始」，
        # 不跟著備審審查寫「待審閱／請修改」（點進去卻是「學生還沒有自傳」）
        return "未開始", "tag--warn"
    if has_draft and any(r.status == "confirmed" for r in reviews):
        return "導師已確認", "tag--ok"
    if any(r.status == "pending" for r in reviews):
        return "待審閱", "tag--accent"
    if any(r.status == "needs_revision" for r in reviews):
        return "請修改", "tag--danger"
    if has_draft:
        return "草稿中", "tag--info"
    return "未開始", "tag--warn"


# 名單預設排序：需要處理的在前（有缺口 → 資料待確認 → 修課中 → 已達門檻），同一狀態依學號（2026-11-30 走查 W01）
STATUS_ORDER = {"gap": 0, "check": 1, "progress": 2, "ok": 3}


# 12-02 多人同時使用測試：全年級名單每開一次（連換頁也是）都把 380 位學生的畢業門檻重算一遍，單人要 1.7 秒；
# 幾個人同時開，全站其他人的頁面都跟著變慢（40 人同時測，這一頁等到 14 秒）。
# 改成：修業科目表全科共用一份；每位學生的判定留 15 秒（學生詳細頁不留，一律現算）。測試時不留。
LIST_STATUS_SECONDS = 15
_LIST_STATUS_CACHE = {}
_LIST_STATUS_LOCK = __import__("threading").Lock()  # 暫存到期時很多人同時開，只讓一個人重算，其他人等結果


def _summary_for_list(student, shared):
    """名單用的 (摘要鍵, 缺口文字)。shared 是這一次名單共用的修業科目表。"""
    import time
    from flask import current_app, has_app_context
    use_cache = has_app_context() and not current_app.testing
    kept = _LIST_STATUS_CACHE.get(student.id) if use_cache else None
    if kept and time.monotonic() - kept[0] < LIST_STATUS_SECONDS:
        return kept[1], list(kept[2])
    if use_cache:
        with _LIST_STATUS_LOCK:
            kept = _LIST_STATUS_CACHE.get(student.id)
            if kept and time.monotonic() - kept[0] < LIST_STATUS_SECONDS:
                return kept[1], list(kept[2])
            key, gaps = _compute_for_list(student, shared)
            _LIST_STATUS_CACHE[student.id] = (time.monotonic(), key, list(gaps))
            return key, gaps
    return _compute_for_list(student, shared)


def _compute_for_list(student, shared):
    if "curriculum" not in shared:
        try:
            shared["curriculum"] = graduation_check_service.load_curriculum()
        except Exception:  # noqa: BLE001  讀不到就讓每位學生照原本的方式自己讀
            shared["curriculum"] = None
    key, gaps, _ = graduation_summary(student, curriculum=shared["curriculum"])
    return key, gaps


# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄、原始文件、學生基本資料、系統設定、轉學生抵免進度紀錄、使用者帳號
# 功能 F-17、F-19｜共用程式
def summaries(grade=None, class_name="", query=""):
    with read_once.scope():  # 12-28 測試報告 F022：全科共用的規則整份名單只讀一次
        return _summaries(grade, class_name, query)


def _summaries(grade, class_name, query):
    """只算畢業狀態的輕量名單（件數、排序要用全部的人）；細節欄位交給 enrich() 只算這一頁。已停用的學生不列。"""
    rows = []
    base = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
            .options(contains_eager(User.student_profile))
            .filter(User.role == "student", User.is_active.is_(True)))
    if class_name == DEFERRED_FILTER:  # 延畢生不掛班（2026-11-29），用班級下拉的「延畢生」找
        base = base.filter(StudentProfile.deferred_graduation.is_(True))
    elif class_name:
        base = base.filter(StudentProfile.class_name == class_name)
    elif not query:
        # 12-01 使用者決定：沒有指定班級時，全年級名單不列延畢生（要看就選班級下拉的「延畢生」，或直接搜尋學號、姓名）
        base = base.filter(StudentProfile.deferred_graduation.is_(False))
    shared = {}  # 這一次名單共用的修業科目表（要用到才讀）
    for student in base.order_by(StudentProfile.student_no).all():
        profile = student.student_profile
        student_grade = current_grade(profile.admission_year)
        if grade and student_grade != grade:
            continue
        text = f"{profile.student_no} {student.display_name}"
        if query and query.lower() not in text.lower():
            continue
        key, gaps = _summary_for_list(student, shared)
        rows.append({
            "student": student, "profile": profile, "grade": student_grade,
            "grade_label": GRADE_LABELS.get(student_grade, "—"),
            "status_key": key, "status_label": STATUS_FILTERS[key], "gaps": gaps,
        })
    return rows


# 讀寫的資料表：學生基本資料、使用者帳號
# 功能 F-19｜共用程式
def deferred_count(grade=None):
    """全年級名單沒列出來的延畢生有幾位（12-28 大測試 L-03）。
    條件和 summaries(grade, DEFERRED_FILTER, "") 一樣（在學、標了延畢、年級相符），但只查入學學年度、
    不算畢業狀態：原本為了這一個數字把延畢生的畢業門檻整個再算一遍。"""
    years = (db.session.query(StudentProfile.admission_year)
             .join(User, StudentProfile.user_id == User.id)
             .filter(User.role == "student", User.is_active.is_(True),
                     StudentProfile.deferred_graduation.is_(True)).all())
    return sum(1 for (year,) in years if not grade or current_grade(year) == grade)


# 把需要注意的學生排在最前面
# 功能 F-19｜共用程式
def sort_attention_first(rows):
    return sorted(rows, key=lambda row: (STATUS_ORDER.get(row["status_key"], 9), row["profile"].student_no or ""))


# 讀寫的資料表：招生規則版本、證照成果、課程與成績紀錄、學習歷程產出、備審審查紀錄、學校獎懲紀錄、學生升學目標、轉學生抵免進度紀錄
# 功能 F-17、F-19｜共用程式
def enrich(row, active_ids=None):
    """補上名單細節欄位（目標校系、自傳狀態、證照、不及格、懲處、轉學生）；只對要顯示的那幾位做。"""
    student = row["student"]
    if active_ids is None:
        active_ids = target_preferences.current_program_ids()
    ranked = target_preferences.display_rows(student, active_ids=active_ids)
    stu_targets = [target for target, _ in ranked]
    if not stu_targets:
        target_summary, bio_status_label, bio_status_tag = "尚未設定", "未開始", "tag--warn"
    else:
        first_prog = stu_targets[0].program
        target_summary = f"{len(stu_targets)} 個目標校系"
        if ranked[0][1] == 1:
            target_summary += f"（第 1 志願：{first_prog.school_name} {first_prog.department_name}）"
        bio_status_label, bio_status_tag = bio_status(student, stu_targets)
    failed, retake = course_flags(_confirmed_courses(student))[:2]
    row.update({
        "certificates": CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").count(),
        "failed_count": len(failed),
        "retake_count": len(retake),
        "punishments": SchoolAwardRecord.query.filter_by(student_id=student.id, record_type="punishment").count(),
        "transfer": TransferCreditRecord.query.filter_by(student_id=student.id).first() is not None,
        "target_summary": target_summary,
        "bio_status_label": bio_status_label,
        "bio_status_tag": bio_status_tag,
    })
    return row


# 讀寫的資料表：招生規則版本、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出、備審審查紀錄、學校獎懲紀錄、原始文件……
# 功能 F-17｜共用程式
def students(grade=None, class_name="", query="", status=""):
    """依條件篩選學生，每位附年級、畢業狀態與全部細節欄位（工作台統計等不分頁的地方用）。"""
    active_ids = target_preferences.current_program_ids()
    return [enrich(row, active_ids) for row in summaries(grade, class_name, query)
            if not status or row["status_key"] == status]


# 功能 F-17、F-19、F-20｜共用程式
def course_flags(courses):
    """不及格與需重修（2026-11-26 科助也要看）。不及格＝已確認成績低於 60 分；
    需重修＝不及格、而且之後沒有同名科目的及格紀錄。只供提醒，重修與補考以教務處規定為準。"""
    passed = {c.course_name for c in courses if c.score is not None and c.score >= 60}
    failed = [c for c in courses if c.score is not None and c.score < 60]
    retake = [c for c in failed if c.course_name not in passed]
    return failed, retake


def _confirmed_courses(student):
    return (LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed")
            .order_by(LearningCourseRecord.school_year, LearningCourseRecord.semester).all())


# 讀寫的資料表：學生基本資料
# 功能 F-22｜共用程式
def class_names():
    """班級清單依年級排（12-02：原本字面排序會變成一、三、二、五、四）。"""
    from app.services.filter_guard import class_grade_order
    return sorted({p.class_name for p in StudentProfile.query.all() if p.class_name}, key=class_grade_order)


# 讀寫的資料表：學生基本資料、使用者帳號
# 功能 F-19、F-23、F-24、F-25｜共用程式
def class_options(include_deferred=False):
    """班級下拉的選項與它屬於哪些年級、入學學年度（12-02 篩選連動：選專五只列專五的班）。
    年級、學年度依這班「在學」學生的入學學年度算（和名單本身的算法一樣）；算不出來的班不加限制。
    回傳 [{"value", "label", "grades": [..], "cohorts": [..]}]，已依年級排序；include_deferred 時最後加「延畢生」。"""
    from app.services.filter_guard import class_grade_order
    active = {user_id for (user_id,) in db.session.query(User.id).filter(User.role == "student", User.is_active.is_(True))}
    groups, deferred = {}, {"grades": set(), "cohorts": set()}
    for profile in StudentProfile.query.all():
        is_active = profile.user_id in active
        targets = []
        if profile.class_name:
            targets.append(groups.setdefault(profile.class_name, {"grades": set(), "cohorts": set()}))
        if profile.deferred_graduation:
            targets.append(deferred)
        if not is_active or not profile.admission_year:
            continue
        for target in targets:
            target["grades"].add(current_grade(profile.admission_year))
            target["cohorts"].add(profile.admission_year)
    options = [{"value": name, "label": name, "grades": sorted(info["grades"]), "cohorts": sorted(info["cohorts"])}
               for name, info in sorted(groups.items(), key=lambda item: class_grade_order(item[0]))]
    if include_deferred:
        options.append({"value": DEFERRED_FILTER, "label": "延畢生（不掛班）",
                        "grades": sorted(deferred["grades"]), "cohorts": sorted(deferred["cohorts"])})
    return options


# 讀寫的資料表：學生基本資料、使用者帳號
# 功能 F-19、F-23、F-24、F-25｜共用程式
def reconcile_scope(grade=None, class_name="", cohort=None, options=None):
    """網址帶了互相矛盾的年級、入學學年度、班級（例如「專五＋五資一孝」）時，把下一層改回全部並說明（12-02）。
    回傳 (grade, class_name, cohort, 說明清單)。上下層：年級 → 入學學年度 → 班級。"""
    from app.services.filter_guard import reconcile
    notes = []
    if grade and cohort and current_grade(cohort) != grade:
        _value, note = reconcile(str(cohort), set(), label="入學學年度", parent_text=GRADE_LABELS.get(grade, ""))
        cohort = None
        notes.append(note)
    if class_name and (grade or cohort):
        options = options if options is not None else class_options(include_deferred=True)
        allowed = {option["value"] for option in options
                   if (not grade or not option["grades"] or grade in option["grades"])
                   and (not cohort or not option["cohorts"] or cohort in option["cohorts"])}
        parent = "、".join(text for text in (GRADE_LABELS.get(grade, "") if grade else "",
                                            f"{cohort} 學年度入學" if cohort else "") if text)
        class_name, note = reconcile(class_name, allowed, label="班級", parent_text=parent)
        if note:
            notes.append(note)
    return grade, class_name, cohort, notes


PRIVATE_SECTIONS = ("自傳", "實習履歷", "學生上傳的備審", "學校指定表件")  # 12-28 學生上傳的備審比照自傳：科助看不到


# 功能 F-20｜共用程式
def sections_for(include_private):
    """這次打開詳細頁看得到的區塊（寫進操作紀錄）。"""
    return [name for name in SECTIONS if include_private or name not in PRIVATE_SECTIONS]


# 讀寫的資料表：招生規則版本、缺曠學期合計、自傳段落意見、自傳修改建議、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出……
# 功能 F-20｜共用程式
def detail(student, include_private=True):
    """學生詳細頁要的所有區塊（唯讀）。
    include_private=False（科助）：拿掉自傳、導師建議、段落註解與實習履歷（2026-11-29 使用者決定：科助只有這兩項不能看）。"""
    data = _detail(student)
    if not include_private:
        for target in data["targets"]:
            target.update(autobiography=None, suggestions=[], comments=[])
        data["internship_resume"] = None
    data["private_hidden"] = not include_private
    return data


def _detail(student):
    from app.models.attendance import AttendanceSummary
    from app.models import AutobiographySuggestion, AutobiographyComment
    from app.services import internship_resume_draft
    profile = student.student_profile
    key, gaps, items = graduation_summary(student)
    targets = []
    ranked = target_preferences.display_rows(student)
    programs = [(row.program, rank) for row, rank in ranked]
    chosen = {row.rule_version_id for row, _ in ranked}
    previous = PackageReview.query.filter_by(student_id=student.id).order_by(PackageReview.id)
    cancelled = dict.fromkeys(review.program for review in previous if review.rule_version_id not in chosen)
    for program, rank in [*programs, *((program, None) for program in cancelled)]:
        review = latest_review(student, program)
        draft = autobiography_service.latest_draft(student, program)
        sugs = AutobiographySuggestion.query.filter_by(student_id=student.id, program_id=program.id).order_by(AutobiographySuggestion.created_at).all()
        comments = AutobiographyComment.query.filter_by(student_id=student.id, program_id=program.id).order_by(AutobiographyComment.created_at).all()
        targets.append({
            "program": program, "review": review, "preference_rank": rank, "cancelled": program.id not in chosen,
            "autobiography": ({"version": autobiography_service.version_of(draft),
                               "paragraphs": draft.content_json.get("paragraphs", []),
                               "versions": len(autobiography_service.versions(student, program))} if draft else None),
            "suggestions": sugs,
            "comments": comments,
        })

    # 實習履歷資料
    resume_row = internship_resume_draft.latest_row(student, for_teacher=True)
    resume_draft = internship_resume_draft.load(student, for_teacher=True) if resume_row else None
    resume_choices = internship_resume_draft.saved_choices(student, for_teacher=True) if resume_row else None
    internship_resume_info = None
    if resume_row:
        texts = (resume_choices or {}).get("texts", {})
        bio_sections = [
            {"key": "family", "title": "家庭生活", "text": texts.get("family", "")},
            {"key": "study", "title": "求學經過及社團活動", "text": texts.get("study", "")},
            {"key": "skill", "title": "個人專長及簡要經歷", "text": texts.get("skill", "")},
            {"key": "future", "title": "未來生涯規劃", "text": texts.get("future", "")},
        ]
        internship_resume_info = {
            "period": resume_draft.get("period", ""),
            "email": resume_draft.get("email", ""),
            "phone": resume_draft.get("phone", ""),
            "bio_sections": bio_sections,
            "has_data": bool(resume_draft.get("period") or any(s["text"] for s in bio_sections)),
            "updated_at": resume_row.created_at,
        }

    awards = (SchoolAwardRecord.query.filter_by(student_id=student.id)
              .order_by(SchoolAwardRecord.date, SchoolAwardRecord.id).all())
    return {
        "student": student, "profile": profile, "grade": current_grade(profile.admission_year) if profile else None,
        "status_key": key, "status_label": STATUS_FILTERS[key], "gaps": gaps, "grad_items": items,
        "courses": _confirmed_courses(student),
        "failed": course_flags(_confirmed_courses(student))[0],
        "retake": course_flags(_confirmed_courses(student))[1],
        "credentials": (CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed")
                        .order_by(CredentialRecord.id).all()),
        "attendance": (AttendanceSummary.query.filter_by(student_id=student.id)
                       .order_by(AttendanceSummary.school_year, AttendanceSummary.semester).all()),
        "awards": awards, "award_sources": award_source.for_records(awards),
        # 12-28 大測試 F-27：證照區要寫出哪幾張有採計、哪些不採計與原因（只讀判定結果，判定本身沒有改）
        "cert_status": graduation_check_service.certificate_status(student),
        "targets": targets,
        "internship_resume": internship_resume_info,
        "transfer": TransferCreditRecord.query.filter_by(student_id=student.id).first(),
    }
