"""全站目前用哪一個學年度的招生簡章（2026-12-17 使用者：管理員要能切換年度，也能自己輸入新的年度）。

- 設定存在 system_settings（鍵 admission_year:active）；沒有設定過就照原本的規則：同一個志願用最新一年。
- 設定了某一年，校系、配分、截圖、備審提醒、加分表都用那一年；那一年還沒有的資料，用比它舊、最接近的一年，不會拿更新的。
- 各年度的資料都留著，切換只是換要用哪一年，不會刪除。
- 切換時，學生選過的校系會跟著換成同校同系那一年的版本；那一年沒有招生的系，維持原本那一筆並標成舊學年度。
- 統測與各管道的報名日期不跟著切換：日期一定要看今年實際的，換成去年的會讓學生錯過報名。
"""
import re
from pathlib import Path

from flask import g, has_app_context, has_request_context
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import AdmissionProgram, AuditLog, SystemSetting

ACTIVE, ADDED = "admission_year:active", "admission_year:added"
CONTENT = Path(__file__).resolve().parents[1] / "content"
LOWEST, HIGHEST = 110, 150          # 民國學年度；擋掉打成西元或少打一位


class YearProblem(ValueError):
    """填的學年度不能用；訊息直接給管理員看。"""


def parse(text):
    text = (text or "").strip()
    if not re.fullmatch(r"\d{3}", text) or not LOWEST <= int(text) <= HIGHEST:
        raise YearProblem(f"學年度請填 {LOWEST}～{HIGHEST} 的民國年，例如 117。")
    return int(text)


def _value(key):
    if not has_app_context():
        return ""
    try:
        with db.session.no_autoflush:
            row = SystemSetting.query.filter_by(key=key).first()
        return row.value if row else ""
    except SQLAlchemyError:          # 舊資料庫還沒有這張表
        return ""


def _store(key, value, actor):
    actor_id = actor.id if actor else None
    row = SystemSetting.query.filter_by(key=key).first()
    if row is None:
        row = SystemSetting(key=key, value=value)
        db.session.add(row)
    row.value, row.updated_by_id = value, actor_id
    if has_request_context():
        g.pop("admission_year", None)


# 很多功能都會用到，改這裡會影響全站
def active():
    """管理員設定的學年度；沒有設定過回傳 None。同一個網頁請求只查一次。"""
    if has_request_context() and "admission_year" in g:
        return g.admission_year
    value = _value(ACTIVE)
    year = int(value) if value.isdigit() else None
    if has_request_context():
        g.admission_year = year
    return year


def pick(years, year=None):
    """從有資料的年度裡挑要用的那一年：一樣的 → 比較舊、最接近的 → 都比較新時取最舊的。"""
    year = active() if year is None else year
    years = sorted(years)
    if not years:
        return None
    if year is None:
        return years[-1]
    return max((y for y in years if y <= year), default=years[0])


def is_skill(program):
    return (program.program_code or "").isdigit()       # 6 位數志願代碼＝二技技優甄審


def for_year(programs, year):
    """已公布校系裡，這一學年度要給學生看的。技優甄審每年重編代碼，所以整批用同一年；其他管道用代碼對應。"""
    usable = [p for p in programs if p.admission_year <= year]
    skill_year = max((p.admission_year for p in usable if is_skill(p)), default=None)
    newest = {}
    for program in sorted(usable, key=lambda p: -p.admission_year):
        if not is_skill(program) or program.admission_year == skill_year:
            newest.setdefault(program.program_code, program)
    return list(newest.values())


# ---------- 年度清單 ----------

def _added():
    return {int(part) for part in _value(ADDED).split(",") if part.isdigit()}


def entry_year():
    """照今天的日期，這一屆專五要報名的學年度（8 月起是「今年民國年＋1」）。"""
    from datetime import datetime
    from app.services.journey_service import academic_year_of
    from app.services.teacher_scope import TAIPEI
    return academic_year_of(datetime.now(TAIPEI).date()) + 1


def extra_years():
    """管理員指定或自己加的學年度：更新資料的年度選單也要列得出來。"""
    return _added() | ({active()} if active() else set())


def bundled_file(year):
    path = CONTENT / f"admission_skill_{year}.csv"
    return path if path.is_file() else None


def overview():
    """管理員看的年度清單，新的在前：每一年有多少已公布、待核准的校系。"""
    counts = {}
    for code, year, status, total in db.session.query(
            AdmissionProgram.program_code, AdmissionProgram.admission_year, AdmissionProgram.status,
            func.count(AdmissionProgram.id)).group_by(
            AdmissionProgram.program_code, AdmissionProgram.admission_year, AdmissionProgram.status):
        row = counts.setdefault(year, {"skill": 0, "other": 0, "candidate": 0})
        if status == "candidate":
            row["candidate"] += total
        elif status == "published":
            row["skill" if (code or "").isdigit() else "other"] += total
    now = active()
    years = set(counts) | _added() | ({now} if now else set())
    return [{"year": year, "active": year == now, **counts.get(year, {"skill": 0, "other": 0, "candidate": 0})}
            for year in sorted(years, reverse=True)]


def add(year, actor):
    """把新的學年度加進清單（先準備資料，還不切換）。回傳是不是新加的。"""
    if any(row["year"] == year for row in overview()):
        return False
    _store(ADDED, ",".join(map(str, sorted(_added() | {year}))), actor)
    db.session.add(AuditLog(user_id=actor.id, action="admission_year.add", target_type="system_setting",
                            detail_json={"year": year}))
    return True


# ---------- 切換 ----------

def _name(program):
    from app.services.school_directory import canonical_name
    # 「（臺北）」和「（臺北校區）」是同一個；校區名稱要留著，同一個系在林口和嘉義是兩個志願
    department = re.sub(r"校區|分部|[（()）\s]", "", program.department_name or "").replace("臺", "台")
    return canonical_name(program.school_name).replace("臺", "台"), department


def counterparts(year):
    """{其他年度的校系編號: 這一年同校同系的校系}；對不到的不列。"""
    from app.services.admission_service import replaced_by
    published = AdmissionProgram.query.filter_by(status="published").all()
    current = for_year(published, year)
    by_code = {p.program_code: p for p in current}
    by_name = {}
    for program in current:
        by_name.setdefault((is_skill(program), program.admission_category, *_name(program)), program)
    current_ids = {p.id for p in current}
    renamed = {code: p for p in current for code in replaced_by(p)}      # 這一年的系 → 隔年改成的新代碼
    found = {}
    for program in AdmissionProgram.query.all():
        if program.id in current_ids:
            continue
        match = by_name.get((is_skill(program), program.admission_category, *_name(program)))
        if match is None and not is_skill(program):
            match = by_code.get(program.program_code)
        if match is None and is_skill(program):
            match = renamed.get(program.program_code) if program.admission_year > year else next(
                (by_code[code] for code in replaced_by(program) if code in by_code), None)
        if match is not None:
            found[program.id] = match
    return found


def _move_students(year):
    """學生選的校系與跟著它走的資料（志願、線上表件、送審、自傳與留言）換到這一年的同一個系。"""
    from app.models import (AutobiographyComment, AutobiographyGoogleDoc, AutobiographySuggestion, LearningProfileOutput,
                            PackageReview, StudentSchoolForm, StudentTarget)
    matches = counterparts(year)
    if not matches:
        return 0
    moved = 0
    unique = {StudentTarget: ("student_id",), StudentSchoolForm: ("student_id", "form_key"),
              AutobiographyGoogleDoc: ("student_id",)}
    blocked = set()                  # 兩年的同一個系都選過：各自留著，不合併
    for model in (StudentTarget, StudentSchoolForm, PackageReview, AutobiographyComment, AutobiographySuggestion,
                  AutobiographyGoogleDoc):
        column = "rule_version_id" if hasattr(model, "rule_version_id") else "program_id"
        keys = unique.get(model)
        taken = {(getattr(row, column), *(getattr(row, k) for k in keys)) for row in model.query.all()} if keys else set()
        for row in model.query.filter(getattr(model, column).in_(matches)).all():
            new_id = matches[getattr(row, column)].id
            if (row.student_id, getattr(row, column)) in blocked:
                continue
            if keys and (new_id, *(getattr(row, k) for k in keys)) in taken:
                blocked.add((row.student_id, getattr(row, column)))
                continue
            setattr(row, column, new_id)
            moved += model is StudentTarget
    for output in LearningProfileOutput.query.all():
        content = output.content_json
        old = content.get("program_id") if isinstance(content, dict) else None
        if old in matches and (output.student_id, old) not in blocked:
            output.content_json = {**content, "program_id": matches[old].id}
    return moved


def switch(year, actor):
    """全站改用這一學年度；呼叫端負責存檔。回傳 {"imported", "moved", "kept"}。"""
    from app.models import StudentTarget
    from app.services.admission_service import import_seed_programs, refresh_seed_details
    path = bundled_file(year)
    imported = import_seed_programs(path) if path else 0
    if path:
        refresh_seed_details(path)          # 早就在資料庫裡的校系只補空白的說明與重點，不覆蓋管理員改過的
    if not any(p.admission_year <= year for p in AdmissionProgram.query.filter_by(status="published")):
        raise YearProblem(f"{year} 學年度和更早的年度都還沒有已公布的校系，切換後學生會沒有校系可以選。")
    _store(ACTIVE, str(year), actor)
    moved = _move_students(year)
    db.session.flush()
    shown = {p.id for p in for_year(AdmissionProgram.query.filter_by(status="published").all(), year)}
    kept = sum(1 for (program_id,) in db.session.query(StudentTarget.rule_version_id) if program_id not in shown)
    if actor:
        db.session.add(AuditLog(user_id=actor.id, action="admission_year.switch", target_type="system_setting",
                                detail_json={"year": year, "imported": imported, "moved": moved, "kept": kept}))
    return {"imported": imported, "moved": moved, "kept": kept}
