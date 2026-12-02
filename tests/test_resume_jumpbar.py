"""12-02 使用者：實習履歷頁整份要一直往下捲 → 紙上方黏一列頁面切換鈕（封面…缺曠紀錄），點了跳到那頁。資料僅為合成資料。"""
from tests.test_cloud_storage_routes import login, make_app


def test_internship_resume_has_sticky_page_jumpbar(tmp_path):
    page = login(make_app(tmp_path)).get("/student/internship-resume").get_data(as_text=True)
    assert 'data-rz-jumpbar' in page and "js/resume-pagebar.js" in page and "css/resume-pagebar.css" in page
    assert page.index("data-rz-jumpbar") < page.index('data-focus-page="basic"')  # 在第一頁上面
    css = open("app/static/css/resume-pagebar.css", encoding="utf-8").read()
    assert "position: sticky" in css and ".rz-pagebar" not in css  # 不能撞到既有的每頁勾選列 .rz-pagebar
    js = open("app/static/js/resume-pagebar.js", encoding="utf-8").read()
    assert 'querySelectorAll(".rz-page[data-focus-page]")' in js and "aria-current" in js
