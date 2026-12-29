"""報告當天很多人同時使用時才會出現的問題（2026-12-02 最後走查）。僅為測試資料。"""
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import StudentProfile, User
from app.services.journey_service import academic_year_of


@pytest.fixture
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path / "up")})
    with app.app_context():
        db.create_all()
        year = academic_year_of(date.today())
        for index in range(6):  # 僅為測試資料
            user = User(username=f"s{index}", display_name=f"測試學生{index}", role="student")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=f"T{index}", class_name="甲班",
                                          admission_year=year - 2))
        db.session.commit()
        yield app


def test_all_students_list_reads_curriculum_once(app, monkeypatch):
    """全年級學生名單：修業科目表全科共用一份，不要每位學生重讀一次（380 人時一頁要 1.7 秒，多人同時開會拖慢全站）。"""
    from app.services import chief_student_view, graduation_check_service
    calls = []
    original = graduation_check_service.load_curriculum

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(graduation_check_service, "load_curriculum", counting)
    with app.app_context():
        rows = chief_student_view.summaries()
    assert len(rows) == 6
    assert len(calls) <= 1


# ---------- 公開網址（ngrok）進來的人不能全部算成同一台電腦 ----------

def _via_tunnel(client, path, username, password, visitor_ip):
    """模擬經公開網址進來：伺服器看到的來源是本機的通道程式，真正的來源在 X-Forwarded-For 最後一段。"""
    return client.post(path, data={"username": username, "password": password},
                       headers={"X-Forwarded-For": visitor_ip})


@pytest.mark.real_login_routes
def test_public_visitors_wrong_passwords_do_not_block_everyone():
    """30 位觀眾各打錯一次密碼，原本整個公開網址（連伺服器電腦自己）都被擋 15 分鐘。"""
    from tests.test_login_portals import logged_in_role, make_app, post_login
    app = make_app()
    with app.app_context():
        for index in range(30):
            visitor = app.test_client()
            assert _via_tunnel(visitor, "/login", "stu", "wrong", f"198.51.100.{index + 1}").status_code == 401
        newcomer = app.test_client()  # 第 31 位觀眾，密碼正確
        response = _via_tunnel(newcomer, "/login", "stu", "pw", "198.51.100.200")
        assert response.status_code == 302 and logged_in_role(newcomer) == "student"
        presenter = app.test_client()  # 伺服器電腦上直接開（報告的人）
        assert post_login(presenter, "/login", "stu").status_code == 302


@pytest.mark.real_login_routes
def test_one_public_visitor_is_still_blocked_after_many_failures():
    """同一位觀眾猜 30 次照樣擋；假造前面幾段 X-Forwarded-For 也沒用（只看通道加的最後一段）。"""
    from tests.test_login_portals import make_app
    app = make_app()
    with app.app_context():
        attacker = app.test_client()
        for index in range(30):
            forged = f"10.0.0.{index + 1}, 198.51.100.9"
            assert _via_tunnel(attacker, "/login", "stu", "wrong", forged).status_code == 401
        blocked = _via_tunnel(attacker, "/login", "stu", "pw", "10.9.9.9, 198.51.100.9")
        assert blocked.status_code == 429 and "這台電腦" in blocked.get_data(as_text=True)


# ---------- 公開的示範帳號：觀眾不能把密碼改掉 ----------

@pytest.mark.real_login_routes
def test_public_visitor_cannot_change_demo_account_password():
    """示範帳號密碼公開、很多人同時用；有人改掉密碼，其他人（含報告的人）全部被登出、再也登不進來。"""
    from tests.test_login_portals import make_app, post_login
    app = make_app()
    form = {"current_password": "pw", "new_password": "Changed#2026xy", "confirm_password": "Changed#2026xy"}
    with app.app_context():
        visitor = app.test_client()
        tunnel = {"X-Forwarded-For": "198.51.100.5"}
        assert visitor.post("/login", data={"username": "stu", "password": "pw"}, headers=tunnel).status_code == 302
        blocked = visitor.post("/account/password", data=form, headers=tunnel)
        assert blocked.status_code == 403
        assert "示範帳號" in blocked.get_data(as_text=True)
        assert User.query.filter_by(username="stu").first().check_password("pw")
        # 伺服器電腦上直接開（報告的人要示範修改密碼）照常可以改
        presenter = app.test_client()
        assert post_login(presenter, "/login", "stu").status_code == 302
        assert presenter.post("/account/password", data=form).status_code == 200
        assert User.query.filter_by(username="stu").first().check_password("Changed#2026xy")


# ---------- 靜態檔快取與壓縮：每頁約 52 個靜態檔，不要每次換頁都重新向伺服器確認 ----------

def test_versioned_static_files_are_cached_by_the_browser(app):
    client = app.test_client()
    page = client.get("/login").get_data(as_text=True)
    import re
    css = re.search(r'href="(/static/css/[^"]+\?v=\d+)"', page).group(1)
    response = client.get(css)
    assert response.status_code == 200
    assert "max-age=31536000" in response.headers["Cache-Control"]  # 網址帶版本，檔案一改網址就變，可以放心留
    plain = client.get("/static/img/mis-icon-32.png")  # 沒有版本參數的圖片只留一小時
    assert plain.status_code == 200 and "max-age=3600" in plain.headers["Cache-Control"]


def test_text_responses_are_gzipped_when_the_browser_accepts_it(app):
    import gzip
    client = app.test_client()
    normal = client.get("/login")
    assert "Content-Encoding" not in normal.headers  # 沒說能解壓縮的照舊
    packed = client.get("/login", headers={"Accept-Encoding": "gzip, deflate"})
    assert packed.headers.get("Content-Encoding") == "gzip" and "Accept-Encoding" in packed.headers.get("Vary", "")
    assert gzip.decompress(packed.get_data()) == normal.get_data() or b"csrf_token" in gzip.decompress(packed.get_data())
    assert len(packed.get_data()) < len(normal.get_data()) / 2
    image = client.get("/static/img/mis-icon-32.png", headers={"Accept-Encoding": "gzip"})
    assert "Content-Encoding" not in image.headers  # 圖片本來就壓過，不再壓


# ---------- 統計暫存到期時，很多人同時開只算一次 ----------

def test_meeting_stats_computed_once_when_many_open_together(app, monkeypatch):
    """站剛重開或 2 分鐘暫存到期時，11 位主任、科助同時開工作台，原本各自重算一次（實測互相卡到 47 秒）。"""
    import threading
    import time
    from app.services import meeting_stats
    calls = []

    def slow(*args, **kwargs):
        calls.append(1)
        time.sleep(0.2)
        return [{"grade": 1, "reasons": []}]

    monkeypatch.setattr(meeting_stats, "_collect_now", slow)
    monkeypatch.setattr(meeting_stats, "_FACTS_CACHE", {})
    app.testing = False  # 測試時預設不留暫存，這裡要測的就是暫存
    results = []

    def worker():
        with app.app_context():
            results.append(meeting_stats._collect(True))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 8 and all(r == [{"grade": 1, "reasons": []}] for r in results)
    assert len(calls) == 1
