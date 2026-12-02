"""12-02 使用者：畢業門檻頁要一直往下捲 → 頂端黏一列區塊切換鈕，點了直接跳。資料僅為合成資料。"""
import re

from tests.test_cloud_storage_routes import login, make_app


def test_graduation_page_has_jumpbar_with_working_targets(tmp_path):
    page = login(make_app(tmp_path)).get("/student/graduation-check").get_data(as_text=True)
    bar = page.split("data-section-jumpbar", 1)[1].split("</nav>", 1)[0]
    targets = re.findall(r'href="#([\w-]+)"', bar)
    assert len(targets) == 7
    for target in targets:  # 頁面上有的區塊都標了 data-jump-target（跳過去停在切換鈕下面）
        if 'id="%s"' % target in page:
            assert re.search(r'id="%s" data-jump-target' % target, page), target
        else:  # 只有進度圖會因為沒有學分資料而不出現；JS 會把那顆拿掉
            assert target == "gchart-title"
    assert "link.remove()" in open("app/static/js/section-jumpbar.js", encoding="utf-8").read()
    assert "js/section-jumpbar.js" in page and "css/section-jumpbar.css" in page
