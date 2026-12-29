"""導師學生名單套用固定外框：標題＋一句說明、狀態篩選加件數、空資料提示（2026-11-24 第 6 項）。僅為測試資料。"""
import re

from app.extensions import db
from app.models import ClassAdvisor
from tests.test_graduation_case_pages import as_user, make_case, pages_app


def test_roster_has_status_filter_with_counts_matching_the_table(tmp_path):
    app = pages_app(tmp_path)
    make_case(app)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    bar = html[html.index('class="statusbar"'):html.index("</nav>", html.index('class="statusbar"'))]
    counts = [int(n) for n in re.findall(r"<b>(\d+)</b>", bar)]
    rows = re.findall(r'data-label="待確認" data-num="(\d+)"', html)
    assert counts[0] == len(rows)  # 全部 = 表格列數
    pending = len([n for n in rows if int(n) > 0])
    # 待確認 = 有待確認的列；12-02 篩選連動：0 位時不列這個選項
    assert counts[1:] == ([pending] if pending else [])
    assert 'aria-current="true"' in bar and "全部" in bar and ((">待確認 <b>" in bar) == bool(pending))
    assert 'id="roster-filter-pending"' in html  # 搜尋與排序仍照舊（前端篩選用）


def test_pending_link_marks_current_filter_and_empty_pending_shows_hint(tmp_path):
    app = pages_app(tmp_path)
    make_case(app)
    client = as_user(app, "tea")
    html = client.get("/teacher/roster?pending=1").get_data(as_text=True)
    bar = html[html.index('class="statusbar"'):html.index("</nav>", html.index('class="statusbar"'))]
    assert re.search(r'is-current"[^>]*aria-current="true"[^>]*>待確認', bar)
    rows = re.findall(r'data-label="待確認" data-num="(\d+)"', html)
    if not any(int(n) > 0 for n in rows):  # 沒有人待確認時，要說明原因並給回到全部的連結
        assert 'class="empty-state"' in html and "目前沒有待確認的學生" in html


def test_teacher_without_class_sees_empty_state_not_blank(tmp_path):
    app = pages_app(tmp_path)
    make_case(app)
    with app.app_context():
        ClassAdvisor.query.delete()
        db.session.commit()
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert 'class="empty-state"' in html and "還沒有負責的班級" in html
    assert "statusbar" not in html


def test_pending_column_sits_next_to_name_and_cards_below_1100(tmp_path):
    """走查 R18：待確認送審數欄緊接在姓名後面；1100px 以下改用手機卡片版。"""
    app = pages_app(tmp_path)
    make_case(app)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    head = html[html.index("<thead>"):html.index("</thead>")]
    assert head.index("cell-student-name") < head.index("cell-pending") < head.index("cell-class-name")
    row = html[html.index('<tr class="row-link'):]
    assert row.index("cell-student-name") < row.index('class="cell-pending"') < row.index('class="cell-class-name"')
    css = open("app/static/css/design-system.css", encoding="utf-8").read()
    assert "@media (max-width: 1099.98px) {\n  [data-page=\"teacher-dashboard\"] .teacher-roster-toolbar" in css


def test_c4_roster_table_columns_are_compact_for_1100_and_up(tmp_path):
    """走查 C4：欄名縮短、門檻狀態與送審校系可換行，表格放得進容器（操作欄不用左右捲）。"""
    app = pages_app(tmp_path)
    make_case(app)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert 'title="學分缺口或畢業門檻狀態"' in html and "門檻狀態 <span" in html
    css = open("app/static/css/design-system.css", encoding="utf-8").read()
    block = css.split("C4（走查 B 批）", 1)[1].split("/* Sticky columns", 1)[0]
    assert "td.cell-grad-status { min-width: 6em; max-width: 9em; white-space: normal;" in block
    assert "td.cell-targets { max-width: 11em; white-space: normal; }" in block


def test_c4_roster_container_is_wider_only_on_roster_page(tmp_path):
    """走查 C4 第二步：導師名單頁外框加寬、表格內距收窄；規則綁 body[data-page="teacher-roster"]，不影響其他教職員頁。"""
    app = pages_app(tmp_path)
    make_case(app)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert 'data-page="teacher-roster"' in html and 'id="class-roster"' in html
    css = open("app/static/css/design-system.css", encoding="utf-8").read()
    block = css.split("C4 第二步", 1)[1].split("/* Sticky columns", 1)[0]
    assert 'html body[data-page="teacher-roster"] .work-shell { width: calc(100% - 0.5rem); }' in block
    assert '#class-roster.work-panel { padding-left: 0.5rem; padding-right: 0.5rem; }' in block
    assert block.count("work-shell") == 1 and "teacher-dashboard" not in block  # 沒有碰其他頁
