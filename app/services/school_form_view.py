"""導師、科主任看學生線上填的學校指定表件（2026-12-28 使用者：老師端、主任端也要看得到）。

只能看和下載，不能改。只列學生自己存過的內容；學生沒存過就寫「還沒有填」，不拿系統帶入的資料當成學生填的。
誰看得到：班導（只限自己班）、科主任與副主任；科助看不到（比照學生自己上傳的備審）。
"""
from app.models import StudentSchoolForm
from app.services import package_zip, school_form_answers as answers


def _key(program, item, form):
    """這張表現在的版面代號；只看系統已經存好的空白表，不連學校網站。"""
    from app.services import school_form_fields, school_form_store, word_template
    if form["key"] == answers.WORD:
        template = word_template.approved(program, item)
        return template["key"] if template else None
    if form["key"] != answers.PDF:
        return form["key"]
    content = school_form_store.load(program.admission_year, item["url"], item.get("form_pages"))
    if not content:         # 學生打開填表頁時就會存一份空白表；沒有存，代表沒人填過
        return None
    detected = school_form_fields.detect(content, form["label"])
    return None if detected["reason"] else answers.pdf_key(detected)


def _missing(key, value):
    """還缺哪些格子；別校的表系統不知道哪格必填，回傳 None。"""
    if key == answers.FORM_A:
        return answers.missing(value)
    if key == answers.FORM_B:
        return answers.missing_b(value)
    return None


def rows(student, program):
    """這個校系可以線上填的每一張表：[{number, label, saved_at, missing}]。沒填過的 saved_at 是 None。"""
    from app.services.admission_required_forms import required_forms
    forms = answers.online_forms(program)
    if not forms:
        return []
    items = required_forms(program)["items"]
    saved = {row.form_key: row for row in StudentSchoolForm.query.filter_by(student_id=student.id, rule_version_id=program.id)}
    result = []
    for form in forms:
        row = saved.get(_key(program, items[form["number"] - 1], form)) if saved else None
        result.append({"number": form["number"], "label": form["label"], "saved_at": row.updated_at if row else None,
                       "missing": _missing(row.form_key, row.answers_json) if row else None})
    return result


def download(student, program, number):
    """回傳 (檔案, 拿不到的原因)；學生沒存過這張表，兩個都是 None。"""
    if not any(row["number"] == number and row["saved_at"] for row in rows(student, program)):
        return None, None
    result = package_zip.school_form(student, program, number)
    if not result or result["error"] or not result["filled"]:
        return None, "現在產生不出這張表（拿不到學校的空白表，或學校改過版面），請晚一點再試，或請學生自己下載給你。"
    # 檔名原本寫給學生看（已帶入你的資料），老師下載改成學生姓名，才分得出是誰的
    return {**result, "name": result["name"].replace("已帶入你的資料", package_zip._safe(student.display_name))}, None
