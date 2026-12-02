"""忘記密碼：信箱驗證碼重設（使用者 2026-12-02 定案）。帳號、信箱、密碼都僅為測試資料。

不真的寄信：email_notify.deliver 換成假的收信匣；有一個測試走到 smtplib 但換成假的 SMTP 類別。
時間用假時鐘控制（10 分鐘過期、60 秒、1 小時上限）。
"""
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, PasswordResetCode, StudentProfile, User
from app.services import email_notify
from app.services import password_reset as reset

OLD = "oldpass1234"
NEW = "Garden2026walk"
SCHOOL = "111534999@stu.example.edu.tw"   # 僅為測試資料
BACKUP = "fake.backup@example.com"        # 僅為測試資料


class Clock:
    def __init__(self):
        self.now = 1_900_000_000.0

    def time(self):
        return self.now

    def utc(self):
        return datetime.fromtimestamp(self.now, timezone.utc).replace(tzinfo=None)

    def tick(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(reset, "time", SimpleNamespace(time=c.time))
    monkeypatch.setattr(reset, "_now", c.utc)
    return c


@pytest.fixture
def outbox(monkeypatch):
    mails = []

    def fake_deliver(address, subject, body, attachments=(), user_id=None):
        mails.append(SimpleNamespace(to=address, subject=subject, body=body))
        return "sent"

    monkeypatch.setattr(email_notify, "deliver", fake_deliver)
    return mails


def make_app(**extra):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "WTF_CSRF_ENABLED": False, "TWO_FACTOR_REQUIRED": False, **extra})
    with app.app_context():
        db.create_all()

        def add(username, role, email=None, backup=None, verified=False):
            user = User(username=username, display_name="測試帳號（僅為測試資料）", role=role, email=email,
                        backup_email=backup, backup_email_verified_at=datetime(2026, 12, 1) if verified else None)
            user.set_password(OLD)
            db.session.add(user)
            db.session.flush()
            if role == "student":
                db.session.add(StudentProfile(user_id=user.id, student_no=username, class_name="資五甲"))
            return user

        add("111534999", "student", SCHOOL, BACKUP, verified=True)   # 學校信箱＋已驗證備用信箱
        add("111534998", "student", None, BACKUP, verified=True)     # 只有已驗證備用信箱
        add("111534997", "student", SCHOOL.replace("999", "997"), BACKUP, verified=False)  # 備用信箱未驗證
        add("111534996", "student", None, None)                      # 兩個都沒有
        add("admin", "admin", "admin@example.edu.tw")
        db.session.commit()
    return app


def ask(client, username="111534999"):
    return client.post("/forgot-password", data={"username": username})


def code_of(mail):
    return re.search(r"驗證碼是：(\d{6})", mail.body).group(1)


def enter(client, code):
    return client.post("/forgot-password/code", data={"code": code})


def full_reset(client, outbox, username="111534999"):
    ask(client, username)
    assert enter(client, code_of(outbox[-1])).status_code == 302
    return client.post("/forgot-password/new", data={"new_password": NEW, "confirm_password": NEW})


def test_login_page_links_to_forgot_page():
    app = make_app()
    page = app.test_client().get("/login").get_data(as_text=True)
    assert 'href="/forgot-password"' in page and "忘記密碼？" in page


def test_send_to_school_email_masked(clock, outbox):
    app = make_app()
    client = app.test_client()
    response = ask(client)
    assert response.status_code == 302 and response.headers["Location"].endswith("/forgot-password/code")
    assert len(outbox) == 1 and outbox[0].to == SCHOOL
    assert "10 分鐘" in outbox[0].body and "不是你本人申請" in outbox[0].body
    page = client.get("/forgot-password/code").get_data(as_text=True)
    assert "1***9@stu.example.edu.tw" in page and SCHOOL not in page
    assert "如果帳號正確，驗證碼已寄到" in page


def test_backup_channel_sends_new_code_and_old_one_dies(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    first = code_of(outbox[-1])
    clock.tick(61)
    response = client.post("/forgot-password/backup")
    assert response.status_code == 302
    assert outbox[-1].to == BACKUP
    second = code_of(outbox[-1])
    if first != second:
        assert enter(client, first).status_code == 400  # 舊的作廢
    assert enter(client, second).status_code == 302


def test_no_school_email_goes_straight_to_backup(clock, outbox):
    app = make_app()
    ask(app.test_client(), "111534998")
    assert [m.to for m in outbox] == [BACKUP]


def test_unverified_backup_is_not_used(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client, "111534997")
    assert len(outbox) == 1 and outbox[0].to != BACKUP
    clock.tick(61)
    response = client.post("/forgot-password/backup")
    assert len(outbox) == 1  # 備用信箱沒驗證，不寄
    # 12-03 使用者：不能像寄出去一樣，要直接說明
    assert response.status_code == 400 and "沒有驗證過的備用信箱" in response.get_data(as_text=True)


def test_neither_address_sends_nothing_but_same_screen(clock, outbox):
    app = make_app()
    client = app.test_client()
    response = ask(client, "111534996")
    assert response.status_code == 302 and outbox == []
    page = client.get("/forgot-password/code").get_data(as_text=True)
    assert "如果帳號正確，驗證碼已寄到" in page and "1***6@stu.ukn.edu.tw" in page


def _screen(client, username):
    response = ask(client, username)
    page = client.get("/forgot-password/code").get_data(as_text=True)
    card = page.split('class="auth__card"', 1)[1].split("</section>", 1)[0]
    card = re.sub(r'name="csrf_token" value="[^"]*"', "", card)  # 每個瀏覽器不同
    return response.status_code, response.headers.get("Location"), re.sub(r"<b>[^<]*@[^<]*</b>", "<b>MASK</b>", card)


def test_admin_gets_same_screen_no_code_and_audit(clock, outbox):
    app = make_app()
    admin_screen = _screen(app.test_client(), "admin")
    plain_screen = _screen(app.test_client(), "111534996")  # 存在、沒有任何信箱的一般帳號
    assert outbox == []
    assert admin_screen == plain_screen
    with app.app_context():
        assert AuditLog.query.filter_by(action="password_reset.admin_blocked").count() == 1
        assert PasswordResetCode.query.count() == 0
    # 管理員真的信箱不會出現在畫面
    assert "admin@example" not in app.test_client().get("/forgot-password").get_data(as_text=True)


def test_unknown_account_is_told_no_such_account(clock, outbox):
    """12-03 使用者：系統裡沒有的帳號要直接說查不到，不能一路走到「改寄備用信箱」。"""
    app = make_app()
    client = app.test_client()
    response = ask(client, "123456789")
    page = response.get_data(as_text=True)
    assert response.status_code == 404 and "系統裡沒有這個帳號的資料" in page and outbox == []
    assert 'name="username"' in page  # 留在輸入帳號那一步
    for path in ("/forgot-password/code", "/forgot-password/backup"):
        assert client.get(path).headers["Location"].endswith("/forgot-password")
    assert client.post("/forgot-password/backup").headers["Location"].endswith("/forgot-password")
    with app.app_context():
        assert PasswordResetCode.query.count() == 0
        assert AuditLog.query.filter_by(action="password_reset.request").count() == 1


def test_code_expires_after_10_minutes(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    code = code_of(outbox[-1])
    clock.tick(10 * 60 + 1)
    response = enter(client, code)
    assert response.status_code == 400 and "不正確或已過期" in response.get_data(as_text=True)


def test_five_wrong_codes_kill_the_code(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    code = code_of(outbox[-1])
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(4):
        assert enter(client, wrong).status_code == 400
    assert enter(client, wrong).status_code == 429
    response = enter(client, code)
    assert response.status_code == 429 and "作廢" in response.get_data(as_text=True)
    with app.app_context():
        row = PasswordResetCode.query.one()
        assert row.revoked_at is not None and row.attempts == 5
    # 換一個瀏覽器也不能用這組
    other = app.test_client()
    with other.session_transaction() as s:
        s[reset.SESSION_KEY] = {"u": "111534999", "sent": [], "fails": 0}
    assert enter(other, code).status_code == 400


def test_resend_within_60_seconds_blocked(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    clock.tick(30)
    response = client.post("/forgot-password/resend")
    assert response.status_code == 429 and "秒再重寄" in response.get_data(as_text=True)
    assert len(outbox) == 1
    # 換一個瀏覽器也擋（看資料庫）
    clock.tick(1)
    assert ask(app.test_client()).status_code == 429
    clock.tick(30)
    assert client.post("/forgot-password/resend").status_code == 302 and len(outbox) == 2


def test_hourly_limit_five(clock, outbox):
    app = make_app()
    client = app.test_client()
    for _ in range(5):
        assert ask(client).status_code == 302
        clock.tick(61)
    response = ask(client)
    assert response.status_code == 429 and "1 小時內" in response.get_data(as_text=True)
    assert len(outbox) == 5
    assert ask(app.test_client()).status_code == 429  # 換瀏覽器也一樣
    clock.tick(3600)
    assert ask(client).status_code == 302 and len(outbox) == 6


def test_code_only_once(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    code = code_of(outbox[-1])
    assert enter(client, code).status_code == 302
    other = app.test_client()
    with other.session_transaction() as s:
        s[reset.SESSION_KEY] = {"u": "111534999", "sent": [], "fails": 0}
    assert enter(other, code).status_code == 400


def test_new_password_rules_shared(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    enter(client, code_of(outbox[-1]))
    page = client.post("/forgot-password/new", data={"new_password": "short1", "confirm_password": "short1"})
    assert page.status_code == 400 and "至少要 10 個字元" in page.get_data(as_text=True)
    page = client.post("/forgot-password/new", data={"new_password": "ab111534999x", "confirm_password": "ab111534999x"})
    assert "不能包含帳號或學號" in page.get_data(as_text=True)
    page = client.post("/forgot-password/new", data={"new_password": NEW, "confirm_password": NEW + "x"})
    assert "兩次輸入的新密碼不一樣" in page.get_data(as_text=True)
    done = client.post("/forgot-password/new", data={"new_password": NEW, "confirm_password": NEW})
    assert done.status_code == 200 and "data-forgot-done" in done.get_data(as_text=True)
    assert app.test_client().post("/login", data={"username": "111534999", "password": NEW}).status_code == 302
    assert app.test_client().post("/login", data={"username": "111534999", "password": OLD}).status_code == 401
    # 改完這次流程結束，不能再改一次
    assert client.get("/forgot-password/new").status_code == 400


def test_other_sessions_logged_out(clock, outbox):
    app = make_app()
    logged_in = app.test_client()
    assert logged_in.post("/login", data={"username": "111534999", "password": OLD}).status_code == 302
    assert logged_in.get("/account/password").status_code == 200
    full_reset(app.test_client(), outbox)
    assert logged_in.get("/account/password").status_code != 200


def test_password_changed_notice_to_school_and_verified_backup(clock, outbox):
    app = make_app()
    full_reset(app.test_client(), outbox)
    notices = [m for m in outbox if m.subject == reset.NOTICE_SUBJECT]
    assert sorted(m.to for m in notices) == sorted([SCHOOL, BACKUP])
    assert "不是你本人" in notices[0].body and "系統管理員" in notices[0].body
    assert "測試帳號" not in notices[0].body  # 不放姓名


def test_database_has_no_plain_code(clock, outbox):
    app = make_app()
    ask(app.test_client())
    code = code_of(outbox[-1])
    with app.app_context():
        row = PasswordResetCode.query.one()
        assert code not in (row.code_hash, row.salt) and len(row.salt) == 32 and len(row.code_hash) == 64
        raw = db.session.execute(db.text("SELECT * FROM password_reset_codes")).fetchall()
        assert all(code not in str(value) for value in raw[0])


def test_audit_never_contains_code_or_password(clock, outbox, caplog):
    app = make_app()
    client = app.test_client()
    ask(client)
    enter(client, "000001")
    full_reset_client = client
    clock.tick(61)
    ask(full_reset_client)
    code = code_of(outbox[-1])
    enter(full_reset_client, code)
    full_reset_client.post("/forgot-password/new", data={"new_password": NEW, "confirm_password": NEW})
    with app.app_context():
        logs = AuditLog.query.filter(AuditLog.action.like("password_reset.%")).all()
        actions = {log.action for log in logs}
        assert {"password_reset.code_sent", "password_reset.code_wrong", "password_reset.code_ok",
                "password_reset.done", "password_reset.notice_sent"} <= actions
        dump = " ".join(f"{log.action} {log.detail_json}" for log in logs)
    for secret in (code, NEW, SCHOOL, BACKUP, "111534999"):
        assert secret not in dump
        assert secret not in caplog.text


def test_demo_outbox_writes_file_and_never_calls_smtp(clock, tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(email_notify, "deliver", lambda *a, **k: called.append(1) or "sent")
    app = make_app(PASSWORD_RESET_DEMO_OUTBOX=True, PASSWORD_RESET_OUTBOX_DIR=str(tmp_path))
    client = app.test_client()
    ask(client)
    files = list(tmp_path.glob("*.txt"))
    assert called == [] and len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert f"收件人：{SCHOOL}" in text and f"主旨：{reset.CODE_SUBJECT}" in text
    code = re.search(r"驗證碼是：(\d{6})", text).group(1)
    assert enter(client, code).status_code == 302


def test_demo_outbox_ignored_in_production(tmp_path):
    app = make_app(PASSWORD_RESET_DEMO_OUTBOX=True, PASSWORD_RESET_OUTBOX_DIR=str(tmp_path), FLASK_ENV="production")
    with app.app_context():
        assert reset.outbox_enabled() is False


def test_public_demo_script_forces_outbox_off():
    from pathlib import Path
    text = Path(__file__).resolve().parents[1].joinpath("scripts", "run_public_demo.py").read_text(encoding="utf-8")
    assert 'os.environ["PASSWORD_RESET_DEMO_OUTBOX"] = "0"' in text


def test_demo_site_does_not_send_real_mail_by_default(clock, outbox):
    app = make_app(DEMO_ACCOUNTS=[{"role": "student"}])
    ask(app.test_client())
    assert outbox == []  # 展示站預設不真的寄
    app = make_app(DEMO_ACCOUNTS=[{"role": "student"}], PASSWORD_RESET_REAL_MAIL_ON_DEMO=True)
    ask(app.test_client())
    assert len(outbox) == 1


def test_real_path_uses_smtp_settings_with_fake_server(clock, monkeypatch):
    """走到 smtplib，但 SMTP 換成假的類別，不連網路。"""
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host, self.port = host, port

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr(email_notify.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(email_notify, "smtp_ready", lambda: True)
    app = make_app(MAIL_SMTP_HOST="smtp.invalid", MAIL_SENDER="noreply@example.edu.tw",
                   MAIL_SMTP_USER="", MAIL_SMTP_PASSWORD="", MAIL_RETRIES=0)
    ask(app.test_client())
    assert len(sent) == 1 and sent[0]["To"] == SCHOOL and sent[0]["Subject"] == reset.CODE_SUBJECT


def test_migration_creates_and_removes_reset_table(tmp_path):
    from sqlalchemy import inspect
    path = tmp_path / "reset-migration.db"
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}", "TESTING": True})
    runner = app.test_cli_runner()
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
    with app.app_context():
        columns = {c["name"] for c in inspect(db.engine).get_columns("password_reset_codes")}
        assert {"user_id", "channel", "salt", "code_hash", "attempts", "expires_at", "used_at", "revoked_at"} <= columns
        assert "code" not in columns
        db.engine.dispose()
    assert runner.invoke(args=["db", "downgrade", "k20261202a01"]).exit_code == 0
    with app.app_context():
        assert "password_reset_codes" not in inspect(db.engine).get_table_names()
        db.engine.dispose()


def test_wrong_code_after_backup_keeps_backup_wording(clock, outbox):
    app = make_app()
    client = app.test_client()
    ask(client)
    clock.tick(61)
    client.post("/forgot-password/backup")
    page = enter(client, "000000" if code_of(outbox[-1]) != "000000" else "111111").get_data(as_text=True)
    assert 'data-forgot-sent="backup"' in page and "data-forgot-backup-link" not in page


def test_key_text_not_folded_into_help_tip():
    app = make_app()
    assert 'class="auth__card" data-no-tip' in app.test_client().get("/forgot-password").get_data(as_text=True)
