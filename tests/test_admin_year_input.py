"""12-28 使用者：管理員要能自己輸入學年度，不能只從選單挑。"""
import pytest

from app.extensions import db
from app.models import AdmissionProgram
from tests.test_agent_dispatch import app, login  # noqa: F401（app 是 fixture）


@pytest.fixture()
def client(app):  # noqa: F811
    with app.app_context():
        db.session.add(AdmissionProgram(program_code="115001", admission_year=115, school_name="合成科技大學",
                                        department_name="資訊管理系", status="published"))
        db.session.commit()
    return login(app)


def test_every_admin_year_field_is_typed(client):
    for path, name in (("/admin/programs?year=115", "year"), ("/admin/agent", "channel_year"), ("/admin/agent", "year"), ("/admin/agent/org", "year")):
        html = client.get(path).get_data(as_text=True)
        assert f'<input type="number" name="{name}"' in html and f'<select name="{name}"' not in html, path


def test_programs_accept_a_typed_year(client):
    assert "合成科技大學" in client.get("/admin/programs?year=115").get_data(as_text=True)
    html = client.get("/admin/programs?year=108").get_data(as_text=True)
    assert "108 學年度還沒有校系資料" in html and "系統裡現在有：115" in html and 'value="108"' in html


@pytest.mark.parametrize("year", ["", "abc", "0", "-5", "2026", "99999999999999"])
def test_strange_years_do_not_break_pages(client, year):
    for path in (f"/admin/programs?year={year}", f"/admin/agent?channel_year={year}", f"/admin/agent?forms_view=1&year={year}"):
        assert client.get(path).status_code == 200


def test_agent_page_uses_the_typed_year(client):
    html = client.get("/admin/agent?channel_year=108").get_data(as_text=True)
    assert "108 學年度的結果" in html
    html = client.get("/admin/agent?forms_view=1&year=108").get_data(as_text=True)
    assert "108 學年度還沒有校系資料" in html
