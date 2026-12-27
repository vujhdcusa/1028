"""12-28 大測試第 7 組修正（E-18、S-03、E-12、T-08）。僅為測試資料：不連線，帳號與學生都是測試用的。"""
import re

from app.models import TermReview
from tests.test_graduation_case_pages import as_user, make_case, pages_app
from tests.test_teacher_roster_bio_gaps import PLAN, _fake_rows
from tests.test_term_review import app, login  # noqa: F401  （app 是測試用的假資料環境）


def _read(path):
    return open(path, encoding="utf-8").read()


# ---------- E-18 導師學生名單：小字放大、兩顆按鈕看得出各自做什麼 ----------

def test_roster_hint_size_and_button_words(tmp_path, monkeypatch):
    site = pages_app(tmp_path)
    make_case(site)
    _fake_rows(monkeypatch, PLAN)
    html = as_user(site, "tea").get("/teacher/roster").get_data(as_text=True)
    # 五格下方的小字：電腦 .82rem（約 13.1px）、手機 .8125rem（13px），不再有 .75rem／.68rem
    sizes = re.findall(r"\.bio-board__hint \{ font-size: ([.\d]+)rem", html)
    assert sizes == [".82", ".8125"]
    assert all(float(size) * 16 >= 13 for size in sizes)
    # 每列兩顆鈕：一顆原頁看摘要、一顆開學生頁；不再是「展開」「前往」
    assert len(re.findall(r'data-row-expand-toggle[^>]*>摘要</button>', html)) == len(PLAN)
    assert len(re.findall(r'class="button button--small row-link__target"[^>]*>學生頁</a>', html)) == len(PLAN)
    assert ">展開</button>" not in html and ">前往</a>" not in html
    # 收合後按鈕要變回同一個字
    assert 'open ? "收合" : "摘要"' in _read("app/static/js/teacher-roster-expand.js")
    # 說明縮短，但「只算自傳」那一句要留（和上面件數卡的「待審」分得開）
    lead = re.search(r'<p class="bio-board__lead"[^>]*>(.*?)</p>', html, re.S).group(1)
    assert "點一欄只看那一欄" in lead and "這裡只算自傳" in lead
    assert len(re.sub(r"<[^>]+>", "", lead)) <= 75


# ---------- S-03 目標校系頁：上傳清單的長檔名不撐寬整頁 ----------

def test_gap_upload_list_long_file_name_can_wrap():
    css = _read("app/static/css/student-v2/gap.css")
    rule = re.search(r"\.g2gap \.gap-forms li > a:not\(\.button\) \{([^}]*)\}", css).group(1)
    assert "min-width: 0" in rule and "overflow-wrap: anywhere" in rule and "max-width: 100%" in rule
    # 清單裡的檔名是 <li> 底下直接的 <a>（不是按鈕），上面那條規則才管得到
    page = _read("app/templates/student_gap.html")
    assert re.search(r'<li><a href="\{\{ url_for\(\'package_upload\.student_view\', upload_id=row\.id\) \}\}">\{\{ row\.content_json\.name \}\}</a>', page)


# ---------- E-12 升學目標頁：手機只留分段切換，不再多一列跳轉列 ----------

def test_targets_jumpbar_hidden_on_phone_when_section_switch_is_on():
    page = _read("app/templates/student_targets.html")
    assert "@media (max-width: 720px) { html[data-target-section] .section-jumpbar { display: none; } }" in page
    # 這個標記只有手機寬度、分段切換開著時才會掛上去；電腦版跳轉列照舊
    assert 'root.setAttribute("data-target-section", value)' in page
    assert 'root.removeAttribute("data-target-section")' in page
    assert 'window.matchMedia("(max-width: 720px)")' in page
    # 跳轉列本身還在（電腦版要用），「準備度排行」在手機的「找學校」那一區找得到
    assert 'data-section-jumpbar' in page and 'href="#target-ranking-title"' in page
    assert 'id="target-ranking-title"' in _read("app/templates/partials/target_explorer.html")


# ---------- T-08 學期回顧：連按「產生」不會多出一模一樣的草稿 ----------

def _count(site):
    with site.app_context():
        return TermReview.query.count()


def test_term_review_generate_twice_opens_existing_draft(app):  # noqa: F811
    client = app.test_client()
    login(client, "tch")
    empty = client.get("/teacher/term-review").get_data(as_text=True)
    assert "data-term-regenerate" not in empty and ">產生本學期回顧草稿</button>" in empty
    for _ in range(3):
        again = client.post("/teacher/term-review/generate", follow_redirects=True).get_data(as_text=True)
    assert _count(app) == 1
    assert "本學期已經有回顧草稿，已打開現有那一份" in again
    # 已有草稿時按鈕改成「重新產生」，按下去會先問
    assert 'name="regenerate" value="1"' in again and "data-term-regenerate" in again
    assert 'data-confirm="本學期已經有一份回顧草稿。' in again and ">重新產生本學期回顧草稿</button>" in again
    # 帶了「重新產生」才真的再產生一份；舊的那一份照規定保留
    redo = client.post("/teacher/term-review/generate", data={"regenerate": "1"}, follow_redirects=True)
    assert "已產生學期回顧草稿" in redo.get_data(as_text=True)
    assert _count(app) == 2


def test_term_review_chief_generate_twice_opens_existing_draft(app):  # noqa: F811
    client = app.test_client()
    login(client, "chief")
    for _ in range(2):
        page = client.post("/staff/term-review/generate", follow_redirects=True).get_data(as_text=True)
    assert _count(app) == 1 and "已打開現有那一份" in page
    # 導師的草稿和科主任的是不同範圍，互不影響
    other = app.test_client()
    login(other, "tch")
    other.post("/teacher/term-review/generate", follow_redirects=True)
    assert _count(app) == 2
