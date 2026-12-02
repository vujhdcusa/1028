"""12-02 使用者：點左邊選單要直接到主要的地方，不要往下捲。自傳頁電腦版打開就停在自傳那章（不是封面）。"""


def test_autobiography_page_lands_on_writing_chapter():
    js = open("app/static/js/bio-fold.js", encoding="utf-8").read()
    body = js.split("function landOnWriting()", 1)[1].split("\n  }\n", 1)[0]
    assert 'classList.contains("pv-writing")' in body and "scrollIntoView" in body
    # 有 #章節、提示訊息、瀏覽器還原捲動位置時不跳
    for guard in ("location.hash", "window.scrollY", "[role=alert]", 'params.delete("program_id")'):
        assert guard in body


def test_phone_chapters_are_not_folded():
    """12-02 使用者：「不要一層又包一層」——手機也不收合章節，全部展開。"""
    js = open("app/static/js/bio-fold.js", encoding="utf-8").read()
    assert "var FOLD = false;" in js
    assert 'classList.toggle("f5-fold", folding.matches)' in js and 'toggle("f5-fold", phone.matches)' not in js


def test_autobiography_focus_mode_hides_topbar_and_has_exit(tmp_path):
    """12-02 使用者：學生趕備審時收起頂端列專心寫，工具列有「退出」。資料僅為合成資料。"""
    css = open("app/static/css/bio-focus.css", encoding="utf-8").read()
    assert ".topbar" in css and ".v3-tabbar" in css and "--bio-stick-top: 0px" in css  # 12-03：貼齊最上面，不留 8px 的縫
    assert "--top-h: 0px" not in css  # 全站共用的變數不能改，左側選單標題列會被壓扁
    from tests.test_cloud_storage_routes import login, make_app
    page = login(make_app(tmp_path)).get("/student/autobiography").get_data(as_text=True)
    if "bio-a4-panel" in page:  # 有 A4 編輯器時才有工具列
        assert "data-f5-exit" in page and "css/bio-focus.css" in page


def test_dark_mode_rules_do_not_paint_white_paper():
    """12-02 使用者：「圖片、字被深色的框蓋住」——深色模式的按鈕、建議框在白紙上要用淺底深字。"""
    css = open("app/static/css/contrast-dark.css", encoding="utf-8").read()
    assert ":is(.pv-paper, .rz-page, .bio-paper, .pv-page) .button--line" in css
    assert ".pv-page-advice { background: #fbf4e6" in css
