"""12-01 使用者：首頁不清爽、登入頁沒有「忘記密碼？」。資料僅為合成資料。"""
from tests.test_cloud_storage_routes import login, make_app


def test_home_next_step_above_desk_and_makers_folded(tmp_path):
    page = login(make_app(tmp_path)).get("/student/dashboard").get_data(as_text=True)
    assert page.index('id="today-title"') < page.index("data-desk ")          # 下一步在拼圖桌上面
    fold = page.split("data-maker-fold", 1)[1].split("</details>", 1)[0]
    assert "＋ 新增或匯入資料" in fold and fold.count("data-make-piece=") == 6
    assert "從學校缺曠記錄匯入" in fold and "從學校獎懲記錄匯入" in fold
    stats = page.split('class="today__stats"', 1)[1].split("</p>", 1)[0]
    assert "<small>" not in stats                                           # 統計列只留數字


def test_login_has_forgot_password_but_admin_login_does_not(tmp_path):
    client = make_app(tmp_path).test_client()
    page = client.get("/login").get_data(as_text=True)
    assert "data-forgot-password" in page and "忘記密碼？" in page and "導師或系統管理員" in page
    assert "data-forgot-password" not in client.get("/admin/login").get_data(as_text=True)


def test_upload_box_previews_pdf_first_page_with_fallback():
    # 12-01 使用者：選 PDF 時只看到檔名 → 顯示第一頁；不能內嵌 PDF 的瀏覽器給連結；換檔時先清掉舊預覽
    js = open("app/static/js/components.js", encoding="utf-8").read()
    assert "const showPdf = (file) =>" in js and "#page=1" in js
    assert "navigator.pdfViewerEnabled !== false" in js and "打開 PDF 確認內容" in js
    assert js.index("clearPdf();") < js.index("if (!file) return;", js.index("const show = () =>"))
    assert ".dropzone__pdf iframe" in open("app/static/css/design-system.css", encoding="utf-8").read()


def test_every_page_loads_image_editor_for_image_uploads(tmp_path):
    # 12-01 使用者：所有上傳圖片的地方都能預覽、左右轉 90 度、翻面、裁切
    js = open("app/static/js/image-edit.js", encoding="utf-8").read()
    for word in ("向左轉 90°", "向右轉 90°", "左右翻轉", "上下翻轉", "套用", "用原圖", "data-h=\"se\""):
        assert word in js
    # 12-02 使用者要求上傳前也能調整 PDF、一次選多張逐張調整：上傳框裡的圖片仍交給上傳框自己的工具，PDF 才接手
    assert 'input.closest(".dropzone")' in js and "inDropzone" in js and "isPdf" in js
    assert "stopImmediatePropagation" in js and "__imageEditPass" in js       # 先調整，再交給頁面原本的程式
    page = login(make_app(tmp_path)).get("/student/dashboard").get_data(as_text=True)
    assert "/static/js/image-edit.js" in page
    files_html = open("app/templates/partials/files.html", encoding="utf-8").read()
    assert 'data-flip="x"' in files_html and 'data-flip="y"' in files_html  # 共用上傳框也能翻面


def test_perf_toast_leaves_quickly():
    js = open("app/static/js/perf-guard.js", encoding="utf-8").read()
    assert "}, 6000);" in js and "}, 15000);" not in js


def test_no_sitewide_is_dragging_rule_moves_home_sheets():
    # 12-01 使用者：「拉的時候會突然間隔一大段，文件跑到右半邊」——nav-edit.css 寫了全站的 .is-dragging { position: relative }，
    # 首頁的紙一拖就從絕對定位變成相對定位。任何樣式檔都不能再有沒限定範圍、會改 position 的 .is-dragging
    import pathlib
    import re
    for css in pathlib.Path("app/static/css").rglob("*.css"):
        text = css.read_text(encoding="utf-8")
        for rule in re.finditer(r"(^|\})\s*([^{}]*)\{([^}]*)\}", text):
            selectors = [sel.strip() for sel in rule.group(2).split(",")]
            if "position" in rule.group(3) and any(sel == ".is-dragging" for sel in selectors):
                raise AssertionError(f"{css}: 全站 .is-dragging 會改 position")
