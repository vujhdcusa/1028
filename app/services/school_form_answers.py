"""學校指定表件的線上填寫（2026-12-16 老師希望學生選學校時就能在系統上填；先做北商「表 A」當樣品，同一天使用者決定
接著做表 B 和其他學校）。

管理員核准過的 Word 範本（12-20，word_template.py）優先；沒有範本的用下面三種。
三種表：北商表 A、北商表 B（照 Word 原檔做的畫面）、其他學校印在簡章裡的 PDF（school_form_fields.py 自動找空格）。

流程：學生選了學校 → 打開填寫頁，已確認的資料先帶好 → 學生改、補、存 → 輸出成學校的原始 Word 表。
- 存的是「學生填的內容」，不是檔案；輸出時才寫進學校原表（school_form_fill.py），下載和打包用同一份。
- 還沒存過：用系統裡已確認的資料當預設值。存過之後：以學生存的為準，資料更新了也不會自動蓋掉。
- 個人特質、個人或小組完成、補充說明一定由學生自己填；簽名與日期要印出來親筆寫，這裡不提供。
- 全程不用 AI、不把資料送到外面。

要多做一張表：在 ONLINE_FORMS 加一行，寫它的 defaults／clean，再到 school_form_fill.py 寫填法與畫面檔。
"""
import re

from app.extensions import db
from app.models import StudentSchoolForm

FORM_A, FORM_B, PDF, WORD = "ntub_form_a", "ntub_form_b", "pdf", "word"
# 北商資管：表件名稱含這些字 → 可以線上填
ONLINE_FORMS = (("自我推薦摘要表", FORM_A), ("貢獻度表", FORM_B))
MEMBERS, COPIES = 6, 2      # 表 B 一張 6 列；課程學習成果最多 2 項，所以最多 2 份

TEXT_LIMIT = 100        # 學校規定：表上寫「限100字以內」的兩格
LINE_LIMIT = 200        # 不是學校規定，只是避免貼進整篇文章；畫面不顯示這個數字
DONE_BY = ("self", "team")


def form_key(label):
    return next((key for word, key in ONLINE_FORMS if word in (label or "")), None)


def _ntub(program):
    # 表 A、表 B 的畫面是照北商資管的原檔做的；別校就算表名一樣，版面也不同，不能共用
    return program.school_name == "國立臺北商業大學" and (program.department_name or "").startswith("資訊管理系")


def has_own_page(program, item):
    """這張表有沒有照原檔做好的填寫頁。"""
    return bool(_ntub(program) and form_key(item["label"]))


def online_forms(program):
    """這個校系可以線上填的表：[{number, label, key}]，依簡章順序。"""
    from app.services import word_template
    from app.services.admission_required_forms import required_forms
    if not program:
        return []
    forms, found = required_forms(program), []
    ntub = _ntub(program)
    for number, item in enumerate(forms["items"] if forms else (), start=1):
        if item.get("filled_by", "student") != "student":
            continue
        key = WORD if word_template.history(program, item)["approved"] else form_key(item["label"]) if ntub else PDF if _pdf_ready(item, program) else None
        if key:
            found.append({"number": number, "label": item["label"], "key": key})
    return found


def online_form(program):
    """選學校時那一顆按鈕要開哪一張：第一張可以填的；都不能填回傳 None。"""
    return next(iter(online_forms(program)), None)


def _pdf_ready(item, program):
    """系統已經存了空白表就看得出能不能填；還沒存的先當可以，打開時再判斷。"""
    from app.services import school_form_fields, school_form_store
    if not item.get("url") or school_form_fields.OTHERS_FILL.search(item["label"]):
        return False
    content = school_form_store.load(program.admission_year, item["url"], item.get("form_pages"))
    if content is None:
        return bool(item.get("form_pages")) or item["url"].split("#")[0].lower().endswith(".pdf")
    try:
        return content.startswith(b"%PDF") and not school_form_fields.detect(content, item["label"])["reason"]
    except Exception:       # 學校的檔案壞掉：只給下載，不讓整頁打不開
        return False


def pdf_key(detected):
    """學校換了新版面，代號就不同，舊答案留著但不會填錯格子。"""
    return f"pdf:{detected['sig']}"


def _row(student, program, key):
    return StudentSchoolForm.query.filter_by(student_id=student.id, rule_version_id=program.id, form_key=key).first()


def saved(student, program, key=FORM_A):
    row = _row(student, program, key)
    return row.answers_json if row else None


def saved_at(student, program, key=FORM_A):
    row = _row(student, program, key)
    return row.updated_at if row else None


def _pad(values, size, empty):
    return [*values[:size], *[empty() for _ in range(size - len(values))]]


def _project(record):
    from app.services.school_form_fill import _short
    return {"title": _short(record.title), "done_by": "",
            "summary": _short(record.achievement or record.description or record.role), "contest": ""}


def _empty_project():
    return {"title": "", "done_by": "", "summary": "", "contest": ""}


def defaults(student, program):
    """照已確認、而且願意放進備審的資料先帶好；要學生自己寫的格子留空白。"""
    from app.services import package_exclusion, school_form_fill as form
    required = package_exclusion.required_keys(program)
    return {"traits": "", "extra": "",
            "courses": _pad(form._course_lines(student, required), 3, str),
            "projects": _pad([_project(record) for record in form._projects(student, required)], 2, _empty_project),
            "others": _pad(form._other_lines(student, required), 3, str)}


def options(student, program):
    """每一格可以換成哪些資料（打字時出現的建議清單）。"""
    from app.services import package_exclusion, school_form_fill as form
    required = package_exclusion.required_keys(program)
    return {"courses": form._course_lines(student, required, 60),
            "projects": [_project(record) for record in form._projects(student, required, 30)],
            "others": form._other_lines(student, required, 30)}


def answers(student, program, fresh=False):
    """fresh：重新帶入最新資料，但保留學生自己寫的格子。"""
    old, new = saved(student, program), defaults(student, program)
    if old is None:
        return new
    if not fresh:
        return old
    written = {project["title"]: project for project in old["projects"] if project["title"]}
    new["projects"] = [{**project, "done_by": written[project["title"]]["done_by"],
                        "contest": written[project["title"]]["contest"]} if project["title"] in written else project
                       for project in new["projects"]]
    return {**new, "traits": old["traits"], "extra": old["extra"]}


def _line(value, limit, name):
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(value) > limit:
        raise ValueError(f"「{name}」最多 {limit} 個字，現在是 {len(value)} 個字")
    return value


def read(form):
    """表單原樣整理成答案，不檢查；存不進去時拿來把學生打的字留在畫面上。"""
    get = lambda name: str(form.get(name) or "")  # noqa: E731
    return {"traits": get("traits"), "extra": get("extra"),
            "courses": [get(f"course_{n}") for n in (1, 2, 3)],
            "projects": [{name: get(f"project_{n}_{name}") for name in ("title", "done_by", "summary", "contest")} for n in (1, 2)],
            "others": [get(f"other_{n}") for n in (1, 2, 3)]}


def clean(raw):
    """檢查過才存；不合的丟 ValueError，文字直接給學生看。"""
    result = {"traits": _line(raw["traits"], TEXT_LIMIT, "個人特質"),
              "extra": _line(raw["extra"], TEXT_LIMIT, "其他重要具體成果補充說明"),
              "courses": [_line(value, LINE_LIMIT, f"修課紀錄第 {n} 項") for n, value in enumerate(raw["courses"], 1)],
              "others": [_line(value, LINE_LIMIT, f"多元表現第 {n} 項") for n, value in enumerate(raw["others"], 1)],
              "projects": []}
    for n, project in enumerate(raw["projects"], 1):
        item = {"title": _line(project["title"], LINE_LIMIT, f"成果 {n} 的名稱"),
                "done_by": project["done_by"] if project["done_by"] in DONE_BY else "",
                "summary": _line(project["summary"], LINE_LIMIT, f"成果 {n} 的簡述"),
                "contest": _line(project["contest"], LINE_LIMIT, f"成果 {n} 的競賽表現")}
        if not item["title"] and (item["summary"] or item["contest"]):
            raise ValueError(f"成果 {n} 有寫內容，但還沒寫名稱")
        result["projects"].append(item)
    return result


def save(student, program, value, key=FORM_A):
    """呼叫端負責 commit。"""
    row = _row(student, program, key)
    if row is None:
        db.session.add(StudentSchoolForm(student_id=student.id, rule_version_id=program.id, form_key=key, answers_json=value))
    else:
        row.answers_json = value


def missing(value):
    """還要學生補的格子；「無則可免填」的不算。"""
    result = []
    if not value["traits"]:
        result.append("個人特質")
    if not any(value["courses"]):
        result.append("修課紀錄")
    if not any(project["title"] for project in value["projects"]):
        result.append("課程學習成果")
    for n, project in enumerate(value["projects"], 1):
        if project["title"] and not project["summary"]:
            result.append(f"成果 {n} 的簡述")
        if project["title"] and not project["done_by"]:
            result.append(f"成果 {n} 是個人還是小組完成")
    if not any(value["others"]):
        result.append("多元表現")
    return result


# ── 表 B：課程學習成果工作內容與貢獻度表（小組完成的成果一項一份） ──
def _empty_copy(title=""):
    return {"title": title, "rows": [{"name": "", "work": "", "share": ""} for _ in range(MEMBERS)]}


def team_titles(student, program):
    """表 A 勾「小組完成」的成果。"""
    return [project["title"] for project in answers(student, program)["projects"] if project["title"] and project["done_by"] == "team"]


def answers_b(student, program, fresh=False):
    """成果名稱從表 A 帶；工作內容、組員與貢獻度由學生自己寫，系統不猜。fresh：重新帶名稱，寫過的留著。"""
    old, titles = saved(student, program, FORM_B), team_titles(student, program)
    if old and not fresh:
        return old
    written = [copy for copy in (old or {"copies": []})["copies"] if copy["title"] or any(any(row.values()) for row in copy["rows"])]
    copies = written + [_empty_copy(title) for title in titles if title not in [copy["title"] for copy in written]]
    return {"copies": copies[:COPIES] or [_empty_copy()]}


def read_b(form):
    get = lambda name: str(form.get(name) or "")  # noqa: E731
    copies = [{"title": get(f"copy_{c}_title"), "rows": [{name: get(f"copy_{c}_{r}_{name}") for name in ("name", "work", "share")}
                                                         for r in range(1, MEMBERS + 1)]} for c in range(1, COPIES + 1)]
    return {"copies": [copies[0], *[copy for copy in copies[1:] if copy["title"].strip() or any("".join(row.values()).strip() for row in copy["rows"])]]}


def clean_b(raw):
    copies = []
    for c, copy in enumerate(raw["copies"], 1):
        rows = []
        for r, row in enumerate(copy["rows"], 1):
            who = f"第 {c} 份第 {r} 列"
            share = _line(row["share"], 10, f"{who}貢獻度").rstrip("%％").strip()
            if share and not (share.isascii() and share.isdigit() and int(share) <= 100):
                raise ValueError(f"{who}的貢獻度要填 0 到 100 的整數")
            rows.append({"name": "" if r == 1 else _line(row["name"], 30, f"{who}姓名"), "work": _line(row["work"], TEXT_LIMIT, f"{who}工作內容"), "share": share})
        copies.append({"title": _line(copy["title"], LINE_LIMIT, f"第 {c} 份的成果名稱"), "rows": rows})
    return {"copies": copies}


def missing_b(value):
    """和 school-form-b.js 的 missing() 同一套。"""
    result = []
    for c, copy in enumerate(value["copies"], 1):
        mark = f"第 {c} 份" if len(value["copies"]) > 1 else ""
        if not copy["title"]:
            result.append(f"{mark}成果名稱")
        used = [(r, row) for r, row in enumerate(copy["rows"], 1) if r == 1 or any(row.values())]
        for r, row in used:
            blank = [name for name, key in (("姓名", "name"), ("工作內容", "work"), ("貢獻度", "share")) if not row[key] and (r > 1 or key != "name")]
            if blank:
                result.append(f"{mark}第 {r} 列的{'、'.join(blank)}")
        total = sum(int(row["share"] or 0) for _r, row in used if str(row["share"] or 0).isdigit())
        if total != 100:
            result.append(f"{mark}貢獻度加起來要 100%（現在 {total}%）")
    return result
