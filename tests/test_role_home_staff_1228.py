"""主任、科助首頁由上到下放什麼（2026-12-28 定案第二版）。（僅為測試資料）

只驗畫面：最上面一行字、各塊標題與順序、連結。不連線、不呼叫外部服務。
"""
import re

from app.extensions import db
from app.models import StudentProfile, TransferCreditRecord, User
from tests.helpers_staff_app import client_for, staff_app

CHIEF_TITLES = ["有幾位學生要特別注意？", "自傳與實習履歷", "升學放榜", "各年級預警與證照取得人數"]
ASSISTANT_TITLES = ["轉學轉科有新案件嗎？", "放榜回報與升學名冊", "各年級預警與證照取得人數"]


def home(app, username):
    html = client_for(app, username).get("/staff/dashboard").get_data(as_text=True)
    return html.split("<main", 1)[1].split("</main>", 1)[0]


def titles(main):
    return re.findall(r'<h2 id="home-[a-z]+-title">(.*?)</h2>', main)


def links(main, group):
    part = re.search(r'data-home-group="%s">(.*?)</(?:dd|div)>' % group, main, re.S).group(1)
    return re.findall(r'<a href="([^"]+)">(.*?)</a>', part)


def test_chief_home_order_titles_and_links(tmp_path):
    main = home(staff_app(tmp_path), "staff")

    assert "主任：看全科學生，誰要注意、寫得如何、升學結果" in main
    assert titles(main) == CHIEF_TITLES
    # 兩個人數各自連到名單
    assert len(re.findall(r'href="/staff/students\?status=[a-z]+"[^>]*data-staff-attention', main)) == 2
    assert 'href="/staff/students">看全年級學生，點學生讀自傳與實習履歷</a>' in main
    assert 'href="/staff/admission-results">看升學統計（回報人數、各校錄取）</a>' in main
    # 「今天有幾件」提醒行在四塊下面、最下面的連結上面
    assert main.index("home-chart-title") < main.index("data-today") < main.index("data-home-links")
    assert [text for _href, text in links(main, "students")] == ["年級總覽", "達成率與預警", "學期回顧"]
    assert links(main, "changes") == [("/staff/transfer-students", "轉學生"), ("/staff/transfer-reviews", "轉科案件")]
    assert [text for _href, text in links(main, "office")] == ["導師班級", "科助權限", "導師權限", "發布公告", "操作紀錄"]
    bottom = main.split("data-home-links", 1)[1]
    assert "表單管理" not in bottom  # 表單管理留在左邊選單
    assert "<details" not in main


def test_assistant_home_order_titles_and_links(tmp_path):
    app = staff_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="other").one()
        db.session.add(TransferCreditRecord(student_id=student.id, status="submitted"))
        db.session.commit()
    main = home(app, "assistant")

    assert "科助：辦科務，轉學轉科、催放榜、下載名冊" in main
    assert titles(main) == ASSISTANT_TITLES
    assert re.search(r'data-home-count="credit"><span>轉學抵免待確認</span><strong>1 件</strong>', main)
    assert re.search(r'href="/staff/transfer-reviews" data-home-count="review"><span>轉科案件</span><strong>0 件</strong>', main)
    assert 'href="/staff/admission-results">進去看：幾人已回報、誰還沒、下載升學名冊</a>' in main
    assert [text for _href, text in links(main, "assistant")] == [
        "全年級學生（看不到自傳與履歷）", "年級總覽", "達成率與預警", "轉學生", "轉科案件", "發布公告", "表單管理", "操作紀錄", "行事曆"]
    assert "data-today" not in main  # 件數已經在第一塊，不重複列
    assert "<details" not in main


def test_empty_data_every_block_has_a_sentence(tmp_path):
    """沒有待辦、沒有學生資料可畫圖時，每一塊都有一句白話，不留空白。"""
    app = staff_app(tmp_path)
    with app.app_context():
        StudentProfile.query.delete()  # 學生沒有班級年級資料，統計圖就沒有東西可畫
        db.session.commit()
    chief, assistant = home(app, "staff"), home(app, "assistant")

    assert "目前還沒有學生資料" in chief and "目前還沒有學生資料" in assistant
    assert "今天沒有要處理的事" in chief
    assert chief.count("目前沒有這樣的學生") == 2
    assert "目前沒有等你核對的轉科案件" in assistant and "目前沒有等你確認的轉學抵免" in assistant


def _main_links(main):
    return [href for href in re.findall(r'href="([^"#]+)"', main) if href.startswith("/") and not href.startswith("/static")]


def test_every_home_link_opens_for_that_role(tmp_path):
    """首頁上每一個連結，該角色都打得開（回 200），沒有壞連結。"""
    app = staff_app(tmp_path)
    for username in ("staff", "assistant"):
        client = client_for(app, username)
        hrefs = _main_links(home(app, username))
        assert len(hrefs) >= 8, username
        for href in hrefs:
            assert client.get(href).status_code == 200, (username, href)


def test_assistant_links_follow_permissions(tmp_path):
    """主任把科助的權限關掉後，首頁不放打不開的連結，改成一句說明；剩下的連結仍然都打得開。"""
    from app.services import assistant_permissions
    app = staff_app(tmp_path)
    with app.app_context():
        chief = User.query.filter_by(username="staff").one()
        assistant_permissions.save(chief, {key: False for key in assistant_permissions.KEYS})
        db.session.commit()
    main = home(app, "assistant")

    assert titles(main) == ASSISTANT_TITLES
    assert "這一項沒有開給你，要看放榜回報請找主任。" in main
    assert "統計圖沒有開給你，要看請找主任。" in main
    assert 'href="/staff/transfer-reviews"' not in main and "/staff/admission-results" not in main
    assert "/staff/students" not in main and "/staff/meeting" not in main and "/grade-overview" not in main
    client = client_for(app, "assistant")
    for href in _main_links(main):
        assert client.get(href).status_code == 200, href


def test_student_cannot_open_staff_home(tmp_path):
    """學生直接打主任、科辦工作台的網址進不去（被帶回自己的首頁或擋下）。"""
    response = client_for(staff_app(tmp_path), "stu").get("/staff/dashboard")
    assert response.status_code in (302, 403)
    assert 'data-role-home' not in response.get_data(as_text=True)


def _menu_calls(app, username, monkeypatch_calls):
    """開一次首頁，數「左邊選單那一套權限判斷」被叫了幾次。"""
    real = app.jinja_env.globals["staff_nav_groups"]

    def counted(user):
        monkeypatch_calls.append(user.username)
        return real(user)

    app.jinja_env.globals["staff_nav_groups"] = counted
    try:
        assert client_for(app, username).get("/staff/dashboard").status_code == 200
    finally:
        app.jinja_env.globals["staff_nav_groups"] = real
    return len(monkeypatch_calls)


def test_chief_home_does_not_ask_the_menu_again(tmp_path):
    """主任每一項都能開，首頁的連結直接列：選單的權限判斷只有側欄自己那一次，首頁不多跑一輪。
    科助的項目主任可以關，首頁要照同一份判斷，所以多一次（側欄一次、首頁一次）。"""
    app = staff_app(tmp_path)
    assert _menu_calls(app, "staff", []) <= 1
    assert _menu_calls(app, "assistant", []) <= 2


def test_home_tour_sentence_is_short():
    """導覽句上限 30 字（全站規定，見 test_tour_specific_pages）。"""
    text = open("app/templates/dashboard.html", encoding="utf-8").read()
    staff_part = text.split('{% elif user.role == "staff" %}', 1)[1]
    for sentence in re.findall(r'data-tour="([^"]*)"', staff_part):
        assert len(sentence) <= 30, sentence
