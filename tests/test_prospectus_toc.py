"""備審目錄照簡章項目排（12-17 使用者看過樣品後決定）：四個常升學校系。資料都是假的，僅為測試資料。"""
import pytest
from docx import Document

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AdmissionRequirementItem, CredentialRecord, LearningCourseRecord, LearningProfileOutput,
                        Portfolio, StudentProfile, User)
from app.services import portfolio_view, prospectus_toc
from app.services.autobiography_service import OUTPUT_TYPE, custom_contents
from app.services.package_service import build_package_docx, package_chapters

NURSE = "國立臺北護理健康大學"
OTHER_40 = "其他項:領導經驗、證照、競賽、全國性競賽(如:全國性商業類技藝競賽、「商業簡報」競賽等)等相關證明"
OTHER_30 = "其他項:領導經驗、設計作品、工作經驗等證明"
PLAN = "讀書計畫：1,200字之內為原則，其內容應包含：（1）自傳。（2）就讀的原因。（3）未來規劃"
NURSE_NOTE = f"繳交資料：{PLAN}；活動參與：語文能力證明、專業證照、專題作品、競賽成果、社團、幹部等資料；其他項：領導經驗、設計作品、工作經驗等證明；書審資料總頁數以A4大小，30頁為限。書面資料審查評分標準：；其他項"
# 要求說明與繳交資料照 116 學年度簡章抄，用來確認規則對真的文字有效
PROGRAMS = {
    "207001": (NURSE, "健康事業管理系", [("讀書計畫", 10), ("校內校外活動參與", 20), (OTHER_40, 40), ("校內成績", 30)],
               [f"繳交資料：{PLAN}；專科歷年成績單；活動參與：專科時期獎狀證照、競賽成果、社團表現等證明；領導經驗、設計作品、工作經驗等證明。書面資料審查評分標準：；其他項"]),
    "209002": (NURSE, "醫護教育暨數位學習系", [("讀書計畫", 30), ("活動參與", 40), (OTHER_30, 30)], [NURSE_NOTE]),
    "210001": (NURSE, "醫護教育暨數位學習系", [("讀書計畫", 30), ("活動參與", 40), (OTHER_30, 30)], [NURSE_NOTE]),
    "208001": ("國立臺中科技大學", "資訊管理系",
               [("歷年成績", 30), ("個人特質與專業技能", 50, "自傳、專業技能及語文能力證照"), ("其他有助於審查之資料", 20)],
               ["繳交資料：歷年成績單（含排名）；專題作品；專業及語文能力證照證明；簡歷自傳讀書計畫；其他有助於審查之資料（如競賽成果、社團參與等）。書審資料評分標準如下："]),
    "208003": ("國立臺北商業大學", "資訊管理系（臺北校區）",
               [("專業成果", 30, "專題成果,以資訊系統製作為主,其他系統則為輔助參考"),
                ("學習能力", 30, "經學校核章之歷年成績單(含總平均及排名百分比)、履歷自傳(含學生幹部或參與社團證明)"),
                ("證照證明", 30, "專業證照證明(資訊相關證照為主), 其他證照則為輔助參考、檢定合格證明"),
                ("其他", 10, "競賽獎狀或競賽成果、其他有利審查文件")],
               ["繳交資料：「自我推薦摘要表（表A）」及「課程學習成果工作內容與貢獻度表（表B）」，請至資訊管理系/招生相關表單項下載檔案格式；專題成果。（資訊專題為主）；競賽獎狀或競賽成果；專業證照證明。（資訊證照為主）；經學校核章之歷年成績單（含總平均及排名百分比）；履歷自傳。（含學生幹部或參與社團證明）；其他有利審查文件",
                "送審資料請依序排列，繳交之資料不予歸還"]),
}


def add_program(code, year=116, items=None):
    school, department, default, notes = PROGRAMS[code]
    program = AdmissionProgram(program_code=code, admission_year=year, school_name=school, department_name=department,
                               status="published", highlights=[{"text": text} for text in notes])
    for order, (name, weight, *requirement) in enumerate(default if items is None else items):
        program.items.append(AdmissionRequirementItem(source_item_name=name, weight_percent=weight, sort_order=order,
                                               requirement="".join(requirement)))
    db.session.add(program)
    db.session.commit()
    return program


@pytest.fixture()
def student():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.test_request_context():
        db.create_all()
        user = User(username="t1", display_name="測試學生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="t1", class_name="資管科五甲", admission_year=111))
        db.session.add(LearningCourseRecord(student_id=user.id, course_name="資料庫", normalized_course_name="資料庫",
                                            score=90, confirmation_status="confirmed"))
        db.session.add(CredentialRecord(student_id=user.id, credential_name="測試乙級證照", level="乙級"))
        for title, category in (("測試專題", "project"), ("測試實習", "internship"), ("測試競賽", "competition"),
                                ("測試獎狀", "award"), ("測試社團", "activity"), ("測試幹部", "leadership"), ("測試服務", "service")):
            db.session.add(Portfolio(student_id=user.id, title=title, category=category, school_year=4, status="confirmed"))
        db.session.commit()
        yield user


def outline(program):
    return prospectus_toc.outline(program, package_chapters(program))


def shape(program):
    return [(g["title"], g["share"], [c["code"] for c in g["chapters"]]) for g in outline(program) if g["title"]]


def body(student, program):
    return [p.text for p in Document(build_package_docx(student, program)).paragraphs]


def test_groups_follow_the_prospectus(student):
    assert shape(add_program("207001")) == [
        ("讀書計畫", "10%", ["04", "05"]), ("校內校外活動參與", "20%", ["09", "10"]),
        ("其他項", "40%", ["32", "06", "07", "08", "31"]), ("校內成績", "30%", ["03"])]
    assert outline(AdmissionProgram.query.one())[2]["chapters"][1]["title"] == "志工服務經歷"
    assert shape(add_program("208001")) == [
        ("歷年成績", "30%", ["03"]), ("個人特質與專業技能", "50%", ["04", "05", "06", "08"]),
        ("其他有助於審查之資料", "20%", ["07", "09", "31", "10"])]
    assert shape(add_program("209002")) == shape(add_program("210001")) == [
        ("讀書計畫", "30%", ["04", "05"]), ("活動參與", "40%", ["06", "08", "07", "09", "10"]), ("其他項", "30%", ["31"])]


def test_ntub_follows_the_submission_order(student):
    groups = shape(add_program("208003"))
    assert [g[0] for g in groups] == ["學校指定表件", "專題成果", "競賽獎狀或競賽成果", "專業證照證明", "歷年成績單", "履歷自傳",
                                      "其他有利審查文件"]
    assert groups[0][2] == [] and groups[5][2] == ["resume", "04", "09"]
    assert "10%" in groups[2][1] and "%" not in groups[6][1]   # 同一個配分只寫一次


@pytest.mark.parametrize("code", list(PROGRAMS))
def test_each_weight_appears_once_and_every_record_once(student, code):
    program = add_program(code)
    text = "\n".join(g["share"] for g in outline(program))
    assert sum(int(part) for part in __import__("re").findall(r"(\d+)%", text)) == 100
    joined = body(student, program)
    for title in ("測試專題", "測試實習", "測試競賽", "測試獎狀", "測試社團", "測試幹部", "測試服務"):
        assert sum(line.startswith(f"{title}（") for line in joined) == 1, title   # 章節內容只出現一次、沒有漏


def test_other_programs_and_changed_prospectus_keep_the_old_toc(student):
    assert shape(add_program("207001", year=117))[0] == ("讀書計畫", "10%", ["04", "05"])      # 換年度照樣能排
    changed = add_program("208001", items=[("全部改掉的項目", 100)])
    changed.highlights = []
    db.session.commit()   # 簡章項目對不上就不硬套
    assert prospectus_toc.outline(changed, package_chapters(changed)) is None
    assert package_chapters(changed)[0]["code"] == "resume"


def test_word_toc_and_headings(student):
    lines = body(student, add_program("209002"))
    assert "二、活動參與　40%" in lines
    assert any("整份以 30 頁為限" in line for line in lines) and any("1,200 字" in line for line in lines)
    assert any(line.endswith("2-1　證照證明") for line in lines)
    assert not any("報名資格證明" in line for line in lines)


def test_empty_optional_parts_are_not_printed_but_required_group_is(student):
    Portfolio.query.delete()
    db.session.commit()
    lines = body(student, add_program("209002"))
    assert "三、其他項　30%" in lines
    assert any("「其他項」目前還沒有已確認的資料" in line for line in lines)   # 整項都沒資料才提醒
    assert not any(line.endswith("競賽成果") for line in lines)                 # 同一項已有證照，空的競賽不印白頁


def test_student_written_plan_is_never_lost(student):
    program = add_program("208003")
    db.session.add(LearningProfileOutput(
        student_id=student.id, output_type=OUTPUT_TYPE, source_snapshot_json={},
        content_json={"program_id": program.id, "paragraphs": [
            {"title": "成長背景", "text": "測試自傳內容"}, {"title": "未來規劃", "text": "測試讀書計畫內容"}],
            "paper_notes": {"02": {"text": "測試資格附註", "images": []}}}))
    db.session.commit()
    joined = "\n".join(body(student, program))
    assert "測試讀書計畫內容" in joined and "測試資格附註" in joined


def test_screen_and_gap_page_use_the_same_order(student):
    program = add_program("207001")
    data = portfolio_view.build(student, program)
    codes = [c["code"] for c in package_chapters(program)]
    assert [c["code"] for c in data["toc"]] == codes
    assert [c["code"] for c in custom_contents(student, program) if c["code"] != "01"] == [c for c in codes if c != "resume"]
    assert [i["title"] for i in data["chapter_items"]["32"]] == ["測試幹部"]
    assert sorted(i["title"] for i in data["chapter_items"]["09"]) == ["測試社團"]
    assert sorted(i["title"] for i in data["chapter_items"]["07"]) == ["測試獎狀", "測試競賽"]   # 獎狀一直是放競賽那一章
    assert [i["title"] for i in data["chapter_items"]["31"]] == ["測試實習"]
    assert dict((key, code) for key, _t, code in data["resume_sections"])["leaderships"] == "32"


def test_rules_file_can_be_changed_and_bad_rules_are_refused(student):
    from app.services import upkeep_files, upkeep_trial
    program, original = add_program("208001"), upkeep_files.original("toc", "portfolio_toc_rules")
    moved = original.replace("| 專題 | 專題、作品集 | 作品 |", "| 專題 | 沒有人會寫的字 | |")
    assert moved != original and not upkeep_files.check("toc", "portfolio_toc_rules", moved)
    with upkeep_files.draft("toc", "portfolio_toc_rules", moved):
        assert "08" in shape(program)[2][2]                       # 找不到就放到「其他」
    assert "08" in shape(program)[1][2]
    assert upkeep_files.check("toc", "portfolio_toc_rules", original.replace("| 專題 |", "| 專題報告 |"))
    name, rows = upkeep_trial.toc("portfolio_toc_rules", original, "208001")
    assert "資訊管理系" in name and rows[2][0] == "二、個人特質與專業技能　50%"


def test_page_limit_warning(student):
    assert prospectus_toc.limits(add_program("209002"))[0][1] == 30
    assert prospectus_toc.limits(add_program("208001")) == []


# ---------- 簡章把繳交資料分成「必繳」「選繳」兩行（12-17 對 116 簡章原文找到北商四個系） ----------

def _ntub(must, optional, items):
    return _program_with(items, [f"必繳：{must}", f"選繳：{optional}", "送審資料請依序排列，繳交之資料不予歸還"])


def _program_with(items, notes):
    from types import SimpleNamespace
    return SimpleNamespace(
        highlights=[{"text": text} for text in notes],
        items=[SimpleNamespace(source_item_name=name, weight_percent=weight, category_keys=keys, requirement=text)
               for name, weight, keys, text in items])


ACCOUNTING = [("證照證明", 40, ["credential"], "證照、檢定合格證明"),
              ("學習能力", 30, ["grades", "autobiography", "activity", "leadership"], "歷年成績單、自傳及讀書計畫、學生幹部或社團參與證明"),
              ("專業成果", 20, ["project"], "專題成果報告"), ("其他", 10, ["competition"], "競賽成果證明、獎狀證明、其他可供證明之文件")]


def test_must_and_optional_lines_are_joined_in_order():
    """北商會計資訊系：成績單 → 自傳及讀書計畫 → 證照 → 社團 → 幹部 → 專題 → 競賽 → 其他。"""
    from app.services import prospectus_toc as toc
    groups = toc.plan(_ntub("經學校核章之歷年成績單（含總平均及排名百分比）；自傳及讀書計畫；證照證明",
                                "社團參與證明；學生幹部證明；專題成果報告；競賽成果證明等；其他有利審查文件", ACCOUNTING))
    assert [group["title"] for group in groups] == ["歷年成績單", "自傳及讀書計畫", "證照證明", "社團參與證明", "學生幹部證明",
                                                    "專題成果報告", "競賽成果證明等", "其他有利審查文件"]
    assert [group["codes"][:2] for group in groups[:7]] == [["03"], ["04", "05"], ["06"], ["09"], ["32"], ["08"], ["07"]]


def test_item_without_a_chapter_keeps_its_place():
    """北商企管系要繳「在校歷年獎懲紀錄」：系統沒有這一章，留位置給學生自己附；前一項裡黏著「3.」的要拆開。"""
    from app.services import prospectus_toc as toc
    items = [ACCOUNTING[0], ("學習能力", 30, ["grades", "autobiography", "activity"],
                             "歷年成績單、履歷自傳、讀書計畫、在校歷年獎懲紀錄、社團參與或學校幹部證明"), *ACCOUNTING[2:]]
    groups = toc.plan(_ntub("歷年成績單；履歷自傳（1000字內）。3.讀書計畫（1000字內）；專業證照證明。5.在校歷年獎懲紀錄",
                                "社團參與或學校幹部證明；專題成果；競賽獎狀或競賽成果；其他有利審查文件", items))
    titles = [group["title"] for group in groups]
    assert titles[:5] == ["歷年成績單", "履歷自傳", "讀書計畫", "專業證照證明", "在校歷年獎懲紀錄"]
    assert groups[4]["codes"] == [] and "合計" in groups[4]["share"]


def test_same_code_in_another_year_does_not_block_rules():
    """志願代碼每年重編：去年同代碼的別系填過重點，今年的校系一樣要補（207014）。"""
    import csv
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    with open(root / "app/content/admission_demo_national_116.csv", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    noted = {row["志願代碼"] for row in rows if row["學年度"] == "116" and row["重點提醒"]}
    assert {"207014", "210002", "210003"} <= noted


# ---------- 表 A、表 B 的入口（12-17 使用者：不要藏得太深） ----------

def test_school_forms_are_on_every_step_not_only_in_the_fold():
    """四個步驟共用的外框、各校備審進度、二技頁都要有直接填表的按鈕，而且兩張都列，不是只列第一張。"""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app"
    shell = (root / "templates/partials/workbench_shell.html").read_text(encoding="utf-8")
    assert "{% for form in wb.forms %}" in shell and "<details" not in shell[shell.index("wb__forms"):]
    assert "{% for form in row.forms %}" in (root / "templates/student_workbench_list.html").read_text(encoding="utf-8")
    for name in ("student_targets.html", "partials/target_explorer.html"):
        assert "{% for form in school_form_links(program) %}" in (root / "templates" / name).read_text(encoding="utf-8")


def test_chapters_are_renumbered_after_empty_ones_are_dropped():
    """12-20 走查：沒資料的章節不印，剩下的要重新編號，不能印成 2-1、2-3、2-5。"""
    left = [{"code": "resume", "group": None, "no": ""}, {"code": "03", "group": 1, "no": "1-1"},
            {"code": "06", "group": 2, "no": "2-1"}, {"code": "07", "group": 2, "no": "2-3"}, {"code": "04", "group": 2, "no": "2-5"}]
    assert [c["no"] for c in prospectus_toc.renumber(left)] == ["", "1-1", "2-1", "2-2", "2-3"]
