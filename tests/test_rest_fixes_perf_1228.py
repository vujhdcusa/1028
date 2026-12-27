"""12-28 大測試效能組（L-01～L-06）的測試。帳號、學號、校系都是假資料（僅為測試資料）。"""
import importlib.util
import threading
import time
from pathlib import Path

import pytest

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequirementItem, StudentProfile, User
from app.services import chief_student_view as view
from tests.test_bigtest_fixes_b0_1228 import admin_client, cards, make_app

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("demo_request_gate", ROOT / "scripts" / "demo_request_gate.py")
gate_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate_module)


class Site:
    """假網站：記下同時有幾個請求在裡面；/slow 開頭的網址等到放行才回。"""

    def __init__(self):
        self.lock, self.inside, self.most = threading.Lock(), 0, 0
        self.release = threading.Event()

    def __call__(self, environ, start_response):
        with self.lock:
            self.inside += 1
            self.most = max(self.most, self.inside)
        try:
            if "slow" in environ["PATH_INFO"]:
                self.release.wait(10)
            else:
                time.sleep(0.02)
            if "broken" in environ["PATH_INFO"]:
                raise RuntimeError("測試用的錯誤")
        finally:
            with self.lock:
                self.inside -= 1
        start_response("200 OK", [])
        return [b"ok"]


def ask(gate, path="/page", method="GET"):
    said = []
    body = b"".join(gate({"REQUEST_METHOD": method, "PATH_INFO": path}, lambda status, headers: said.append(status)))
    return said[0][:3], body


def in_background(gate, count, path, method="GET"):
    threads = [threading.Thread(target=ask, args=(gate, path, method), daemon=True) for _ in range(count)]
    for thread in threads:
        thread.start()
    time.sleep(0.1)
    return threads


# ---- L-01、L-02、L-04、L-05：同時開網頁的請求數

def test_l01_pages_never_run_more_than_the_limit_at_once_and_all_get_answered():
    site = Site()
    gate = gate_module.RequestGate(site, limit=2)
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(ask(gate)[0])) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert answers == ["200"] * 20 and site.most <= 2
    assert not gate._active and not gate._lent and not gate._line       # 名額全部還回來


def test_l01_zero_means_no_limit():
    site = Site()
    gate = gate_module.RequestGate(site, limit=0)
    threads = in_background(gate, 8, "/slow")
    assert site.inside == 8
    site.release.set()
    [thread.join(5) for thread in threads]


@pytest.mark.parametrize("method,path", [
    ("GET", "/static/css/design-system.css"), ("GET", "/favicon.ico"), ("GET", "/staff/meeting/export.xlsx"),
    ("GET", "/admin/schools/export/schools.csv"), ("GET", "/student/targets/3/package.zip"),
    ("GET", "/student/learning-profile/outputs/9/docx"), ("GET", "/student/learning-profile/documents/5/status"),
    ("GET", "/student/package-uploads/7/view"), ("GET", "/forms/2/download"),
    ("POST", "/student/learning-profile/documents"), ("POST", "/login"), ("POST", "/student/autobiography/generate")])
def test_l01_files_uploads_exports_never_wait_in_line(method, path):
    site = Site()
    gate = gate_module.RequestGate(site, limit=1, wait_seconds=0.2, long_seconds=60)
    threads = in_background(gate, 1, "/slow")            # 名額已經被佔住
    assert ask(gate, path, method)[0] == "200"
    site.release.set()
    [thread.join(5) for thread in threads]


@pytest.mark.parametrize("path", ["/student/dashboard", "/student/files", "/staff/students", "/student/portfolio-view/3",
                                  "/student/learning-profile/upload", "/login", "/"])
def test_l01_ordinary_pages_do_wait_in_line(path):
    assert gate_module.skips_line("GET", path) is False


def test_l01_many_slow_uploads_do_not_block_pages():
    site = Site()
    gate = gate_module.RequestGate(site, limit=2, wait_seconds=0.5)
    threads = in_background(gate, 10, "/slow-upload", "POST")
    assert site.inside == 10 and ask(gate)[0] == "200"
    site.release.set()
    [thread.join(5) for thread in threads]


def test_l01_waiting_too_long_says_busy_in_plain_words():
    site = Site()
    gate = gate_module.RequestGate(site, limit=1, wait_seconds=0.3, long_seconds=60)
    threads = in_background(gate, 1, "/slow")
    status, body = ask(gate)
    assert status == "503" and "現在人多，請稍後再試" in body.decode("utf-8")
    site.release.set()
    [thread.join(5) for thread in threads]
    assert ask(gate)[0] == "200"                         # 前面的人好了就恢復


def test_l01_slow_page_gives_its_place_away_and_errors_return_the_place():
    site = Site()
    gate = gate_module.RequestGate(site, limit=1, wait_seconds=5, long_seconds=0.2)
    threads = in_background(gate, 1, "/slow")
    assert ask(gate)[0] == "200"                         # 慢的那頁還沒好，後面的人已經開得了
    site.release.set()
    [thread.join(5) for thread in threads]
    for _ in range(3):
        with pytest.raises(RuntimeError):
            ask(gate, "/broken")
    assert ask(gate)[0] == "200" and not gate._active


def test_l01_env_setting():
    assert gate_module.limit_from_env("0") == 0 and gate_module.limit_from_env("5") == 5
    for value in ("", "亂填", "-1"):
        assert gate_module.limit_from_env(value) == gate_module.DEFAULT_LIMIT


# ---- L-03：延畢人數直接數，和原本逐一算的相同

def test_l03_deferred_count_equals_full_summaries_for_every_grade():
    app = make_app()
    with app.app_context():
        for number, (year, deferred, active) in enumerate(
                [(109, True, True), (110, True, True), (111, True, True), (113, True, True), (113, True, False),
                 (110, False, True), (112, False, True)]):
            user = User(username=f"L03{number}", display_name=f"測試延畢{number}", role="student", is_active=active)
            user.set_unknown_password()
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=f"L03{number}", admission_year=year,
                                          class_name=None if deferred else "測試班", deferred_graduation=deferred))
        db.session.commit()
        counts = {grade: view.deferred_count(grade) for grade in (None, 1, 2, 3, 4, 5)}
        assert counts == {grade: len(view.summaries(grade, view.DEFERRED_FILTER, "")) for grade in counts}
        assert counts[None] == 4


# ---- L-06：二技升學校系一頁最多 30 個

def test_l06_program_page_sends_at_most_thirty_and_saving_returns_to_the_right_page():
    app = make_app()
    with app.app_context():
        db.session.add_all([AdmissionProgram(program_code=f"L06{n:03}", admission_year=115, school_name="測試分頁大學",
                                             department_name=f"第{n:03}系", admission_category="管理類四", status="published")
                            for n in range(118)])
        db.session.flush()
        last = AdmissionProgram.query.filter_by(program_code="L06117").one()
        item = AdmissionRequirementItem(rule_version_id=last.id, source_item_name="書面審查", weight_percent=100)
        db.session.add(item)
        db.session.commit()
        last_id, item_id = last.id, item.id
    client = admin_client(app)
    pages = [client.get(f"/admin/programs?page={n}").get_data(as_text=True) for n in (1, 2, 5)]
    assert [cards(page) for page in pages] == [30, 30, 1]
    assert "共 121 個校系，這頁是第 31–60 個（第 2／5 頁）" in pages[1]
    assert cards(client.get("/admin/programs?q=第117系").get_data(as_text=True)) == 1        # 上方的搜尋仍然找全部
    saved = client.post(f"/admin/program-items/{item_id}", data={"categories": ["grades"], "mapping_status": "confirmed"})
    where = saved.headers["Location"]
    assert where.endswith(f"#program-{last_id}")
    assert f'id="program-{last_id}"' in client.get(where.split("#")[0]).get_data(as_text=True)
