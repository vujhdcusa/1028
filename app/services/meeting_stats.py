"""科主任與科助的達成率與預警（2026-11-24）。

畫面、點數字看名單、Excel 匯出都走這一個檔，口徑只有一套：
- 對象：在學（啟用中）且有入學學年度的學生；年級依入學學年度換算（沿用 `journey_service.current_grade`）。
- 畢業門檻達成率：`graduation_check_service.assess` 的整體結果為「各項目都已達成」的人數 ÷ 學生數。
- 證照取得率：至少有一張「已確認」證照的人數 ÷ 學生數。
- 備審完成率：有目標校系的學生中，至少一個目標校系最新送審已被導師確認的人數 ÷ 有目標校系的學生數。
- 預警人數：符合任一原因的學生人數。原因有「畢業門檻有缺口」「備審被退回」「缺曠合計偏高」。
- 缺曠只用學期合計；科主任與有「查看全年級學生」權限的科助可看（2026-11-26 使用者決定開放科助），主任關掉權限時科助的預警不含缺曠、也沒有名單。
- 缺曠偏高門檻（最近一學期「至今缺課總時數」達「應上課 1/3 總時數」的一半）是提議值，尚未和學校學則核對。
"""

from collections import OrderedDict
from datetime import date
from io import BytesIO

import openpyxl
from openpyxl.styles import Font

from app.models import AttendanceSummary, CredentialRecord, PackageReview, StudentProfile, User
from app.services import graduation_check_service, sheet_safe, staff_roles, target_preferences
from app.services.journey_service import current_grade

GROUP_BY = {"class": "班級", "grade": "年級", "cohort": "入學學年度"}
GRADE_LABELS = {1: "專一", 2: "專二", 3: "專三", 4: "專四", 5: "專五"}
ABSENCE_WATCH_RATIO = 0.5
ABSENCE_TOTAL_KEY = "至今缺課總時數"
ABSENCE_LIMIT_KEY = "應上課 1/3 總時數"
REASON_GAP, REASON_RETURNED, REASON_ABSENCE = "畢業門檻有缺口", "備審被退回", "缺曠合計偏高"
METRICS = {
    "students": "全部學生", "grad_met": "畢業門檻已達成", "grad_open": "畢業門檻尚未達成",
    "cert_have": "已有證照", "cert_none": "還沒有證照",
    "review_done": "備審導師已確認", "review_open": "有目標但備審未完成", "alert": "預警",
}
# 12-02 走查第 41 項：原本 8 行，還把「提議值，尚未和學校學則核對」這種開發中註記給主任看；收成 4 行
RULES = [
    "對象：在學、有入學學年度的學生；年級依入學學年度換算。",
    "達成率：畢業門檻＝各項都已達成的人數 ÷ 學生數；證照＝有已確認證照的人數 ÷ 學生數；備審＝至少一個目標校系最新送審已被導師確認的人數 ÷ 有目標校系的人數。",
    "預警：畢業門檻有缺口、備審被退回、缺曠偏高（最近一學期缺課達應上課 1/3 總時數的一半）任一項。缺曠只用學期合計；主任關掉科助的「查看全年級學生」時，科助看到的預警不含缺曠、也沒有名單。",
    "畫面、點數字看到的名單與 Excel 用同一套算法；僅供討論參考，正式畢業資格以教務處為準。",
]


def _pct(part, whole):
    return round(part * 100 / whole, 1) if whole else None


def _absence_high(student):
    record = (AttendanceSummary.query.filter_by(student_id=student.id)
              .order_by(AttendanceSummary.school_year.desc(), AttendanceSummary.semester.desc()).first())
    totals = (record.totals or {}) if record else {}
    absent, limit = totals.get(ABSENCE_TOTAL_KEY), totals.get(ABSENCE_LIMIT_KEY)
    try:
        return bool(limit) and float(absent) >= float(limit) * ABSENCE_WATCH_RATIO
    except (TypeError, ValueError):
        return False


def _facts(student, active_ids, curriculum=None):
    """一位學生的所有指標只在這裡算一次。curriculum：全科共用的修業科目表（12-02：不要每位學生重讀一次）。"""
    profile = student.student_profile
    try:
        overall = graduation_check_service.student_status(student, curriculum=curriculum)["key"]
    except Exception:  # noqa: BLE001  缺資料的學生不要讓整份報表壞掉
        overall = "waiting"
    targets = [row.program for row in target_preferences.current(student, active_ids=active_ids)]
    reviews = []
    for program in targets:
        review = (PackageReview.query.filter_by(student_id=student.id, rule_version_id=program.id)
                  .order_by(PackageReview.requested_at.desc(), PackageReview.id.desc()).first())
        reviews.append(review.status if review else None)
    returned = "needs_revision" in reviews
    reasons = []
    if overall == "gap":
        reasons.append(REASON_GAP)
    if returned:
        reasons.append(REASON_RETURNED)
    if _absence_high(student):
        reasons.append(REASON_ABSENCE)
    return {
        "student": student, "student_no": profile.student_no, "name": student.display_name,
        "class_name": profile.class_name or ("延畢" if profile.deferred_graduation else "未分班"), "grade": current_grade(profile.admission_year),
        "cohort": profile.admission_year, "grad": overall,
        "certs": CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").count(),
        "has_targets": bool(targets), "review_done": "confirmed" in reviews, "returned": returned,
        "target_names": [f"{p.school_name} {p.department_name}" for p in targets], "reasons": reasons,
    }


# 讀寫的資料表：系統設定
# 功能 C-11、F-17、F-23、F-24、F-25｜共用程式
def full_view(viewer):
    """看得到缺曠與名單：科主任，以及主任沒關掉「查看全年級學生」的科助（2026-11-26 使用者決定開放給科助）。"""
    from app.services import assistant_permissions
    if staff_roles.is_chief(viewer):
        return True
    return staff_roles.is_assistant(viewer) and assistant_permissions.allowed(viewer, "student_view")


# 12-02 走查第 36 項：主任工作台寫 34 位預警、這一頁寫 35 位。原因是工作台自己把整份統計留 2 分鐘，
# 這一頁每次重算，中間資料一變兩頁就對不上。改成兩頁（和點數字看名單）共用這裡同一份逐人資料，
# 一樣留 2 分鐘（全科算一次要 2 秒多），所以兩頁的數字一定相同；測試時不留。
FACTS_SECONDS = 120
_FACTS_CACHE = {}
_FACTS_LOCK = __import__("threading").Lock()


def _collect(include_absence, grade=None, class_name="", cohort=None):
    import time
    from flask import current_app, has_app_context
    key = (bool(include_absence), grade, class_name or "", cohort)
    use_cache = has_app_context() and not current_app.testing
    kept = _FACTS_CACHE.get(key) if use_cache else None
    if kept and time.monotonic() - kept[0] < FACTS_SECONDS:
        return [dict(item) for item in kept[1]]
    if not use_cache:
        return [dict(item) for item in _collect_now(include_absence, grade, class_name, cohort)]
    # 12-02 多人同時使用測試：站剛重開或暫存到期時，很多人同時開會各自重算一次（11 人同時開，互相卡到 47 秒）。
    # 同一時間只讓一個人算，其他人等他算完直接拿結果。
    # 已經有人在重算、而且手上有剛過期的舊結果：先給舊的，不用排隊等（最多舊 2 分鐘多幾秒）
    if kept and not _FACTS_LOCK.acquire(blocking=False):
        return [dict(item) for item in kept[1]]
    if not kept:
        _FACTS_LOCK.acquire()
    try:
        kept = _FACTS_CACHE.get(key)
        if kept and time.monotonic() - kept[0] < FACTS_SECONDS:
            return [dict(item) for item in kept[1]]
        facts = _collect_now(include_absence, grade, class_name, cohort)
        _FACTS_CACHE[key] = (time.monotonic(), facts)
    finally:
        _FACTS_LOCK.release()
    return [dict(item) for item in facts]


def warm_up():
    """開站時先把工作台與「達成率與預警」要用的全科統計算好，第一批登入的主任、科助不用等（12-02）。"""
    for include_absence in (True, False):
        _collect(include_absence)


def _collect_now(include_absence, grade=None, class_name="", cohort=None):
    active_ids = target_preferences.current_program_ids()
    query = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
             .filter(User.role == "student", User.is_active.is_(True), StudentProfile.admission_year.isnot(None)))
    if class_name:
        query = query.filter(StudentProfile.class_name == class_name)
    if cohort:
        query = query.filter(StudentProfile.admission_year == cohort)
    facts = []
    try:
        curriculum = graduation_check_service.load_curriculum()
    except Exception:  # noqa: BLE001  讀不到就讓每位學生照原本的方式自己讀
        curriculum = None
    for student in query.order_by(StudentProfile.student_no).all():
        item = _facts(student, active_ids, curriculum)
        if grade and item["grade"] != grade:
            continue
        if not include_absence:
            item["reasons"] = [r for r in item["reasons"] if r != REASON_ABSENCE]
        facts.append(item)
    return facts


def _group_of(item, group_by):
    if group_by == "grade":
        return GRADE_LABELS.get(item["grade"], "—"), item["grade"] or 0
    if group_by == "cohort":
        return f"{item['cohort']} 學年度入學", -(item["cohort"] or 0)
    from app.services.filter_guard import class_grade_order
    return item["class_name"], class_grade_order(item["class_name"])  # 12-02：班級依年級排，不照字面排（一、三、二……）


def _summary(label, items):
    count = len(items)
    met = sum(1 for i in items if i["grad"] == "met")
    certs = sum(1 for i in items if i["certs"] > 0)
    base = [i for i in items if i["has_targets"]]
    done = sum(1 for i in base if i["review_done"])
    alerts = sum(1 for i in items if i["reasons"])
    return {"label": label, "students": count, "grad_met": met, "grad_rate": _pct(met, count),
            "cert_have": certs, "cert_rate": _pct(certs, count), "review_base": len(base), "review_done": done,
            "review_rate": _pct(done, len(base)), "alerts": alerts, "alert_rate": _pct(alerts, count)}


def _check_group_by(group_by):
    return group_by if group_by in GROUP_BY else "class"


# 讀寫的資料表：招生規則版本、缺曠學期合計、證照成果、課程規劃版本、課程與成績紀錄、備審審查紀錄、原始文件、學生基本資料……
# 功能 C-11、F-17、F-23、F-25｜共用程式
def build(viewer, group_by="class", grade=None, class_name="", cohort=None):
    """畫面與 Excel 共用的彙總。科助拿到的數字不含缺曠。"""
    group_by = _check_group_by(group_by)
    include_absence = full_view(viewer)
    facts = _collect(include_absence, grade, class_name, cohort)
    groups = {}
    for item in facts:
        label, order = _group_of(item, group_by)
        groups.setdefault(label, {"order": order, "items": []})["items"].append(item)
    rows = [_summary(label, data["items"]) for label, data in sorted(groups.items(), key=lambda kv: kv[1]["order"])]
    distribution = OrderedDict()
    for item in facts:
        for name in item["target_names"]:
            distribution[name] = distribution.get(name, 0) + 1
    targets = [{"name": name, "students": count} for name, count in sorted(distribution.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {"rows": rows, "total": _summary("合計", facts), "targets": targets, "group_by": group_by,
            "include_absence": include_absence, "viewer": viewer,
            "filters": {"grade": grade, "class_name": class_name, "cohort": cohort}}


_MEMBER_TESTS = {
    "students": lambda i: True,
    "grad_met": lambda i: i["grad"] == "met",
    "grad_open": lambda i: i["grad"] != "met",
    "cert_have": lambda i: i["certs"] > 0,
    "cert_none": lambda i: i["certs"] == 0,
    "review_done": lambda i: i["has_targets"] and i["review_done"],
    "review_open": lambda i: i["has_targets"] and not i["review_done"],
    "alert": lambda i: bool(i["reasons"]),
}


# 讀寫的資料表：招生規則版本、缺曠學期合計、證照成果、課程規劃版本、課程與成績紀錄、備審審查紀錄、原始文件、學生基本資料……
# 功能 C-11、F-24、F-25｜共用程式
def members(viewer, metric, group_by="class", group="", grade=None, class_name="", cohort=None):
    """點數字看名單；科主任與有「查看全年級學生」權限的科助可以。`group` 空白代表合計。"""
    if not full_view(viewer):
        raise PermissionError("名單只給科主任與有權限的科助")
    if metric not in _MEMBER_TESTS:
        raise ValueError(metric)
    group_by = _check_group_by(group_by)
    result = []
    for item in _collect(True, grade, class_name, cohort):
        if group and _group_of(item, group_by)[0] != group:
            continue
        if _MEMBER_TESTS[metric](item):
            result.append({"student_id": item["student"].id, "student_no": item["student_no"], "name": item["name"],
                           "class_name": item["class_name"], "grade_label": GRADE_LABELS.get(item["grade"], "—"),
                           "grad_label": graduation_check_service.STATUS_LABELS.get(item["grad"], (item["grad"], ""))[0],
                           "certs": item["certs"], "targets": "、".join(item["target_names"]) or "—",
                           "review": ("導師已確認" if item["review_done"] else "被退回" if item["returned"]
                                      else "未完成" if item["has_targets"] else "未設定目標"),
                           "reasons": item["reasons"]})
    return result


EXPORT_SCOPES = {"all": ("全年級", "grade"), "by_class": ("依班級", "class")}


# 科務會議匯出 Excel 的檔名
# 功能 F-25｜共用程式
def export_filename(scope):
    return f"{EXPORT_SCOPES[scope][0]}達成率與預警.xlsx" if scope in EXPORT_SCOPES else "達成率與預警.xlsx"


def _sheet_name(name, used):
    """Excel 工作表名稱不能超過 31 字、不能含 []:*?/\，也不能重複。"""
    clean = "".join("_" if ch in "[]:*?/\\" else ch for ch in str(name))[:31] or "未分班"
    base, number = clean, 2
    while clean in used or clean == "彙總":
        clean = f"{base[:28]}_{number}"
        number += 1
    used.add(clean)
    return clean


# 讀寫的資料表：招生規則版本、缺曠學期合計、證照成果、課程規劃版本、課程與成績紀錄、備審審查紀錄、原始文件、學生基本資料……
# 功能 F-25｜共用程式
def export_xlsx(viewer, group_by="class", grade=None, class_name="", cohort=None, scope=None):
    """Excel 與畫面同一份 `build` 結果；科助沒有名單工作表。

    scope="all"：全年級，不吃篩選，按年級彙總，名單一張含全部學生。
    scope="by_class"：依班級，不吃篩選，按班級彙總，每個班一張名單工作表。
    """
    if scope in EXPORT_SCOPES:
        group_by, grade, class_name, cohort = EXPORT_SCOPES[scope][1], None, "", None
    data = build(viewer, group_by, grade, class_name, cohort)
    chief = data["include_absence"]
    bold = Font(bold=True)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "彙總"
    header = [GROUP_BY[data["group_by"]], "學生數", "畢業門檻已達成", "畢業門檻達成率(%)", "已有證照", "證照取得率(%)",
              "有目標校系", "備審導師已確認", "備審完成率(%)", "預警人數", "預警比率(%)"]
    sheet.append(header)
    for row in [*data["rows"], data["total"]]:
        sheet.append([sheet_safe.safe_cell(row["label"]), row["students"], row["grad_met"], row["grad_rate"], row["cert_have"], row["cert_rate"],
                      row["review_base"], row["review_done"], row["review_rate"], row["alerts"], row["alert_rate"]])
    for cell in sheet[1]:
        cell.font = bold
    sheet.freeze_panes = "B2"
    sheet.column_dimensions["A"].width = 18
    dist = book.create_sheet("二技目標分布")
    dist.append(["目標校系", "學生數"])
    for row in data["targets"]:
        dist.append([sheet_safe.safe_cell(row["name"]), row["students"]])
    for cell in dist[1]:
        cell.font = bold
    dist.column_dimensions["A"].width = 36
    if chief:
        roster = book.create_sheet("名單")
        roster.append(["學號", "姓名", "班級", "年級", "畢業門檻", "已確認證照數", "目標校系", "備審", "預警原因"])
        for member in members(viewer, "students", group_by=data["group_by"], grade=grade, class_name=class_name, cohort=cohort):
            roster.append(sheet_safe.safe_row([member["student_no"], member["name"], member["class_name"], member["grade_label"],
                           member["grad_label"], member["certs"], member["targets"], member["review"],
                           "、".join(member["reasons"])]))
        for cell in roster[1]:
            cell.font = bold
        roster.freeze_panes = "C2"
        roster.auto_filter.ref = f"A1:I{max(roster.max_row, 2)}"
    if chief and scope == "by_class":
        used = set(book.sheetnames)
        per_class = {}
        for member in members(viewer, "students", group_by="class"):
            per_class.setdefault(member["class_name"], []).append(member)
        for name, people in sorted(per_class.items()):
            sheet_c = book.create_sheet(_sheet_name(name, used))
            sheet_c.append(["學號", "姓名", "年級", "畢業門檻", "已確認證照數", "目標校系", "備審", "預警原因"])
            for member in people:
                sheet_c.append(sheet_safe.safe_row([member["student_no"], member["name"], member["grade_label"], member["grad_label"],
                                member["certs"], member["targets"], member["review"], "、".join(member["reasons"])]))
            for cell in sheet_c[1]:
                cell.font = bold
            sheet_c.freeze_panes = "C2"
    notes = book.create_sheet("口徑說明")
    notes.append(["口徑說明"])
    notes["A1"].font = bold
    scope_text = f"　匯出範圍：{EXPORT_SCOPES[scope][0]}" if scope in EXPORT_SCOPES else ""
    notes.append([f"匯出日期：{date.today().isoformat()}　分組：{GROUP_BY[data['group_by']]}{scope_text}"])
    if not chief:
        notes.append(["本檔不含缺曠，也沒有學生名單（主任關閉了你的「查看全年級學生」權限）。"])
    for line in RULES:
        notes.append([line])
    # 每欄意思（2026-12-01；和系統「Excel 欄位說明」頁同一份文字）
    from app.services import excel_guide
    notes.append([])
    notes.append(["欄位說明"])
    notes.cell(row=notes.max_row, column=1).font = bold
    for name, meaning in excel_guide.column_lines(excel_guide.MEETING):
        if name.startswith("【學生名單") and not chief:
            break
        notes.append([f"{name}　{meaning}"])
    notes.column_dimensions["A"].width = 100
    stream = BytesIO()
    book.save(stream)
    stream.seek(0)
    return stream
