"""12-02 夜間走查 F5：教職員端修正（僅為測試資料）。"""
from pathlib import Path

import pytest

from tests.test_graduation_case_pages import as_user, pages_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path):
    return pages_app(tmp_path)


def test_roster_filter_can_be_seen_and_cleared(app):
    """第 6 項：件數卡篩選要顯示「目前篩選」並能清除；只有上一頁或重新整理才還原記憶。"""
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert "data-roster-filter-note" in html and "data-roster-filter-clear" in html
    js = (ROOT / "app/static/js/teacher-roster-expand.js").read_text(encoding="utf-8")
    assert '"back_forward"' in js and "restoring ? load() : {}" in js
