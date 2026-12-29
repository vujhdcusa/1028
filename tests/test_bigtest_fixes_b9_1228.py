"""12-28 大測試第 9 組的修正（R-01、R-04）。全部是合成資料，僅為測試資料；不連線（瀏覽器的網址全部由測試攔下自己回）。"""
import os
from pathlib import Path

import pytest

from tests import test_upkeep as upkeep_case

app = upkeep_case.app               # 管理員、科助、導師、學生各一個假帳號（僅為測試資料）

JS = Path("app/static/js/image-edit.js")
SITE = "http://b9.test"
ENGLISH = ("Unexpected token", "is not valid JSON", "SyntaxError", "<!doctype", "Failed to fetch")
PAGE = """<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"></head><body>
<form><input type="hidden" name="csrf_token" value="x">
<div class="field"><div class="dropzone" data-upload data-max-bytes="1000"><input type="file" name="file" id="in-zone"></div>
<p class="dropzone__status" id="status"></p></div>
<input type="file" name="other" id="plain"></form>
<script>
  window.passed = [];
  // 模仿 components.js 上傳框的大小檢查：事件有傳下來才會跑
  document.addEventListener("change", function (event) {
    window.passed.push(event.target.id);
    var zone = event.target.closest(".dropzone"), file = event.target.files[0];
    if (zone && file && file.size > Number(zone.dataset.maxBytes)) document.getElementById("status").textContent = "超過上限";
  });
</script></body></html>"""


# ---------- R-01 調整 PDF 視窗不印英文程式錯誤；超過上限不開視窗 ----------
def test_r01_source_no_longer_prints_raw_error_and_checks_max_bytes():
    js = JS.read_text(encoding="utf-8")
    assert "data-max-bytes" in js
    assert "這個檔案讀不出來，請換一個檔案，或按「用原圖」照原檔上傳。" in js
    assert "response.json()." in js and js.count("response.json()") == 1      # 只剩 readJson 裡那一次，後面接 .catch
    assert "error && error.message ?" not in js                               # 不再把任何錯誤的原文直接接上中文
    for word in ("向左轉 90°", "左右翻轉", "套用", "用原圖", "/upload/pdf-pages", "/upload/pdf-apply"):
        assert word in js                                                     # 其他功能還在


@pytest.fixture()
def page():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", r"D:\democase\ai\.playwright-browsers")
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"沒有 Chromium：{exc}")
        tab = browser.new_page()
        answers = {"pages": (413, "text/html", "<!doctype html><meta charset=utf-8><title>413</title><h1>檔案太大</h1>"),
                   "apply": (500, "text/html", "<!doctype html><h1>壞了</h1>")}

        def reply(route):
            url = route.request.url
            if url.endswith("/upload/pdf-pages"):
                status, kind, body = answers["pages"]
            elif url.endswith("/upload/pdf-apply"):
                status, kind, body = answers["apply"]
            else:
                status, kind, body = 200, "text/html", PAGE
            route.fulfill(status=status, content_type=kind, body=body)

        tab.route("**/*", reply)                      # 所有網址都在這裡回，不會真的連出去
        tab.goto(SITE + "/")
        tab.add_script_tag(content=JS.read_text(encoding="utf-8"))
        tab.answers = answers
        yield tab
        browser.close()


def fake_pdf(size):
    return {"name": "僅為測試資料.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4\n" + b"0" * (size - 9)}


def test_r01_over_limit_pdf_skips_dialog_and_shows_plain_limit_message(page):
    page.set_input_files("#in-zone", fake_pdf(2000))                # 上限 1000，選 2000 位元組
    page.wait_for_function("document.getElementById('status').textContent === '超過上限'")
    assert page.locator("dialog.img-edit").count() == 0             # 沒有開調整視窗
    assert page.evaluate("window.passed") == ["in-zone"]
    text = page.inner_text("body")
    assert not any(word in text for word in ENGLISH)


def test_r01_non_json_answer_shows_plain_sentence_not_english_error(page):
    for selector in ("#in-zone", "#plain"):                         # 上傳框（沒超過上限）與一般檔案欄位
        page.set_input_files(selector, fake_pdf(500))
        message = page.locator("dialog.img-edit[open] [data-ie-msg]")
        message.wait_for(state="visible")
        page.wait_for_function("!document.querySelector('[data-ie-msg]').textContent.includes('正在讀取')")
        text = message.inner_text()
        assert "太大" in text and "用原圖" in text, text
        assert not any(word in page.inner_text("dialog.img-edit") for word in ENGLISH), text
        page.click('dialog.img-edit [data-ie="original"]')          # 「用原圖」照舊把檔案交還給頁面
        page.wait_for_function("!document.querySelector('dialog.img-edit').open")
    assert page.evaluate("window.passed") == ["in-zone", "plain"]

    page.answers["pages"] = (200, "text/html", "<!doctype html><p>不是 JSON</p>")   # 不是 413 的讀不成 JSON
    page.set_input_files("#plain", fake_pdf(500))
    page.wait_for_function("document.querySelector('[data-ie-msg]').textContent.includes('讀不出來')")
    assert page.inner_text("dialog.img-edit [data-ie-msg]") == "這個檔案讀不出來，請換一個檔案，或按「用原圖」照原檔上傳。"

    page.click('dialog.img-edit [data-ie="original"]')
    page.answers["pages"] = (400, "application/json", '{"error": "這不是 PDF。"}')    # 伺服器自己寫的白話照舊顯示
    page.set_input_files("#plain", fake_pdf(500))
    page.wait_for_function("document.querySelector('[data-ie-msg]').textContent.includes('這不是 PDF。')")
    assert "請按「用原圖」繼續。" in page.inner_text("dialog.img-edit [data-ie-msg]")


# ---------- R-04 管理員維護頁：存完回頁首，看得到訊息 ----------
def test_r04_saving_a_value_returns_to_page_top_where_the_message_is(app):
    client = upkeep_case.login(app)
    saved = client.post("/admin/upkeep/value/certificate/save",
                        data={"from": 116, "minimum": 4, "input_limit": 1, "basis": "僅為測試資料"})
    assert saved.status_code == 302
    assert saved.headers["Location"].endswith("/admin/upkeep")      # 不帶 #upkeep-…，畫面停在頁首
    assert "#" not in saved.headers["Location"]
    shown = client.get(saved.headers["Location"]).get_data(as_text=True)
    assert "116 學年度起入學的學生改用新門檻" in shown

    failed = client.post("/admin/upkeep/value/url/not-a-key", data={"url": "x"})
    assert failed.status_code in (302, 404)
    if failed.status_code == 302:
        assert "#" not in failed.headers["Location"]
