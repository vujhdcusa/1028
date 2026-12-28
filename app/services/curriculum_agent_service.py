"""修業科目表代理（2026-11-09）。

流程：抓資管科「修業科目表」頁面 → 找出各入學年度 PDF → 下載 → 程式解析（curriculum_parser）→ 檢查數字
→ 存成候選版本（或「檢查不通過」）→ 管理員確認才生效（專題規則：AI 不得自行發布規則）。

- 不用 OCR、不讓 AI 讀數字；差異摘要也由程式產生。
- 同一個檔案（雜湊相同）再抓一次不會產生新版本。
- 確認後，畢業門檻（graduation_check_service）改用這一版的科目與總學分；沒確認的年度沿用 CSV。
"""
import hashlib
import json
import re
from datetime import datetime, timezone

from flask import current_app, has_app_context
from sqlalchemy import inspect

from app.extensions import db
from app.models import CurriculumCourse, CurriculumVersion
from app.services import audit_service, read_once, upkeep_values
from app.services import curriculum_parser as parser

INDEX_URL = upkeep_values.URLS["curriculum-index"][2]  # 預設；管理員可在「規則與年度資料」頁換
MIN_YEAR = 109  # 目前在學的五專生最早是 109 學年度入學（含延畢）


# 課程規劃（課綱）發布時資料不對的錯誤
class CurriculumError(Exception):
    pass


def _now():
    return datetime.now(timezone.utc)


def _sha256(content):
    return hashlib.sha256(content).hexdigest()


def _fetch():
    configured = current_app.config.get("CURRICULUM_FETCH") if has_app_context() else None
    if configured:
        return configured
    from app.services.admission_agent_service import fetch_url
    return fetch_url


def _csv_courses(year):
    """人工核對過的 CSV（app/content/curriculum_groups.csv）裡該年度的科目，比對差異用。"""
    from app.services.eligibility_service import CURRICULUM_FILE
    import csv
    with open(CURRICULUM_FILE, encoding="utf-8-sig", newline="") as handle:
        return [{"category": row["科目類別"], "name": row["科目名稱"], "credits": None}
                for row in csv.DictReader(handle) if row["入學年度"] == str(year)]


def _baseline(year):
    """比對對象：同年度（已確認版本 → 人工核對 CSV），沒有就往前找最近的年度。回傳 (科目清單, 說明)。"""
    for candidate_year in range(year, year - 6, -1):
        same = candidate_year == year
        published = CurriculumVersion.query.filter_by(admission_year=candidate_year, status="published").first()
        if published:
            return ([_course_dict(course) for course in published.courses],
                    "目前確認的版本" if same else f"{candidate_year} 學年度確認版")
        rows = _csv_courses(candidate_year)
        if rows:
            return rows, "人工核對的科目表（CSV）" if same else f"{candidate_year} 學年度科目表（人工核對）"
    return None, ""


def _course_dict(course):
    return {"category": course.category, "name": course.name, "credits": course.credits}


def _diff(baseline, courses):
    diff = parser.diff_courses(baseline, courses)
    # CSV 沒有學分欄，不比學分
    diff["changed"] = [item for item in diff["changed"] if item["before"] is not None]
    return {key: [{"category": item["category"], "name": item["name"],
                   **({"before": item["before"], "after": item["after"]} if key == "changed" else {})}
                  for item in value] for key, value in diff.items()}


def _save_version(year, url, content, result, checks, origin=""):
    totals = result.get("totals") or {}
    baseline, label = _baseline(year)
    if baseline is None:
        diff, summary = None, "沒有可比對的舊版本（第一次匯入這個年度）。"
    else:
        diff = _diff(baseline, result["courses"])
        summary = parser.summarize_diff(diff, label)
    summary = f"{origin}{summary}"
    ok = all(check["ok"] for check in checks)
    version = CurriculumVersion(
        admission_year=year, status="candidate" if ok else "check_failed", source_url=url,
        file_sha256=_sha256(content), total_credits=totals.get("total"),
        required_credits=totals.get("required"), elective_credits=totals.get("elective"),
        checks_json=checks, diff_json=diff, notes_json=result.get("notes") or [], summary=summary)
    for order, course in enumerate(result["courses"]):
        version.courses.append(CurriculumCourse(
            category=course["category"], name=course["name"][:100], english_name=(course["english"] or "")[:200],
            credits=course["credits"], hours=course["hours"], note=(course["note"] or "")[:100] or None,
            sort_order=order, term_credits_json=course.get("term_credits") or None))
    db.session.add(version)
    return version


# 讀寫的資料表：操作稽核紀錄、課程規劃科目、課程規劃版本
# 功能 A-09｜共用程式
def check_updates(requester, fetch=None, years=None):
    """抓網頁、逐年下載解析。回傳 {created, unchanged, failed, errors}（年度清單）。只 flush＋提交一次。"""
    fetch = fetch or _fetch()
    index_url = upkeep_values.url("curriculum-index")
    page, _ = fetch(index_url)
    links = parser.parse_index(page.decode("utf-8", errors="replace"), index_url)
    wanted = sorted(year for year in links if (years is None and year >= MIN_YEAR) or (years and year in years))
    outcome = {"created": [], "unchanged": [], "failed": [], "errors": []}
    for year in wanted:
        url = links[year]
        try:
            content, _ = fetch(url)
        except Exception as exc:  # 單一年度下載失敗不影響其他年度
            outcome["errors"].append({"year": year, "error": str(exc)[:200]})
            continue
        if CurriculumVersion.query.filter_by(admission_year=year, file_sha256=_sha256(content)).first():
            outcome["unchanged"].append(year)
            continue
        try:
            result = parser.parse_pdf(content)
        except Exception as exc:
            outcome["errors"].append({"year": year, "error": f"PDF 讀不出文字：{str(exc)[:150]}"})
            continue
        checks = parser.run_checks(result)
        version = _save_version(year, url, content, result, checks)
        outcome["created" if version.status == "candidate" else "failed"].append(year)
    audit_service.record(requester, "curriculum.check", "curriculum_version", None, detail=outcome)
    db.session.commit()
    return outcome


# 網站抓不到時的備用路一：管理員自己上傳 PDF
# 讀寫的資料表：操作稽核紀錄、課程規劃科目、課程規劃版本
# 功能 A-09｜共用程式
def import_pdf(year, filename, content, actor):
    """和從網站抓的走同一套讀取與檢查；存成待確認，不直接生效。"""
    if CurriculumVersion.query.filter(CurriculumVersion.admission_year == year, CurriculumVersion.file_sha256 == _sha256(content),
                                      CurriculumVersion.status != "rejected").first():
        raise CurriculumError(f"{year} 學年度已經有這一份，不用再上傳。")
    try:
        pages, positions = parser.page_layout(content)
    except Exception:
        raise CurriculumError("這個 PDF 打不開，可能壞掉或有密碼，請重新下載一次。") from None
    if sum(len(page.strip()) for page in pages) < 200:
        raise CurriculumError("這個 PDF 讀不到文字，可能是掃描的圖片。請用科網下載的電子檔，或用「手動修改」。")
    text = "".join("".join(pages).split())
    if "學分" not in text or "修業科目" not in text:
        raise CurriculumError("這看起來不是修業科目表（找不到「修業科目」「學分」的字），請換一個檔案。")
    printed = {int(found) for found in re.findall(r"大學(1\d\d)學年度", text)}
    if printed and year not in printed:
        raise CurriculumError(f"PDF 上寫的是 {'、'.join(map(str, sorted(printed)))} 學年度入學，和你選的 {year} 不一樣。")
    result = parser.parse_text(pages, positions)
    version = _save_version(year, f"upload://{filename}"[:500], content, result, parser.run_checks(result),
                            origin=f"人工上傳「{filename[:80]}」。" + ("" if printed else "PDF 上找不到入學年度，請自己核對。"))
    db.session.flush()
    audit_service.record(actor, "curriculum.upload", "curriculum_version", version.id,
                         detail={"admission_year": year, "status": version.status})
    return version


# 備用路二：管理員手動新增、修改、刪除科目和學分
# 讀寫的資料表：操作稽核紀錄、課程規劃科目、課程規劃版本
# 功能 A-09｜共用程式
def save_edited(base, year, totals, courses, actor):
    """從 base 這一版改出新的一版（待確認）；base 本身不動。學分檢查和讀 PDF 用同一套。
    各學期學分畫面上不能改：類別、名稱、學分都沒動的科目沿用 base 的，其餘（新增或改過學分的）留空。"""
    terms = {(course.category, course.name, course.credits): course.term_credits_json for course in base.courses}
    courses = [{**course, "term_credits": terms.get((course["category"], course["name"], course["credits"]))}
               for course in courses]
    sections = [{"category": category, "subtotal": None, "first": ""} for category in dict.fromkeys(
        course["category"] for course in courses if course["category"] in parser.REQUIRED_CATEGORIES)]
    result = {"courses": courses, "sections": sections, "totals": totals, "notes": base.notes_json or []}
    fields = ("category", "name", "credits", "hours", "note")
    before = [[course.category, course.name, course.credits, course.hours, course.note or ""] for course in base.courses]
    after = [[course[field] for field in fields] for course in courses]
    same_totals = (totals["total"], totals["required"], totals["elective"]) == (
        base.total_credits, base.required_credits, base.elective_credits)
    if before == after and same_totals and year == base.admission_year:
        raise CurriculumError("內容和原本一樣，沒有東西要存。")
    content = json.dumps([year, totals, after], ensure_ascii=False).encode("utf-8")
    version = _save_version(year, base.source_url, content, result, parser.run_checks(result),
                            origin=f"手動修改，從 {base.admission_year} 學年度（編號 {base.id}）改來。")
    db.session.flush()
    audit_service.record(actor, "curriculum.edit", "curriculum_version", version.id,
                         detail={"admission_year": year, "from_version": base.id, "status": version.status})
    return version


# 管理員核准發布新版課程規劃（舊版自動退役）
# 讀寫的資料表：操作稽核紀錄、課程規劃版本
def publish(version, admin):
    if version.status not in ("candidate", "check_failed"):  # 12-02 深度測試：已確認／不採用的再按，說已處理過
        raise CurriculumError("這一版已經處理過。")
    if version.status != "candidate" or not version.checks_ok:
        raise CurriculumError("只有檢查全部通過的候選版本可以確認。")
    for old in CurriculumVersion.query.filter_by(admission_year=version.admission_year, status="published"):
        old.status = "superseded"
    version.status = "published"
    version.reviewed_by_id = admin.id
    version.reviewed_at = _now()
    audit_service.record(admin, "curriculum.publish", "curriculum_version", version.id,
                         detail={"admission_year": version.admission_year})


# 管理員退回課程規劃候選版本
# 讀寫的資料表：操作稽核紀錄
def reject(version, admin):
    if version.status not in ("candidate", "check_failed"):
        raise CurriculumError("這一版已經處理過。")
    version.status = "rejected"
    version.reviewed_by_id = admin.id
    version.reviewed_at = _now()
    audit_service.record(admin, "curriculum.reject", "curriculum_version", version.id,
                         detail={"admission_year": version.admission_year})


def _table_ready():
    try:
        # 用目前交易的連線檢查；另開連線在 SQLite 記憶體資料庫會把還沒提交的資料退回
        return has_app_context() and inspect(db.session.connection()).has_table("curriculum_versions")
    except Exception:
        return False


# 讀寫的資料表：課程規劃版本
# 很多功能都會用到（共 28 個功能），改這裡會影響全站，改之前先跑完整測試
def published_versions():
    """{入學年度: CurriculumVersion}；沒有 app context 或資料表時回傳空的（沿用 CSV）。"""
    return read_once.get("published_versions", _read_published_versions)


def _read_published_versions():
    if not _table_ready():
        return {}
    return {version.admission_year: version
            for version in CurriculumVersion.query.filter_by(status="published").all()}


# 某入學年度的畢業學分規定
# 讀寫的資料表：課程規劃版本
# 功能 C-06、C-11、C-15、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-22、T-02｜共用程式
# 功能 T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-23｜共用程式
def credit_rule(year):
    version = published_versions().get(year)
    if version is None or version.total_credits is None:
        return None
    return {"total": version.total_credits, "required": version.required_credits,
            "elective": version.elective_credits,
            "source": f"{year} 學年度入學五專修業科目表（管理員確認版）", "source_url": version.source_url if version.source_url.startswith("http") else None}


# 還有幾份課程規劃等待管理員審核
# 讀寫的資料表：課程規劃版本
# 功能 A-36｜共用程式
def pending_count():
    if not _table_ready():
        return 0
    return CurriculumVersion.query.filter(CurriculumVersion.status.in_(("candidate", "check_failed"))).count()
