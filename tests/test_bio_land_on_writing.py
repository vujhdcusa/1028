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
