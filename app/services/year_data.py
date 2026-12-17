"""年度資料檢查（2026-12-17 使用者）：列出每年可能要換的資料現在是哪一年，過期或今年還沒核對就提醒管理員。

年度一律從實際在用的資料讀（資料檔的 school_year、資料庫、日期常數），不另外抄一份，換了資料這一頁就跟著變。
四種狀態：
- expired 過期或缺少：應該換新了，不能用按鈕消掉，要真的換資料。
- check   今年還沒核對：沒有年度可以比（例如證照門檻），每學年由管理員對照原文後按「核對過了」。
- soon    等新簡章：新學年開始了，但新簡章還沒到公布的時間。
- ok      目前可以用。
只檢查年度，不判斷內容對不對；也不連網路、不用 AI。
"""
import re
from datetime import date
from pathlib import Path

from sqlalchemy import func

from app.content import portfolio_tips
from app.extensions import db
from app.models import AdmissionProgram, AuditLog, School, SystemSetting
from app.services import admission_year, upkeep_files
from app.services.journey_service import academic_year_of

KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "content" / "knowledge"
PREFIX = "year_data:"          # system_settings 的鍵：year_data:<項目>，值是核對過的學年度
SKILL_DUE = 12                 # 技優與統測簡章：115、116 兩屆都在 11 月下旬公布，所以 12 月起還是舊的就算過期
OTHER_DUE = 6                  # 日間部申請、進修部、轉學考：沒有統一日期，先抓 6 月（估的，可以改）
STATES = (("expired", "要處理"), ("check", "今年還沒核對"), ("soon", "等新資料公布"), ("ok", "目前可以用"))

# 有年度的公告與簡章整理：(年度, 是不是招生年度)；其他文件每學年核對一次
DOC_YEARS = {
    "project-submission-114": (114, False), "transfer-department-1142": (114, False),
    "tcte-2y-116": (116, True), "technical-bonus-116": (116, True), "technical-bonus-115": (115, True), "two-year-admission-116": (116, True),
}


def _month_order(month):
    """學年度裡的第幾個月：8 月是 0、12 月是 4、隔年 6 月是 10。"""
    return (month - 8) % 12


def _by_year(have, expected, due, today):
    if have is not None and have >= expected:
        return "ok"
    # 落後一年以上（或根本沒有），不用等公布月份
    if have is None or have < expected - 1 or _month_order(today.month) >= _month_order(due):
        return "expired"
    return "soon"


def _year_item(key, name, have, expected, due, today, **info):
    state = _by_year(have, expected, due, today)
    return {"key": key, "name": name, "state": state, "confirm": False,
            "have": f"{have} 學年度" if have else "沒有資料", "expected": f"{expected} 學年度",
            **info}


def _confirmed():
    return {row.key[len(PREFIX):]: row for row in
            SystemSetting.query.filter(SystemSetting.key.like(PREFIX + "%"))}


def _check_item(key, name, have, confirmed, year, **info):
    row = confirmed.get(key)
    done = row is not None and row.value == str(year)
    return {"key": key, "name": name, "state": "ok" if done else "check", "confirm": True,
            "checked_at": row.updated_at if done else None,
            "have": have, "expected": f"{year} 學年度核對一次", **info}


def _documents(today, year, confirmed):
    bonus_year = upkeep_files.data_year(upkeep_files.text("data", "technical-bonus"))
    for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        if path.stem.startswith("technical-bonus-") and path.stem != f"technical-bonus-{bonus_year}" \
                and (KNOWLEDGE_DIR / f"technical-bonus-{bonus_year}.md").exists():
            continue                        # 每年一份，只列小助手現在讀的那一份
        head = upkeep_files.text("doc", path.stem).split("---", 2)[1]
        meta = {k.strip(): v.strip() for k, v in (line.split(":", 1) for line in head.splitlines() if ":" in line)}
        info = {"group": "規定查詢的文件", "effect": "小助手會照這份回答", "owner": "科辦提供、系統管理員更換",
                "source": meta.get("url") or None, "fix": "把新規定貼進去，存成新版本", "href": "admin.upkeep_file",
                "args": {"kind": "doc", "name": path.stem}}
        key, name = f"doc:{path.stem}", meta.get("title", path.stem)
        if path.stem in DOC_YEARS:
            have, admission = DOC_YEARS[path.stem]
            written = re.search(r"1\d\d(?= ?學年度)", name)      # 換過新文件就以標題上的學年度為準
            have = int(written[0]) if written and upkeep_files.active("doc", path.stem) else have
            chosen = admission_year.active() if path.stem.startswith("technical-bonus-") else None
            yield _year_item(key, name, have, chosen or (year + 1 if admission else year), SKILL_DUE, today, **info)
        else:
            yield _check_item(key, name, "沒有寫年度" if not re.search(r"1[01]\d 學年度", name) else name[:7], confirmed, year, **info)


def _program_years():
    """已核准校系裡，各管道現在用的學年度與筆數（管理員沒有指定年度時是最新的）。"""
    latest = {}
    for code, year, count in (db.session.query(AdmissionProgram.program_code, AdmissionProgram.admission_year,
                                               func.count(AdmissionProgram.id))
                              .filter_by(status="published").group_by(AdmissionProgram.program_code,
                                                                      AdmissionProgram.admission_year)):
        bucket = latest.setdefault("skill" if code.isdigit() else "other", {})
        bucket[year] = bucket.get(year, 0) + count
    used = {channel: admission_year.pick(years) for channel, years in latest.items()}
    return {channel: (year, latest[channel][year]) for channel, year in used.items()}


# 讀寫的資料表：招生規則版本、學校、系統設定、課程規劃版本
# 功能 A-43、A-36｜共用程式
def items(today=None):
    """全部項目，依「要處理 → 還沒核對 → 等新資料 → 可以用」排。"""
    from app.services import admission_schedule, graduation_check_service as graduation
    from app.services import tcte_2y, technical_bonus, technical_bonus_calc, upkeep_values

    today = today or date.today()
    year = academic_year_of(today)
    target = year + 1                       # 這個學年度的專五要報的是下一個學年度入學
    chosen = admission_year.active() or target      # 管理員指定了全站用哪一年，簡章資料就和那一年比
    confirmed = _confirmed()
    programs = _program_years()
    rows = []

    skill = {"group": "升學簡章", "owner": "系統管理員"}
    have, count = programs.get("skill", (None, 0))
    rows.append(_year_item("programs-skill", "技優甄審校系與評分項目", have, chosen, SKILL_DUE, today, **skill,
                           effect=f"學生選校系、備審配分（已核准 {count} 筆）", source=None,
                           fix="用 Agent 讀新簡章，對照後核准", href="admin.agent_home"))
    have, count = programs.get("other", (None, 0))
    rows.append(_year_item("programs-other", "二技日間部申請、進修部與轉學考校系", have, chosen, OTHER_DUE, today, **skill,
                           effect=f"學生選校系、備審配分（已核准 {count} 筆）", source=None,
                           fix="用 Agent 讀新簡章，對照後核准", href="admin.agent_home"))
    schedule = [key[1] for key in admission_schedule.load_schedule() if key[0] == "skill_review"]
    rows.append(_year_item("skill-schedule", "技優甄審重要日程", max(schedule, default=None), target, SKILL_DUE, today, **skill,
                           effect="學生的升學時程與行事曆", source=None,
                           fix="在 Agent 頁更新日程，對照後核准", href="admin.agent_home"))

    rows.append(_year_item("portfolio-tips", "各校備審提醒（校方依據）", admission_year.pick(portfolio_tips.years()), chosen, SKILL_DUE, today, **skill,
                           effect="學生備審頁與導師頁的「簡章這樣說」", source=portfolio_tips.NUTC_SKILL_URL,
                           fix="校系資料更新後，請維護程式的人用新簡章執行 scripts/build_portfolio_tips.py", href="admin.agent_home"))

    bonus = technical_bonus.load()["source"]
    relevance = technical_bonus_calc.school_year()
    brochure = tcte_2y.load()["source"]
    manual = {"group": "升學簡章", "owner": "系統管理員",
              "fix": "下載現在的檔，換成新簡章的內容再上傳", "href": "admin.upkeep_file"}
    rows.append(_year_item("technical-bonus", "技優優待加分表", bonus["school_year"], chosen, SKILL_DUE, today, **manual,
                           args={"kind": "data", "name": "technical-bonus"}, effect="哪張證照、哪個競賽加幾 %", source=bonus["pdf_url"]))
    rows.append(_year_item("bonus-relevance", "證照職類與招生類別對照表", relevance, chosen, SKILL_DUE, today, **manual,
                           args={"kind": "data", "name": "bonus-relevance"}, effect="加分試算", source=bonus["pdf_url"]))
    rows.append(_year_item("tcte-brochure", "二技統測重點", brochure["school_year"], target, SKILL_DUE, today, **manual,
                           args={"kind": "data", "name": "tcte-2y"}, effect="統測說明頁與小助手回答", source=brochure["pdf_url"]))
    # 考試在隔年 4 月：2027 年考的是 116 學年度入學
    rows.append(_year_item("tcte-dates", "統測報名與考試日期", upkeep_values.exam_dates("two")["year"], target, SKILL_DUE, today,
                           **{**manual, "fix": "填新簡章的報名與考試日期", "href": "admin.upkeep_page"}, args={"_anchor": "upkeep-dates"},
                           effect="學生首頁提醒與行事曆，錯了會錯過報名", source=brochure["pdf_url"]))

    school = {"group": "畢業規定"}
    entry_years = range(year - 4, year + 1)  # 目前一到五年級的入學年度
    missing = [str(y) for y in entry_years if graduation.credit_rule(y) is None]
    rows.append({"key": "curriculum", "name": "修業科目表與畢業學分", "state": "expired" if missing else "ok", "confirm": False,
                 "have": f"缺 {'、'.join(missing)} 學年度入學" if missing else f"{entry_years[0]}～{year} 學年度入學都有",
                 "expected": f"{entry_years[0]}～{year} 學年度入學", **school, "owner": "系統管理員",
                 "effect": "畢業學分判定；缺的年度學生會看到「待人工確認」", "source": None,
                 "fix": "按「檢查網站更新」或上傳 PDF，核對後確認", "href": "admin.curriculum_home"})
    rows.append(_check_item("certificate-minimum", "證照畢業門檻",
                            "；".join(f"{rule['from']} 起入學至少 {rule['minimum']} 張" for rule in upkeep_values.certificate_rules()),
                            confirmed, year, **school, owner="科辦確認", effect="畢業判定，錯了會算錯",
                            source=upkeep_values.url("certificate-policy"), fix="新規定照入學年度新增一條",
                            href="admin.upkeep_page", args={"_anchor": "upkeep-certificate"}))

    other = {"group": "學校資料"}
    checked = db.session.query(func.min(School.checked_on), func.count(School.id)).one()
    rows.append(_check_item("schools", "升學學校網址與地圖",
                            f"{checked[1]} 所" + (f"，最早的一筆 {checked[0]:%Y-%m-%d} 確認" if checked[0] else ""),
                            confirmed, year, **other, owner="系統管理員", effect="學校連結與地圖", source=None,
                            fix="按「檢查連結」，壞的直接改", href="admin_schools.schools_page"))
    rows.append(_check_item("school-forms", "康寧官網表單連結", "連到官網的固定網址", confirmed, year, **other, owner="科辦確認",
                            effect="表單下載頁，官網換檔案就打不開", source=None, fix="到表單下載頁逐一點開，壞的在這裡換",
                            href="admin.upkeep_file", args={"kind": "links", "name": "school_form_links"}))
    rows.extend(_documents(today, year, confirmed))

    order = [code for code, _label in STATES]
    return sorted(rows, key=lambda item: order.index(item["state"]))


# 功能 A-43、A-36｜共用程式
def expired_count(today=None):
    return sum(item["state"] == "expired" for item in items(today))


# 讀寫的資料表：系統設定、操作稽核紀錄
# 功能 A-43｜共用程式
def set_confirmed(key, actor, done, today=None):
    """記下「這個學年度核對過了」或取消；呼叫端負責存檔。有年度的資料不能用這個消掉。"""
    item = next((row for row in items(today) if row["key"] == key), None)
    if item is None:
        raise LookupError(key)
    if not item["confirm"]:
        raise ValueError("這一項要真的換成新資料，不能只按核對。")
    year = academic_year_of(today or date.today())
    row = SystemSetting.query.filter_by(key=PREFIX + key).first()
    if row is None:
        row = SystemSetting(key=PREFIX + key, value="")
        db.session.add(row)
    row.value, row.updated_by_id = str(year) if done else "0", actor.id
    db.session.add(AuditLog(user_id=actor.id, action="year_data.confirm" if done else "year_data.undo",
                            target_type="system_setting", detail_json={"item": key, "year": year}))
    return item
