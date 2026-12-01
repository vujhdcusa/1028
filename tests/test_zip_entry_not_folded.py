"""12-02 走查 S2-16：備審頁的「打包 ZIP」只留一個入口，而且不放在任何折疊（<details>）裡。

僅為測試資料：使用示範帳號（假資料）。
"""
import re
import runpy
from pathlib import Path

from app import create_app
from app.extensions import db

ROOT = Path(__file__).resolve().parents[1]


def _strip_details(html):
    """把所有 <details>…</details> 拿掉（由內往外），剩下的就是不用展開就看得到的內容。"""
    pattern = re.compile(r"<details\b(?:(?!<details\b).)*?</details>", re.S)
    while True:
        stripped = pattern.sub("", html)
        if stripped == html:
            return stripped
        html = stripped


def test_zip_button_is_outside_folds_and_only_once():
    from app.models import StudentTarget, User
    seed = runpy.run_path(str(ROOT / "scripts" / "run_demo.py"), run_name="zip_entry_1202")["seed"]
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "TESTING": True})
    with app.app_context():
        db.create_all()
        seed()
        senior = User.query.filter_by(username="111534903").one()
        program_id = StudentTarget.query.filter_by(student_id=senior.id).first().rule_version_id
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = senior.id
        response = client.get(f"/student/targets/{program_id}")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        zip_href = f"/student/targets/{program_id}/package.zip"
        # 整頁只有一個 ZIP 下載連結，就是「打包 ZIP」按鈕
        assert html.count(f'href="{zip_href}"') == 1
        assert "下載 ZIP 備審" not in html
        # 拿掉所有折疊後，「打包 ZIP」和「下載 Word 備審」都還在
        visible = _strip_details(html)
        assert f'href="{zip_href}"' in visible and "data-package-zip" in visible
        assert "下載 Word 備審" in visible
        # 寄信折疊還在，改成指回上方按鈕
        assert "<summary>寄到信箱</summary>" in html
        assert "請按上方的「打包 ZIP」" in html
