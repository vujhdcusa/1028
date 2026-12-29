"""統計圖改成「一句大字＋色塊表」（2026-12-28 組長決定）。（僅為測試資料）

只驗畫面：那句大字、每格「幾人／幾人」和 meeting_stats.build 的 data.rows 相同、表頭、空資料有說明。
不連線、不呼叫外部服務。
"""
import re

import pytest

from app.extensions import db
from app.models import CredentialRecord, StudentProfile, User
from app.services import meeting_stats
from tests.helpers_staff_app import client_for, staff_app


def more_students(app):
    """多放兩個年級，並給其中一位一張已確認證照，讓各格人數不一樣。"""
    with app.app_context():
        for username, name, student_no, class_name, year in [
            ("s3", "測試生三", "112534991", "資管科二甲", 112),
            ("s4", "測試生四", "113534992", "資管科一甲", 113),
            ("s5", "測試生五", "113534993", "資管科一甲", 113),
        ]:
            user = User(username=username, display_name=name, role="student")
            user.set_password("pw")
            db.session.add(user)
            db.session.flush()
            db.session.add(StudentProfile(user_id=user.id, student_no=student_no, class_name=class_name, admission_year=year))
        owner = User.query.filter_by(username="s4").one()
        db.session.add(CredentialRecord(student_id=owner.id, credential_name="測試證照（僅為測試資料）", confirmation_status="confirmed"))
        db.session.commit()
    return app


def chart(html):
    return re.search(r"<section[^>]*data-meeting-charts.*?</section>", html, re.S).group(0)


def cells(part, kind):
    """回傳 [(組名, "幾人／幾人")]，順序照畫面由左到右。"""
    found = re.findall(r'<td class="mchart__cell mchart__cell--%s-(\d)" data-heat-cell="%s" data-heat-label="([^"]*)">(.*?)</td>' % (kind, kind), part, re.S)
    return [(label, re.sub(r"<[^>]+>", "", text).strip(), int(level)) for level, label, text in found]


def expected(app, username, group_by):
    with app.test_request_context():
        viewer = User.query.filter_by(username=username).one()
        data = meeting_stats.build(viewer, group_by=group_by)
    rows = [row for row in data["rows"] if row["students"] and row["label"] != "延畢"]
    return data, rows


@pytest.mark.parametrize("group_by", ["grade", "class", "cohort"])
def test_meeting_page_heat_table_matches_rows(tmp_path, group_by):
    app = more_students(staff_app(tmp_path))
    response = client_for(app, "staff").get(f"/staff/meeting?group_by={group_by}")
    assert response.status_code == 200
    part = chart(response.get_data(as_text=True))
    with app.app_context():
        data, rows = expected(app, "staff", group_by)
    total = data["total"]

    # 一句大字，文字照定案
    say = re.sub(r"\s+", " ", re.sub(r"<a.*?</a>", "", re.sub(r"</?b[^>]*>", "", re.search(r"<p[^>]*data-meeting-say[^>]*>(.*?)</p>", part, re.S).group(1)), flags=re.S)).strip()
    assert say == f"全科 {total['students']} 人，其中 {total['alerts']} 人有預警"
    assert f'data-meeting-alerts>{total["alerts"]}</b>' in part

    # 表頭：一欄一組，順序和 data.rows 相同；th 都有 scope
    assert re.findall(r'<th scope="col" data-heat-group>(.*?)</th>', part) == [row["label"] for row in rows]
    assert len(rows) >= 2
    assert re.findall(r'<th scope="row">(.*?)<small>(.*?)</small></th>', part) == [("預警", "（越少越好）"), ("證照取得", "（越多越好）")]
    assert not re.search(r"<th(?![^>]*scope=)[ >]", part)

    # 每格「幾人／幾人」和 data.rows 相同
    assert [(label, text) for label, text, _level in cells(part, "alert")] == [(row["label"], f'{row["alerts"]}／{row["students"]}') for row in rows]
    assert [(label, text) for label, text, _level in cells(part, "cert")] == [(row["label"], f'{row["cert_have"]}／{row["students"]}') for row in rows]

    # 深淺：同一列最多的那格是第 5 級，0 人是第 0 級（不上色）
    for kind, key in (("alert", "alerts"), ("cert", "cert_have")):
        top = max(row[key] for row in rows)
        for (_label, _text, level), row in zip(cells(part, kind), rows):
            if row[key] == 0:
                assert level == 0
            elif row[key] == top:
                assert level == 5
            else:
                assert 1 <= level <= 5
    assert any(row["cert_have"] for row in rows)  # 測試資料真的有不是 0 的格子

    # 小字說明；舊的半圓與直條不再出現；不用 details、漸層、直排
    note = "格子裡是幾人／全年級幾人；顏色越深人越多" if group_by == "grade" else "格子裡是幾人／該組幾人；顏色越深人越多"
    assert note in part
    for gone in ("mchart__gauge", "mchart__cols", "<svg", "<details", "<script"):
        assert gone not in part


def test_home_chart_block_title_note_and_cells(tmp_path):
    app = more_students(staff_app(tmp_path))
    for username in ("staff", "assistant"):
        response = client_for(app, username).get("/staff/dashboard")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert '<h2 id="home-chart-title">各年級預警與證照取得人數</h2>' in html
        assert html.count("格子裡是幾人／全年級幾人；顏色越深人越多") == 1
        assert "預警占比" not in html
        part = chart(html)
        with app.app_context():
            data, rows = expected(app, username, "grade")
        assert f'全科 {data["total"]["students"]} 人，其中 <b class="mchart__big" data-meeting-alerts>{data["total"]["alerts"]}</b> 人有預警' in part
        assert [(label, text) for label, text, _level in cells(part, "alert")] == [(row["label"], f'{row["alerts"]}／{row["students"]}') for row in rows]
        assert [(label, text) for label, text, _level in cells(part, "cert")] == [(row["label"], f'{row["cert_have"]}／{row["students"]}') for row in rows]


def test_list_links_only_for_those_who_can_see_names(tmp_path):
    app = more_students(staff_app(tmp_path))
    part = chart(client_for(app, "staff").get("/staff/meeting?group_by=grade").get_data(as_text=True))
    hrefs = [href.replace("&amp;", "&") for href in re.findall(r'<td class="mchart__cell[^>]*><a href="([^"]+)"', part)]
    assert hrefs and all("/staff/meeting/list?" in href and "group_by=grade" in href for href in hrefs)
    # 連過去真的開得起來
    assert client_for(app, "staff").get(hrefs[0]).status_code == 200


def test_empty_range_has_a_sentence(tmp_path):
    app = staff_app(tmp_path)
    with app.app_context():
        for user in User.query.filter_by(role="student").all():
            user.is_active = False
        db.session.commit()
    response = client_for(app, "staff").get("/staff/meeting?group_by=grade")
    assert response.status_code == 200
    part = chart(response.get_data(as_text=True))
    assert "目前這個範圍沒有學生資料，所以沒有人數可以畫。" in part
    assert "mchart__heat" not in part and "data-meeting-say" not in part
    # 首頁空資料時由首頁自己寫說明
    home = client_for(app, "staff").get("/staff/dashboard")
    assert home.status_code == 200
    assert "目前還沒有學生資料，等有學生之後這裡會出現統計圖。" in home.get_data(as_text=True)


def say_text(part):
    inner = re.search(r"<p[^>]*data-meeting-say[^>]*>(.*?)</p>", part, re.S).group(1)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", re.sub(r"<a.*?</a>", "", inner, flags=re.S))).strip()


def test_filtered_range_does_not_say_whole_department(tmp_path):
    """有篩年級時人數只是那個年級的，大字不能寫「全科」（驗收：篩專五顯示「全科 80 人」）。"""
    app = more_students(staff_app(tmp_path))
    client = client_for(app, "staff")
    whole = say_text(chart(client.get("/staff/meeting?group_by=class").get_data(as_text=True)))
    assert whole.startswith("全科 5 人，")
    from app.services.journey_service import current_grade
    grade = current_grade(113)  # 113 學年度入學的兩位（s4、s5）現在的年級
    part = chart(client.get(f"/staff/meeting?group_by=class&grade={grade}").get_data(as_text=True))
    with app.test_request_context():
        data = meeting_stats.build(User.query.filter_by(username="staff").one(), group_by="class", grade=grade)
    assert data["total"]["students"] == 2
    assert say_text(part) == f"這個範圍 2 人，其中 {data['total']['alerts']} 人有預警"
    assert "全科" not in part


def test_deferred_group_is_explained_under_the_chart(tmp_path):
    """按班級分組時延畢不在圖上，圖下要有一句講明，人數和 data.rows 的延畢那一組相同；按年級沒有這一句。"""
    app = more_students(staff_app(tmp_path))
    with app.app_context():
        user = User(username="s9", display_name="測試延畢生", role="student")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no="110534990", class_name="", admission_year=110, deferred_graduation=True))
        db.session.commit()
    client = client_for(app, "staff")
    part = chart(client.get("/staff/meeting?group_by=class").get_data(as_text=True))
    with app.test_request_context():
        data = meeting_stats.build(User.query.filter_by(username="staff").one(), group_by="class")
    deferred = [row for row in data["rows"] if row["label"] == "延畢"]
    assert len(deferred) == 1 and deferred[0]["students"] == 1
    assert "延畢 1 人不在圖上，列在下面表格；上面那句的人數有算他們。" in part
    assert 'data-heat-label="延畢"' not in part
    shown = sum(int(text.split("／")[1]) for _label, text, _level in cells(part, "alert"))
    assert shown + deferred[0]["students"] == data["total"]["students"]
    by_grade = chart(client.get("/staff/meeting?group_by=grade").get_data(as_text=True))
    assert "data-chart-deferred" not in by_grade
    home = client.get("/staff/dashboard").get_data(as_text=True)
    assert "data-chart-deferred" not in home
