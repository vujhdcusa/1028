"""12-28 大測試剩下的共用腳本修正（R-02、R-03、R-05、R-06、R-07）。
全部是合成資料，僅為測試資料；不連線（瀏覽器的網址全部由測試攔下自己回）。"""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ROOT / "app" / "static" / "js" / "components.js"
HINT = ROOT / "app" / "static" / "js" / "download-hint.js"
SITE = "http://js.test"
PAGE = """<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"></head><body>
<table><tr><td id="cell"><form method="post" action="/save"><input type="hidden" name="csrf_token" value="x">
  <button id="save" type="submit">儲存</button></form></td></tr></table>
<form method="post" action="/save"><button id="long" type="submit">送出審核</button></form>
<form method="get" action="/list"><input name="q" value="僅為測試資料"><button id="search" type="submit">搜尋</button></form>
<form method="get" action="/list"><button id="one" type="submit">找</button></form>
<form method="get" action="/list"><button id="filter" type="submit">套用篩選</button></form>
<form method="get" action="/list" target="_blank"><button id="newtab" type="submit">另開查看</button></form>
<dialog id="box" open><form method="dialog"><button id="close" type="submit">關閉</button></form></dialog>
<form method="get" action="/export.xlsx"><input name="year" value="114"><button id="export" type="submit">匯出名單</button></form>
<form id="resume" method="post" action="/resume"><input name="title" value="僅為測試資料">
  <button id="word" type="submit" name="action" value="download" data-download-hint>下載學校格式的實習履歷（Word）</button></form>
<form id="up" method="post" action="/save"><div class="field">
  <div class="dropzone" data-upload data-max-bytes="1000"><input class="dropzone__input" type="file" name="file" accept=".pdf,.png,.jpg,.jpeg"></div>
  <p class="dropzone__status" id="status"></p></div><button id="send" type="submit">上傳</button></form>
<script>
  // 模仿上傳頁：送出按鈕的字跟著「有沒有選檔」變（這段比 components.js 先掛上）
  (function () {
    var input = document.querySelector(".dropzone__input"), send = document.getElementById("send");
    function sync() { send.textContent = input.files.length ? "上傳" : "先選檔案 ↑"; }
    input.addEventListener("change", sync); sync();
  })();
</script></body></html>"""


def test_sources_keep_old_behaviour_and_add_new():
    js = COMPONENTS.read_text(encoding="utf-8")
    assert "button.textContent.trim().length < 3) return" not in js                       # R-02：兩個字的按鈕不再整個略過
    assert 'if (method === "get") { showBusy(form, event.submitter); return; }' in js   # R-03
    assert "form.dataset.sentAt" in js and "data-allow-repeat" in js                    # 防連點還在，只管 POST
    assert "typeAllowed(file)" in js and "還大一點點" in js       # R-06、R-05
    hint = HINT.read_text(encoding="utf-8")
    assert 'document.addEventListener("submit"' in hint and "download-hint:done" in hint   # R-07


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
        seen = []
        state = {"resume_is_file": True}

        def reply(route):
            request = route.request
            path = request.url.split(SITE, 1)[-1]
            seen.append((request.method, path, request.post_data or ""))
            if path.startswith("/save") or path.startswith("/list"):
                route.fulfill(status=204, body="")              # 不換頁，才看得到按下去之後的樣子
            elif path.startswith("/export.xlsx") or (path.startswith("/resume") and state["resume_is_file"]):
                route.fulfill(status=200, content_type="application/octet-stream", body=b"x" * 2048,
                              headers={"Content-Disposition": "attachment; filename=\"test-only.docx\""})
            elif path.startswith("/resume"):
                route.fulfill(status=200, content_type="text/html",
                              body="<!doctype html><meta charset=utf-8><p id=err>這次沒有存：日期不合理（僅為測試資料）</p>")
            else:
                route.fulfill(status=200, content_type="text/html", body=PAGE)

        tab.route("**/*", reply)                                # 所有網址都在這裡回，不會真的連出去
        tab.goto(SITE + "/")
        tab.add_script_tag(content=COMPONENTS.read_text(encoding="utf-8"))
        tab.add_script_tag(content=HINT.read_text(encoding="utf-8"))
        tab.seen, tab.state = seen, state
        yield tab
        browser.close()


def busy(page, selector):
    return page.get_attribute(selector, "aria-busy")


# ---------- R-02 兩個字的送出按鈕也有反應，而且不撐寬表格 ----------
def test_r02_two_character_post_button_marks_busy_without_changing_width(page):
    before = page.evaluate("document.getElementById('cell').getBoundingClientRect().width")
    page.click("#save")
    assert busy(page, "#save") == "true"
    assert page.inner_text("#save") == "儲存"                    # 不換字
    assert page.evaluate("document.getElementById('save').disabled") is False   # 不停用（停用會吃掉 name／value）
    assert float(page.evaluate("getComputedStyle(document.getElementById('save')).opacity")) < 1   # 看得出變淡
    assert page.evaluate("document.getElementById('cell').getBoundingClientRect().width") == before

    page.click("#long")                                         # 三個字以上照舊換成「處理中…」
    assert page.inner_text("#long") == "處理中…" and busy(page, "#long") == "true"
    page.evaluate("window.dispatchEvent(new Event('pageshow'))")     # 按上一頁回來：全部還原
    assert busy(page, "#save") is None and page.inner_text("#long") == "送出審核"
    assert page.evaluate("document.getElementById('save').hasAttribute('data-busy')") is False


def test_r02_post_double_click_guard_still_blocks_second_send(page):
    page.click("#save")
    page.click("#save")
    assert [item[:2] for item in page.seen if item[1] == "/save"] == [("POST", "/save")]


# ---------- R-03 篩選／搜尋（GET 表單）按下去也有反應；開新分頁、關視窗的不受影響 ----------
def test_r03_get_forms_show_busy_but_new_tab_and_dialog_do_not(page):
    page.click("#search")
    assert busy(page, "#search") == "true" and page.inner_text("#search") == "搜尋"
    page.click("#one")
    assert busy(page, "#one") == "true" and page.inner_text("#one") == "找"
    page.click("#filter")
    assert page.inner_text("#filter") == "處理中…"
    page.click("#search")                                       # GET 不擋連送（使用者改條件再查一次）
    assert len([item for item in page.seen if item[1].startswith("/list")]) == 4

    page.click("#close")                                        # method="dialog"：只是關視窗
    assert busy(page, "#close") is None and page.inner_text("#close") == "關閉"
    with page.context.expect_page():
        page.click("#newtab")                                   # 開新分頁：原頁的按鈕不變
    assert busy(page, "#newtab") is None and page.inner_text("#newtab") == "另開查看"


# ---------- R-05 只超過一點點時不出現兩個一樣的數字；檔案清掉後按鈕的字跟著回去 ----------
def test_r05_barely_over_limit_message_has_no_twin_numbers_and_button_resets(page):
    page.set_input_files(".dropzone__input", {"name": "僅為測試資料.pdf", "mimeType": "application/pdf", "buffer": b"0" * 1026})
    text = page.inner_text("#status")
    assert "還大一點點" in text and text.count("0.0MB") == 1, text
    assert page.inner_text("#send") == "先選檔案 ↑"
    assert page.evaluate("document.querySelector('.dropzone__input').files.length") == 0
    assert page.evaluate("document.querySelector('.dropzone').classList.contains('is-error')")


def test_r05_clearly_over_limit_keeps_both_numbers(page):
    page.set_input_files(".dropzone__input", {"name": "僅為測試資料.pdf", "mimeType": "application/pdf", "buffer": b"0" * 300000})
    text = page.inner_text("#status")
    assert "有 0.3MB，超過上限 0.0MB" in text, text


# ---------- R-06 選檔當下比對副檔名 ----------
def test_r06_wrong_type_is_rejected_when_chosen(page):
    page.set_input_files(".dropzone__input", {"name": "僅為測試資料.txt", "mimeType": "text/plain", "buffer": b"abc"})
    text = page.inner_text("#status")
    assert "不是這裡可以上傳的檔案類型" in text and "只接受 PDF、PNG、JPG 檔" in text, text
    assert "已選擇" not in text
    assert page.evaluate("document.querySelector('.dropzone__input').files.length") == 0
    assert page.inner_text("#send") == "先選檔案 ↑"

    for name, kind in (("僅為測試資料.PDF", "application/pdf"), ("僅為測試資料.jpeg", "image/jpeg"), ("僅為測試資料.png", "")):
        page.set_input_files(".dropzone__input", {"name": name, "mimeType": kind, "buffer": b"abc"})
        if name.lower().endswith(".pdf") and page.locator("dialog.img-edit[open]").count():
            continue
        assert page.inner_text("#status").startswith("已選擇：" + name), page.inner_text("#status")
        assert page.inner_text("#send") == "上傳"


# ---------- R-07 表單式下載也有提示 ----------
def test_r07_form_download_shows_hint_and_restores_button(page):
    with page.expect_download() as got:
        page.click("#word")
    assert got.value.suggested_filename == "test-only.docx"      # 實際存下來的檔名，不是 blob 的一串亂碼
    assert page.get_attribute("a[download]", "download") == "test-only.docx"     # 檔名照伺服器給的
    box = page.locator("[data-download-hint-box]")
    assert "下載完成" in box.inner_text()
    assert busy(page, "#word") is None                          # 不必等滿 6 秒
    assert page.inner_text("#word") == "下載學校格式的實習履歷（Word）"
    posts = [item for item in page.seen if item[1] == "/resume"]
    assert len(posts) == 1 and "action=download" in posts[0][2] and "title=" in posts[0][2]


def test_r07_form_download_falls_back_to_plain_submit_when_answer_is_not_a_file(page):
    page.state["resume_is_file"] = False
    page.click("#word")
    page.wait_for_selector("#err")                              # 照原本的方式再送一次，看到伺服器的訊息頁
    posts = [item for item in page.seen if item[1] == "/resume"]
    assert len(posts) == 2 and all("action=download" in item[2] for item in posts)


def test_r07_get_download_form_uses_hint_and_keeps_query(page):
    with page.expect_download() as got:
        page.click("#export")
    assert got.value.suggested_filename == "test-only.docx"
    assert ("GET", "/export.xlsx?year=114", "") in page.seen
    assert "下載完成" in page.locator("[data-download-hint-box]").inner_text()


def test_r07_resume_template_button_is_marked():
    html = (ROOT / "app" / "templates" / "student_internship_resume.html").read_text(encoding="utf-8")
    assert 'name="action" value="download" data-download-hint' in html
