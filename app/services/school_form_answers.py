"""學校指定表件的線上填寫（2026-12-16 老師希望學生選學校時就能在系統上填；先做北商「表 A」當樣品）。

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

FORM_A = "ntub_form_a"
# 表件名稱含這些字 → 可以線上填
ONLINE_FORMS = (("自我推薦摘要表", FORM_A),)

TEXT_LIMIT = 100        # 學校規定：表上寫「限100字以內」的兩格
LINE_LIMIT = 200        # 不是學校規定，只是避免貼進整篇文章；畫面不顯示這個數字
DONE_BY = ("self", "team")


def form_key(label):
    return next((key for word, key in ONLINE_FORMS if word in (label or "")), None)


def online_form(program):
    """這個校系有沒有可以線上填的表：有就回傳第幾張與表名，沒有回傳 None。"""
    from app.services.admission_required_forms import required_forms
    # 畫面是照北商資管的原檔做的；別校就算表名一樣，版面也不同，不能共用
    if not program or program.school_name != "國立臺北商業大學" or not (program.department_name or "").startswith("資訊管理系"):
        return None
    forms = required_forms(program)
    for number, item in enumerate(forms["items"] if forms else (), start=1):
        if item.get("filled_by", "student") == "student" and form_key(item["label"]):
            return {"number": number, "label": item["label"], "key": form_key(item["label"])}
    return None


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
