"""科主任「全年級學生」與科辦「轉學生」套用固定外框：狀態篩選加件數、空資料提示（2026-11-24 第 6 項）。僅為測試資料。"""
import re

from app.extensions import db
from app.models import TransferCreditRecord
from tests.test_chief_all_students import app, login  # noqa: F401  （沿用既有的假資料與登入）


def bar_of(html):
    start = html.index('class="statusbar"')
    return html[start:html.index("</nav>", start)]


def counts_of(bar):
    return {re.sub(r"<[^>]+>", "", label).strip(): int(n)
            for label, n in re.findall(r'class="statusbar__item[^"]*"[^>]*>(.*?)\s*<b>(\d+)</b>', bar, re.S)}


def test_chief_students_status_filter_counts_add_up_and_filter_rows(app):  # noqa: F811
    app_, _ = app
    chief = login(app_, "chief")
    html = chief.get("/staff/students").get_data(as_text=True)
    counts = counts_of(bar_of(html))
    assert set(counts) == {"全部", "有缺口", "達標", "待確認"}
    assert counts["全部"] == 3 == counts["有缺口"] + counts["達標"] + counts["待確認"]
    assert f"共 {counts['全部']} 位" in html
    for label, key in (("有缺口", "gap"), ("達標", "ok"), ("待確認", "check")):
        page = chief.get(f"/staff/students?status={key}").get_data(as_text=True)
        assert re.search(rf'is-current"[^>]*aria-current="true"[^>]*>{label}', bar_of(page))
        assert f"共 {counts[label]} 位" in page
    # 其他條件保留在連結裡；件數依目前的班級篩選重算
    page = chief.get("/staff/students?class_name=甲班").get_data(as_text=True)
    assert counts_of(bar_of(page))["全部"] == 2 and "class_name=" in bar_of(page)


def test_chief_students_empty_result_explains_and_offers_a_way_back(app):  # noqa: F811
    app_, _ = app
    html = login(app_, "chief").get("/staff/students?q=不存在的人").get_data(as_text=True)
    assert 'class="empty-state"' in html and "沒有符合條件的學生" in html and "清除篩選" in html
    assert "empty-row" not in html


def test_transfer_students_status_filter_and_empty_state(app):  # noqa: F811
    app_, ids = app
    assist = login(app_, "assist")
    empty = assist.get("/staff/transfer-students").get_data(as_text=True)
    assert 'class="empty-state"' in empty and "還沒有轉學生" in empty and "empty-row" not in empty
    with app_.app_context():
        db.session.add(TransferCreditRecord(student_id=ids["s1"], status="not_started"))
        db.session.add(TransferCreditRecord(student_id=ids["s2"], status="not_started", teacher_confirmed=True))
        db.session.commit()
    html = assist.get("/staff/transfer-students").get_data(as_text=True)
    assert counts_of(bar_of(html)) == {"全部": 2, "待確認": 1, "已確認": 1}
    pending = assist.get("/staff/transfer-students?status=pending").get_data(as_text=True)
    assert re.search(r'is-current"[^>]*aria-current="true"[^>]*>待確認', bar_of(pending))
    body = pending.split("<tbody>")[1]
    assert "S1" in body and "S2" not in body
    confirmed = assist.get("/staff/transfer-students?status=confirmed").get_data(as_text=True).split("<tbody>")[1]
    assert "S2" in confirmed and "S1" not in confirmed
