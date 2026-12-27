"""12-28 大測試剩下的小瑕疵（攻擊、回饋檢查）：X-06、X-07、X-10、X-12、R-08、R-09。假資料僅為測試資料。"""

import io
from pathlib import Path
from urllib.parse import unquote

from app.extensions import db
from app.models import PortfolioEvidence
from tests.test_excel_guide import app, client_for  # noqa: F401  （app 是測試夾具）
from tests.test_student_portfolio import login, portfolio_app

ROOT = Path(__file__).resolve().parents[1]


# X-06：每一頁都帶基本的內容安全政策，Server 標頭不寫出軟體與版本
def test_x06_csp_header_and_server_header_hide_version(tmp_path):
    client = portfolio_app(tmp_path).test_client()
    for url in ("/", "/login", "/health"):
        headers = client.get(url).headers
        policy = headers.get("Content-Security-Policy", "")
        assert "frame-ancestors 'self'" in policy and "base-uri 'self'" in policy and "object-src 'self'" in policy
    # Server 標頭是開發用伺服器自己加的（測試用的 client 不經過它），所以直接看它報的名稱
    from werkzeug.serving import WSGIRequestHandler
    assert WSGIRequestHandler.version_string(None) == "portfolio"


# X-07：功能關著時，沒登入的人開帳號頁先被登入檢查擋下（401），登入的人照舊看到「此功能目前未開放」
def test_x07_closed_account_pages_require_login_first(tmp_path):
    app = portfolio_app(tmp_path)
    # 測試環境預設把密碼開關打開；這裡要驗「關著」的情形（正式站的預設）
    app.config["FEATURE_SWITCH_DEFAULTS"] = {"password_change": False, "two_factor": False}
    anonymous = app.test_client()
    assert anonymous.get("/account/password").status_code == 401
    assert anonymous.get("/account/two-factor").status_code == 401
    for url in ("/account/password", "/account/email-notify", "/account/backup-email", "/account/backup-email/remove",
                "/account/two-factor/enable", "/account/two-factor/backup-codes", "/account/two-factor/disable",
                "/account/two-factor/passkeys/options", "/account/two-factor/passkeys",
                "/account/two-factor/passkeys/1/rename", "/account/two-factor/passkeys/1/remove"):
        assert anonymous.post(url).status_code in (400, 401), url  # 沒帶權杖 400；帶了也只會是 401
        assert "此功能目前未開放" not in anonymous.post(url).get_data(as_text=True), url
    # 登入中的第二步驗證頁照舊導回登入頁，不變成 401
    assert "/login" in anonymous.get("/login/two-factor").headers["Location"]
    student = app.test_client()
    login(student)
    for url in ("/account/password", "/account/two-factor"):
        response = student.get(url)
        assert response.status_code == 200 and "此功能目前未開放" in response.get_data(as_text=True)


# X-10：直接顯示佐證檔時，另存新檔的檔名是使用者看到的名稱，不是伺服器上帶隨機前綴的存檔名
def test_x10_inline_view_uses_display_name(tmp_path):
    app = portfolio_app(tmp_path)
    client = app.test_client()
    login(client)
    png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
           b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\x9d\xa0\x00\x00\x00\x00IEND\xaeB`\x82")
    client.post("/student/portfolio", data={"title": "測試作品（僅為測試資料）", "category": "project",
                                            "description": "僅為測試資料"})
    client.post("/student/portfolio/1/evidence", data={"file": (io.BytesIO(png), "測試圖.png")},
                content_type="multipart/form-data")
    with app.app_context():
        evidence = PortfolioEvidence.query.order_by(PortfolioEvidence.id.desc()).first()
        assert evidence is not None, "佐證沒有上傳成功"
        evidence_id, display_name, stored = evidence.id, evidence.display_name, Path(evidence.file_path).name
    response = client.get(f"/student/evidence/{evidence_id}/view")
    assert response.status_code == 200
    disposition = unquote(response.headers["Content-Disposition"])
    assert disposition.startswith("inline") and display_name in disposition
    assert stored == display_name or stored not in disposition


# X-12：作品卡片的標題、說明是一長串沒有空白的字時要強制斷行
def test_x12_record_card_title_wraps_long_words():
    css = (ROOT / "app" / "static" / "css" / "design-system.css").read_text(encoding="utf-8")
    assert ".record-card h3, .record-card p { overflow-wrap: anywhere; }" in css


# R-08：班級總覽匯出的檔名是中文（班級總覽_班級_日期.xlsx）
def test_r08_class_overview_download_name_is_chinese(app):
    from datetime import date

    response = client_for(app, "fake-t").get("/teacher/class-overview.xlsx")
    assert response.status_code == 200
    disposition = unquote(response.headers["Content-Disposition"])
    assert disposition.startswith("attachment")
    assert f"班級總覽_全部班級_{date.today():%Y%m%d}.xlsx" in disposition

# R-09：只有圖示、沒有文字的送出按鈕，按下後標 aria-busy 並變淡（圖示留著、不換字、不停用）
def test_r09_icon_only_button_shows_busy():
    import os

    import pytest

    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
    sync_api = pytest.importorskip("playwright.sync_api")
    html = ('<!doctype html><meta charset="utf-8"><form method="post" action="/save">'
            '<button id="up" type="submit" aria-label="上移（僅為測試資料）"><svg width="16" height="16"></svg></button></form>')
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"沒有 Chromium：{exc}")
        page = browser.new_page()
        # 網址都在這裡回，不會真的連出去；送出回 204 不換頁，才看得到按下去之後的樣子
        page.route("**/*", lambda route: route.fulfill(status=204, body="") if route.request.method == "POST"
                   else route.fulfill(status=200, content_type="text/html", body=html))
        page.goto("http://js.test/")
        page.add_script_tag(content=(ROOT / "app" / "static" / "js" / "components.js").read_text(encoding="utf-8"))
        page.click("#up")
        assert page.get_attribute("#up", "aria-busy") == "true"
        assert float(page.evaluate("getComputedStyle(document.getElementById('up')).opacity")) < 1
        assert page.locator("#up svg").count() == 1
        assert page.evaluate("document.getElementById('up').disabled") is False
        browser.close()
