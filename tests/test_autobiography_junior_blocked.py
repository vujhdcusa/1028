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


def test_junior_start_buttons_look_the_same_and_say_when(app):
    """11-26：還沒開放時三個開始方式一致（都不能按、都寫「開放後可用」），貼上不能再點開。"""
    _set_grade(app, 3)
    client = login(app)
    choose_target(app, client)
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)
    start = html.split('data-bio-start-band', 1)[1].split("</section>", 1)[0]
    assert "bio-start--locked" in html
    assert start.count("開放後可用") == 3
    assert "data-bio-start-paste" not in start and 'name="pasted"' not in start


def test_senior_can_still_open_paste(app):
    _set_grade(app, 5)
    client = login(app)
    choose_target(app, client)
    html = client.get(f"/student/autobiography?program_id={program(app)}").get_data(as_text=True)
    assert "bio-start--locked" not in html and "data-bio-start-paste" in html and "開放後可用" not in html
