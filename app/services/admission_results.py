"""放榜結果與畢業去向（2026-12-27 使用者）：學生回報、導師與科主任核對並可改、全班與全科統計。"""
from collections import Counter
from datetime import date, datetime

from app.extensions import db
from app.models import StudentAdmissionResult as Result
from app.models import StudentOutcome, StudentProfile, StudentTarget, User
from app.services import admission_channel_agents, admission_forms_agent, admission_schedule, target_preferences
from app.services.journey_service import academic_year_of
from app.services.transfer_exam import is_transfer

SOURCE_OF = {"student": "student", "teacher": "teacher", "staff": "staff"}
MAX_OTHER = 10          # 不在系統裡的學校，一位學生最多自己加幾所
MAX_RANK = 99          # 備取名次上限：系統沒有各校的備取名額（榜單才有），先擋掉明顯亂填的


def channel_label(row):
    """這一筆是哪個招生管道。"""
    if row.program is None:
        return row.channel or "其他管道"
    return admission_channel_agents.CHANNELS[admission_forms_agent.channel_of(row.program)]["label"]


def window(program, now=None):
    """這個校系什麼時候可以回報、最晚什麼時候要回報。日期用招生時程（Agent 抓官方日程、管理員核准後的那一份）。

    state：before 還沒放榜（學生不能填）／open 可以回報／late 過了報到截止（沒回報就算逾期）。
    沒有共用日程的管道（各校自己招生、不在系統裡的學校）沒有日期，隨時可以回報。
    """
    line = admission_schedule.timeline(program, now=now) if program is not None else None
    if not line:
        return {"state": "open", "opens": None, "due": None}

    def find(*words):
        return next((event for event in line["events"] if any(word in event["name"] for word in words)), None)

    first, last = find("正、備取名單", "放榜"), find("報到截止")
    opens = first["start"] if first else None
    due = (last["end"] or last["start"]) if last else None
    now = now or datetime.now()
    state = "before" if opens and now < opens else "late" if due and now > due else "open"
    return {"state": state, "opens": opens, "due": due}


def page(student, now=None):
    """一位學生的放榜結果頁要用的資料：志願序裡的學校在前，自己加的學校在後。"""
    saved = Result.query.filter_by(student_id=student.id).order_by(Result.id).all()
    by_program = {row.rule_version_id: row for row in saved if row.rule_version_id}
    rows, seen = [], set()
    # 二技志願序在前；插大（轉學考）選的學校接在後面（12-27：選插大的學生不用自己一所一所打）
    transfer_ids = {program.id for program in target_preferences.published_programs() if is_transfer(program)}
    transfer = [target for target in target_preferences.rows(student)
                if not target.is_favorite and target.rule_version_id in transfer_ids]
    for target in target_preferences.current(student) + transfer:
        seen.add(target.rule_version_id)
        rows.append({"key": f"p{target.rule_version_id}", "school": target.program.school_name,
                     "department": target.program.department_name, "saved": by_program.get(target.rule_version_id),
                     "window": window(target.program, now)})
    # 12-28 大測試 T-21：舊學年度的目標不列在這裡，畫面要說清楚，不然和學生名單的「送審校系」看起來對不上
    old_targets = sum(1 for target in target_preferences.rows(student)
                      if not target.is_favorite and target.rule_version_id not in seen)
    for row in saved:                       # 已經不在志願序、或不在系統裡的學校：有回報過就留著
        if row.rule_version_id in seen:
            continue
        rows.append({"key": f"r{row.id}", "school": row.school, "department": row.department, "saved": row, "extra": True})
    for row in rows:
        row["channel"] = channel_label(row["saved"]) if row["saved"] else ""
        row.setdefault("window", {"state": "open", "opens": None, "due": None})
        row["overdue"] = row["window"]["state"] == "late" and row["saved"] is None
        row["clash"] = _same_rank(row["saved"])
    done = [row["saved"] for row in rows if row["saved"]]
    return {"rows": rows, "old_targets": old_targets, "reported": len(done), "got_in": sum(1 for row in done if row.got_in),
            "enrolled": next((row for row in done if row.enrolled), None),
            "outcome": StudentOutcome.query.filter_by(student_id=student.id).first(),
            "locked": any(row.source != "student" for row in done),
            # 每一所都有結果了、一所都沒錄取，也沒有還在等的備取：要告訴學生還有哪些路，老師的名單也會列出來
            "no_offer": bool(done) and len(done) == len(rows) and not any(row.got_in or row.result == "waitlist" for row in done),
            "schools": school_names(),
            "overdue": sum(1 for row in rows if row["overdue"])}


def _same_rank(row):
    """同一個系、同一個備取名次，有沒有別的學生也這樣填（一個名次只會有一個人，重複表示有人填錯）。回傳人數。"""
    if row is None or row.result != "waitlist" or not row.waitlist_rank:
        return 0
    query = Result.query.filter(Result.student_id != row.student_id, Result.result == "waitlist",
                                Result.waitlist_rank == row.waitlist_rank)
    if row.rule_version_id:
        return query.filter(Result.rule_version_id == row.rule_version_id).count()
    return query.filter(Result.rule_version_id.is_(None), Result.school_name == row.school_name,
                        Result.department_name == row.department_name).count()


def school_names():
    """系統裡有的學校名稱，給「自己加學校」選，免得同一所學校打成好幾種寫法、統計散掉。"""
    return sorted({program.school_name for program in target_preferences.published_programs()})


def _rank(text, by_student=True):
    text = (text or "").strip()
    if not text:
        return None
    if not text.isdigit() or not 1 <= int(text) <= MAX_RANK:
        if not by_student:
            # 12-28 大測試 T-15：導師、科主任自己在填，不要叫他「找導師幫你填」
            raise ValueError(f"備取名次請填 1 到 {MAX_RANK} 的數字。")
        raise ValueError(f"備取名次請填 1 到 {MAX_RANK} 的數字；真的超過請找導師幫你填。")
    return int(text)


def save(student, form, actor):
    """存一位學生的放榜結果。回傳錯誤訊息；成功回 None（還沒 commit）。

    學生只能改「學生自己回報」的那幾筆；導師或科主任改過的（已核對）學生不能再動，要改請找導師。
    """
    source = SOURCE_OF[actor.role]
    by_student = source == "student"
    view = page(student)
    going = form.get("enrolled", "")
    changes, picked_go = [], None
    try:
        for row in view["rows"]:
            key, saved = row["key"], row["saved"]
            if by_student and saved is not None and saved.source != "student":
                if saved.enrolled:
                    picked_go = saved            # 已核對的報到學校，學生改不了
                continue
            value = form.get(f"result_{key}", "")
            if value and value not in Result.RESULTS:
                return "請從選項裡選結果。"
            if by_student and value and row["window"]["state"] == "before":
                return f"{row['school']}還沒放榜，放榜後才能回報。"
            rank = _rank(form.get(f"rank_{key}"), by_student) if value == "waitlist" else None
            promoted = value == "waitlist" and form.get(f"promoted_{key}") == "1"
            changes.append((row, value, rank, promoted))
        new_school = (form.get("new_school") or "").strip()
        new = None
        if new_school:
            new_result = form.get("new_result", "")
            if new_result not in Result.RESULTS:
                return "自己加的學校也要選結果。"
            if sum(1 for row in view["rows"] if row.get("extra")) >= MAX_OTHER:
                return f"自己加的學校最多 {MAX_OTHER} 所。"
            new = Result(student_id=student.id, school_name=new_school[:80],
                         department_name=(form.get("new_department") or "").strip()[:80] or None,
                         channel=(form.get("new_channel") or "").strip()[:40] or None, result=new_result,
                         waitlist_rank=_rank(form.get("new_rank"), by_student) if new_result == "waitlist" else None,
                         promoted=new_result == "waitlist" and form.get("new_promoted") == "1",
                         source=source, updated_by=actor.id)
    except ValueError as error:
        return str(error)
    kind = form.get("outcome_kind", "")
    if kind and kind not in StudentOutcome.KINDS:
        return "請從選項裡選畢業後的去向。"

    def got_in(value, promoted):
        return value == "admitted" or (value == "waitlist" and promoted)

    if picked_go is None and going:
        match = next((item for item in changes if item[0]["key"] == going), None)
        if going == "new" and new is not None:
            if not new.got_in:
                return "「去這一所報到」只能選正取、或備取已遞補的學校。"
        elif match is None or not got_in(match[1], match[3]):
            return "「去這一所報到」只能選正取、或備取已遞補的學校。"
    for row, value, rank, promoted in changes:
        saved = row["saved"]
        if not value:                           # 改回「還沒放榜」就拿掉這筆
            if saved is not None:
                db.session.delete(saved)
            continue
        if saved is None:
            saved = Result(student_id=student.id, rule_version_id=int(row["key"][1:]))
            db.session.add(saved)
        enrolled = picked_go is None and row["key"] == going
        changed = (saved.result, saved.waitlist_rank, bool(saved.promoted), bool(saved.enrolled)) != (value, rank, promoted, enrolled)
        saved.result, saved.waitlist_rank, saved.promoted, saved.enrolled = value, rank, promoted, enrolled
        if changed or not by_student:           # 導師、科主任按確定就算核對過
            saved.source, saved.updated_by = source, actor.id
    if new is not None:
        new.enrolled = picked_go is None and going == "new"
        db.session.add(new)
    outcome = view["outcome"]
    if not (by_student and outcome is not None and outcome.source != "student"):
        note = (form.get("outcome_note") or "").strip()[:120] or None
        if kind:
            if outcome is None:
                outcome = StudentOutcome(student_id=student.id, kind=kind)
                db.session.add(outcome)
            if (outcome.kind, outcome.note) != (kind, note) or not by_student:
                outcome.source, outcome.updated_by = source, actor.id
            outcome.kind, outcome.note = kind, note
        elif outcome is not None:
            db.session.delete(outcome)
    return None


def _graduating(profile, today=None):
    """是不是畢業班以上（專五、延畢、已畢業）：不升學的也要回報去向，不然升學率的分母會少算。"""
    if profile is None or profile.admission_year is None:
        return False
    return academic_year_of(today or date.today()) - profile.admission_year + 1 >= 5


def stats(students, now=None):
    """一群學生（一個班或一屆）的統計。畢業班每一位都要回報；其他年級只算有排志願序或已經回報過的。"""
    ids = [student.id for student in students]
    if not ids:
        return {"total": 0, "rows": [], "schools": [], "channels": [], "outcomes": [], "missing": [], "overdue": 0, "no_offer": [], "same_rank": []}
    results = Result.query.filter(Result.student_id.in_(ids)).all()
    outcomes = {row.student_id: row for row in StudentOutcome.query.filter(StudentOutcome.student_id.in_(ids))}
    active = target_preferences.current_program_ids()
    with_targets = {row.student_id for row in StudentTarget.query.filter(
        StudentTarget.student_id.in_(ids), StudentTarget.is_favorite.is_(False), StudentTarget.rule_version_id.in_(active))}
    by_student = {}
    for row in results:
        by_student.setdefault(row.student_id, []).append(row)
    # 逾期：志願序裡的學校過了報到截止，還沒有回報
    late_programs, overdue, waiting = {}, Counter(), Counter()
    for target in StudentTarget.query.filter(StudentTarget.student_id.in_(ids), StudentTarget.is_favorite.is_(False),
                                             StudentTarget.rule_version_id.in_(active)):
        if target.rule_version_id not in late_programs:
            late_programs[target.rule_version_id] = window(target.program, now)["state"] == "late"
        if any(row.rule_version_id == target.rule_version_id for row in by_student.get(target.student_id, [])):
            continue
        waiting[target.student_id] += 1            # 志願序裡還沒有結果的學校
        if late_programs[target.rule_version_id]:
            overdue[target.student_id] += 1
    profiles = {row.user_id: row for row in StudentProfile.query.filter(StudentProfile.user_id.in_(ids))}
    people = [student for student in students if student.id in with_targets or student.id in by_student
              or student.id in outcomes or _graduating(profiles.get(student.id))]
    rows, schools, channels = [], Counter(), Counter()
    for student in people:
        mine = by_student.get(student.id, [])
        go = next((row for row in mine if row.enrolled), None)
        profile = profiles.get(student.id)
        rows.append({"student": student, "student_no": profile.student_no if profile else "", "class_name": profile.class_name if profile else "",
                     "reported": len(mine), "got_in": sum(1 for row in mine if row.got_in), "enrolled": go,
                     "no_offer": bool(mine) and not waiting.get(student.id) and not any(row.got_in or row.result == "waitlist" for row in mine),
                     "outcome": outcomes.get(student.id), "overdue": overdue.get(student.id, 0), "checked": bool(mine) and all(row.source != "student" for row in mine)})
        for row in mine:
            if row.got_in:
                schools[(row.school, row.department)] += 1
        if go:
            channels[channel_label(go)] += 1
    # 同一個系、同一個備取名次有兩位以上：一定有人填錯，列給老師去問
    names = {student.id: student.display_name for student in people}
    ranks = {}
    for row in results:
        if row.result == "waitlist" and row.waitlist_rank and row.student_id in names:
            ranks.setdefault((row.school, row.department, row.waitlist_rank), []).append(row.student_id)
    same_rank = [{"school": key[0], "department": key[1], "rank": key[2], "students": [(sid, names[sid]) for sid in who]}
                 for key, who in sorted(ranks.items()) if len(who) > 1]
    enrolled = [row["enrolled"] for row in rows if row["enrolled"]]
    national = sum(1 for row in enrolled if row.school.startswith("國立"))
    go_by_school = Counter((row.school, row.department) for row in enrolled)
    return {
        "total": len(people), "reported": sum(1 for row in rows if row["reported"]),
        "got_in": sum(1 for row in rows if row["got_in"]), "enrolled": len(enrolled),
        "national": national, "private": len(enrolled) - national,
        "checked": sum(1 for row in rows if row["checked"]),
        "overdue": sum(1 for row in rows if row["overdue"]),
        "rows": sorted(rows, key=lambda row: (row["class_name"] or "", row["student_no"])),
        "schools": [{"school": key[0], "department": key[1], "got_in": count, "enrolled": go_by_school.get(key, 0)}
                    for key, count in sorted(schools.items(), key=lambda item: (-item[1], item[0]))],
        "channels": channels.most_common(),
        "outcomes": Counter(row.label for row in outcomes.values()).most_common(),
        "missing": [row for row in rows if not row["reported"] and not row["outcome"]],
        "no_offer": [row for row in rows if row["no_offer"]],
        "same_rank": same_rank,
    }


def cohorts(today=None):
    """有學生的入學年度（一屆一個），新的在前；第二個值是預設要看的那一屆（今年的專五）。"""
    years = sorted({year for (year,) in db.session.query(StudentProfile.admission_year).distinct() if year}, reverse=True)
    senior = academic_year_of(today or date.today()) - 4
    default = senior if senior in years else next((year for year in years if year < senior), years[0] if years else None)
    return years, default


def cohort_students(year):
    """某一屆的全部學生。畢業後帳號停用的也算：升學結果是歷年資料，不能因為停用就從統計消失。"""
    return (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
            .filter(User.role == "student", StudentProfile.admission_year == year).all())
