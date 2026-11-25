"""專五以前：寫自傳頁可以先看題目，但所有儲存按鈕都停用，按下才不會被 403 擋。（僅為測試資料）"""
from tests.test_autobiography import app, choose_target, login, program  # noqa: F401
from tests.test_autobiography import _set_grade


def test_junior_cannot_press_any_save_button(app):
    _set_grade(app, 3)
    client = login(app)
    choose_target(app, client)
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)
    for marker in ('data-bio-start="sample"', 'data-bio-start="blank"', "data-bio-manual", "data-step-submit"):
        button = html.split(marker, 1)[1].split(">", 1)[0]
        assert "disabled" in button, marker
    assert "專五開放生成自傳" in html


def test_senior_buttons_are_enabled(app):
    _set_grade(app, 5)
    client = login(app)
    choose_target(app, client)
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)
    for marker in ('data-bio-start="sample"', 'data-bio-start="blank"', "data-bio-manual", "data-step-submit"):
        assert "disabled" not in html.split(marker, 1)[1].split(">", 1)[0], marker
