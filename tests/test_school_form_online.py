"""線上填學校指定表件（樣品：北商表 A）：先帶好資料、學生改完存、輸出成學校的原始 Word 表。空白表用同結構的假檔，不連網。"""
from io import BytesIO

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

from app import create_app
from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AuditLog, CredentialRecord, Portfolio, StudentProfile, StudentSchoolForm, StudentTarget, User
from app.services import package_zip, school_form_answers, school_form_fill
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）

# 和學校原檔同樣的寫法：_ 之間的字畫底線，就是學校留的空格
PROJECT = ("專題/作業/作品集名稱：_     _", "□個人完成  □小組完成", "重要成果簡述：_     _", "參與競賽表現：_     (無者免填)     _")
CELLS = (("一、基本資料", "申請者姓名：_     _", "就讀學校：_     _；科別：_     _"),
         ("二、個人特質 <限100字以內>", ""),
         ("三、修課紀錄 <請列出最重要1～3項>", "1._     _", "2._     _", "3._     _"),
         ("四、課程學習成果 <請列出最重要1～2項>", "1." + PROJECT[0], *PROJECT[1:], "2." + PROJECT[0], *PROJECT[1:]),
         ("五、多元表現 <請列出最重要1～3項具體成果>", "1._     _", "2._     _", "3._     _"),
         ("六、其他重要具體成果補充說明 <限100字以內>", "_        (無則可免填)        _"))
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def blank(cells=CELLS):
    document = Document()
    table = document.add_table(rows=len(cells), cols=1)
    for row, lines in zip(table.rows, cells):
        row.cells[0].paragraphs[0].text = lines[0]
        for line in lines[1:]:
            paragraph = row.cells[0].add_paragraph()
            if not line:    # 學校留白的一行：字體設在段落記號上
                paragraph._p.get_or_add_pPr().append(parse_xml(f'<w:rPr {nsdecls("w")}><w:rFonts w:eastAsia="標楷體"/></w:rPr>'))
                continue
            for index, part in enumerate(line.split("_")):
                if part:
                    paragraph.add_run(part).underline = True if index % 2 else None
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def lines_of(content):
    return [p.text for row in Document(BytesIO(content)).tables[0].rows for p in row.cells[0].paragraphs]


@pytest.fixture()
def app(tmp_path, monkeypatch):
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'test.db').as_posix()}", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        programs = [AdmissionProgram(program_code="208003", admission_year=116, school_name="國立臺北商業大學",
                                     department_name="資訊管理系", status="published"),
                    AdmissionProgram(program_code="999001", admission_year=116, school_name="測試科技大學",
                                     department_name="資訊管理系", status="published")]
        db.session.add_all(programs)
        for username in ("111534903", "111534904"):     # 僅為測試資料
            user = User(username=username, display_name=f"合成{username[-3:]}", role="student")
            user.set_password("pw")
            user.student_profile = StudentProfile(student_no=username, class_name="資管科五甲", admission_year=111)
            db.session.add(user)
            db.session.flush()
            for program in programs:
                db.session.add(StudentTarget(student_id=user.id, rule_version_id=program.id))
        db.session.commit()
    monkeypatch.setattr(package_zip, "_school_form", lambda item, fetch, year=None: ("docx", blank()))
    return app


def login(app, username="111534903"):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def ids(app):
    with app.app_context():
        return [AdmissionProgram.query.filter_by(program_code=code).one().id for code in ("208003", "999001")]


def url(app):
    return f"/student/targets/{ids(app)[0]}/school-forms/1/fill"


ANSWERS = {"traits": "做事有始有終", "course_1": "程式設計（專三上，成績 92 分）", "project_1_title": "失物招領網站", "project_1_done_by": "team",
           "project_1_summary": "完成 5 個頁面", "project_1_contest": "校內第二名", "project_2_title": "記帳小工具",
           "project_2_done_by": "self", "project_2_summary": "自己每天用", "other_2": "電腦軟體應用乙級", "extra": "會自己找資料學"}


def test_save_then_download_is_the_school_form_with_my_words(app):
    client = login(app)
    response = client.post(url(app), data={**ANSWERS, "go": "download"})
    assert response.status_code == 200 and response.mimetype == DOCX
    lines = lines_of(response.data)
    assert "申請者姓名：合成903" in lines
    assert lines[lines.index(CELLS[1][0]) + 1] == "做事有始有終"
    assert "1.程式設計（專三上，成績 92 分）" in lines
    first = lines.index("1.專題/作業/作品集名稱：失物招領網站")
    assert lines[first + 1:first + 4] == ["□個人完成  ■小組完成", "重要成果簡述：完成 5 個頁面", "參與競賽表現：校內第二名"]
    second = lines.index("2.專題/作業/作品集名稱：記帳小工具")
    assert lines[second + 1:second + 4] == ["■個人完成  □小組完成", "重要成果簡述：自己每天用", "參與競賽表現：     (無者免填)     "]
    assert "1.電腦軟體應用乙級" in lines     # 中間空一行沒填時往前遞補
    assert lines[-1] == "會自己找資料學"
    assert [line for line in lines if line.startswith(("一、", "二、", "三、", "四、", "五、", "六、"))] == [cell[0] for cell in CELLS]
    with app.app_context():
        assert AuditLog.query.filter_by(action="student_school_form.save").count() == 1


def test_only_the_blanks_change_and_school_format_stays(app):
    """使用者 12-16：要跟學校官網的完全一樣。除了空格裡的字，每一段的文字與格式都不能變。"""
    content = login(app).post(url(app), data={**ANSWERS, "go": "download"}).data
    before, after = ([p for row in Document(BytesIO(c)).tables[0].rows for p in row.cells[0].paragraphs] for c in (blank(), content))
    assert len(before) == len(after)
    for old, new in zip(before, after):
        if not old.runs:
            assert new.runs[0]._r.rPr.find(qn("w:rFonts")).get(qn("w:eastAsia")) == "標楷體"
            continue
        assert [run.underline for run in old.runs] == [run.underline for run in new.runs]
        assert [run.text for run in old.runs if not run.underline and "□" not in run.text] == \
            [run.text for run in new.runs if not run.underline and "□" not in run.text and "■" not in run.text]


def test_internship_is_not_put_in_the_project_blanks(app):
    with app.app_context():
        user = User.query.filter_by(username="111534903").one()
        db.session.add(Portfolio(student_id=user.id, title="合成實習", category="internship", status="confirmed"))
        db.session.commit()
    assert 'value="合成實習"' not in login(app).get(url(app)).get_data(as_text=True)


def test_saved_answers_stay_and_are_used_by_the_zip_path_too(app):
    client = login(app)
    client.post(url(app), data={**ANSWERS, "go": "save"})
    client.post(url(app), data={**ANSWERS, "traits": "第二次改的", "go": "save"})
    assert "第二次改的" in client.get(url(app)).get_data(as_text=True)
    with app.app_context():
        assert StudentSchoolForm.query.count() == 1
        user, program = User.query.filter_by(username="111534903").one(), db.session.get(AdmissionProgram, ids(app)[0])
        assert "第二次改的" in lines_of(school_form_fill.fill("表 A 自我推薦摘要表", blank(), user, program))


def test_one_student_never_sees_anothers_answers(app):
    login(app).post(url(app), data={**ANSWERS, "go": "save"})
    assert "做事有始有終" not in login(app, "111534904").get(url(app)).get_data(as_text=True)


def test_confirmed_data_is_prefilled_and_refresh_keeps_my_own_words(app):
    client = login(app)
    with app.app_context():
        user = User.query.filter_by(username="111534903").one()
        db.session.add(Portfolio(student_id=user.id, title="合成專題", category="project", achievement="做出 3 個功能", status="confirmed"))
        db.session.add(CredentialRecord(student_id=user.id, credential_name="合成證照"))
        db.session.commit()
    html = client.get(url(app)).get_data(as_text=True)
    assert 'value="合成專題"' in html and '>做出 3 個功能</textarea>' in html and 'value="合成證照"' in html
    client.post(url(app), data={"traits": "我寫的", "project_1_title": "合成專題", "project_1_done_by": "team", "go": "save"})
    assert 'value="合成證照" maxlength' not in client.get(url(app)).get_data(as_text=True)      # 學生清掉的不會自己跑回來
    fresh = client.get(url(app) + "?fresh=1").get_data(as_text=True)
    assert 'value="合成證照" maxlength' in fresh and "我寫的" in fresh and 'value="team" checked' in fresh


def test_too_long_is_refused_and_typed_words_are_kept(app):
    client = login(app)
    response = client.post(url(app), data={**ANSWERS, "traits": "長" * 101, "go": "save"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and "個人特質" in html and "長" * 101 in html and "失物招領網站" in html
    with app.app_context():
        assert StudentSchoolForm.query.count() == 0
    assert client.post(url(app), data={"project_1_summary": "沒有名稱", "go": "save"}).status_code == 400


def test_changed_school_form_is_never_half_filled(app, monkeypatch):
    changed = (CELLS[0], ("二、個人特質", "請改寫在附頁"), *CELLS[2:])
    monkeypatch.setattr(package_zip, "_school_form", lambda item, fetch, year=None: ("docx", blank(changed)))
    client = login(app)
    response = client.post(url(app), data={**ANSWERS, "go": "download"}, follow_redirects=True)
    assert "學校改過這張表" in response.get_data(as_text=True) and "做事有始有終" in response.get_data(as_text=True)


def test_school_site_down_still_keeps_the_answers(app, monkeypatch):
    monkeypatch.setattr(package_zip, "_school_form", lambda item, fetch, year=None: (None, "連不上"))
    client = login(app)
    html = client.post(url(app), data={**ANSWERS, "go": "download"}, follow_redirects=True).get_data(as_text=True)
    assert "內容存好了" in html and "做事有始有終" in html


def test_only_schools_with_this_form_get_the_button(app):
    client = login(app)
    ntub, other = ids(app)
    assert client.get(f"/student/targets/{other}/school-forms/1/fill").status_code == 404
    assert client.get(f"/student/targets/{ntub}/school-forms/3/fill").status_code == 404
    page = client.get(f"/student/targets/{ntub}").get_data(as_text=True)
    assert page.count("線上填這張表") == 2 and "打開學校的空白表" not in page and "帶入我的資料" not in page      # 表 A、表 B
    assert "線上填這張表" not in client.get(f"/student/targets/{other}").get_data(as_text=True)
    assert app.test_client().get(url(app)).status_code in (302, 401, 403)


def test_other_school_with_the_same_form_name_does_not_get_ntub_layout(app):
    with app.app_context():
        program = AdmissionProgram.query.filter_by(program_code="999001").one()
        program.required_form_rows = [AdmissionRequiredForm(label="自我推薦摘要表", download_url="https://www.example.edu.tw/a")]
        db.session.commit()
        other = program.id
    assert login(app).get(f"/student/targets/{other}/school-forms/1/fill").status_code == 404


def test_missing_counts_what_is_left():
    empty = school_form_answers.clean(school_form_answers.read({}))
    assert school_form_answers.missing(empty) == ["個人特質", "修課紀錄", "課程學習成果", "多元表現"]
    assert school_form_answers.missing(school_form_answers.clean(school_form_answers.read(ANSWERS))) == []


@pytest.mark.parametrize("width", [375, 1280])
def test_browser_counts_down_and_reminds_form_b(app, browser, width):  # noqa: F811
    with open_page(browser, login(app), url(app), width=width, height=800) as page:
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page.inner_text("[data-sf-left]").startswith("還有 4 格要填")
        page.fill("[name=traits]", "做事有始有終")
        assert page.inner_text("[data-sf-left]").startswith("還有 3 格要填")
        page.fill("[name=project_1_title]", "失物招領網站")
        assert page.inner_text("[data-sf-left]").startswith("還有 4 格要填")     # 有名稱就要補簡述、個人或小組
        assert not page.is_visible("[data-sf-team]")
        page.check("[name=project_1_done_by][value=team]")
        assert page.is_visible("[data-sf-team]") and page.inner_text("[data-sf-saved]") == "還沒儲存"
        # 字體和大小照學校原檔：內文 12 級、表名 16 級、備註 11 級、紅字 13 級、「表 A」18 級（1 級＝4/3 像素）
        sizes = page.evaluate("""() => ['.sf-blank', '.sf-text', '.sf-table h3', '.sf-title', '.sf-note', '.sf-red', '.sf-tag'].map((s) => {
            const css = getComputedStyle(document.querySelector(s)); return [Math.round(parseFloat(css.fontSize) * 3) / 4, css.fontFamily.includes('標楷體')]; })""")
        assert sizes == [[12, True], [12, True], [12, True], [16, True], [11, True], [13, True], [18, True]]
