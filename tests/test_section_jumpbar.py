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


def test_targets_matching_schedule_pages_have_jumpbar(tmp_path):
    """12-02 使用者：二技校系、升學規劃（推薦排序）、時程三頁也加區塊切換鈕；推薦排序的逐間理由預設展開（不要一層包一層）。"""
    client = login(make_app(tmp_path))
    for path in ("/student/targets?track=twotech", "/student/matching", "/student/schedule"):
        page = client.get(path).get_data(as_text=True)
        assert "data-section-jumpbar" in page and "js/section-jumpbar.js" in page, path
        bar = page.split("data-section-jumpbar", 1)[1].split("</nav>", 1)[0]
        for target in re.findall(r'href="#([\w-]+)"', bar):  # 頁面上有的區塊都標了 data-jump-target
            if 'id="%s"' % target in page:
                assert re.search(r'id="%s" data-jump-target' % target, page), (path, target)
    schedule = client.get("/student/schedule").get_data(as_text=True)
    assert "跳到我的校系時程 ↓" not in schedule
    assert '<details class="match-cards mb-1" open' in open("app/templates/student_matching.html", encoding="utf-8").read()


def test_map_page_has_region_jumpbar(tmp_path):
    """12-14 使用者：地圖找學校約 7 個畫面高 → 頂端切換鈕，點地區跳到那一區第一所；被篩掉的地區那顆收起來。假資料，僅為測試資料。"""
    from app.extensions import db
    from app.models import SystemSetting
    from tests import test_school_directory as sd

    app = next(sd.app.__wrapped__(tmp_path))
    with app.app_context():
        db.session.add(SystemSetting(key="show_new_layout", value="1"))
        db.session.commit()
    client = sd.login(app, "stu")
    page = client.get("/student/targets?view=map").get_data(as_text=True)
    bar = page.split("data-section-jumpbar", 1)[1].split("</nav>", 1)[0]
    assert "data-jump-hide-hidden" in bar
    targets = re.findall(r'href="#([\w-]+)"', bar)
    assert targets[:2] == ["target-explorer-title", "school-map-title"] and len(targets) >= 4
    for target in targets:
        assert re.search(r'id="%s" data-jump-target' % target, page), target
    # 每個地區的那一顆，指到清單裡同一區的第一所
    for index, region in re.findall(r'href="#school-region-(\d+)" data-jump-first=\'[^\']*data-region="([^"]+)"', bar):
        assert '<li class="school-list__item" data-region="%s" id="school-region-%s"' % (region, index) in page
    script = open("app/static/js/section-jumpbar.js", encoding="utf-8").read()
    assert "data-jump-first" in script and "data-jump-hide-hidden" in script
    assert 'if (hideHidden) window.addEventListener("load"' in script  # 清單收成 10 所之後要再算一次，點不到的地區不能留在列上
    # 二技、插大清單頁不放這一列（它們有自己的三顆）
    assert "data-jump-hide-hidden" not in client.get("/student/targets?track=twotech").get_data(as_text=True)


def test_home_has_jumpbar_with_working_targets(tmp_path):
    """12-14 使用者：學生首頁約 3 個畫面高 → 頂端切換鈕；新版只留入口時沒有「五年資料夾」，那顆由 JS 拿掉。"""
    page = login(make_app(tmp_path)).get("/student/dashboard").get_data(as_text=True)
    assert "js/section-jumpbar.js" in page and "css/section-jumpbar.css" in page
    bar = page.split("data-section-jumpbar", 1)[1].split("</nav>", 1)[0]
    targets = re.findall(r'href="#([\w-]+)"', bar)
    assert targets[:3] == ["today-title", "desk-title", "route-heading"]  # 拼圖桌平常收著，不是捲得到的一區
    found = [target for target in targets if 'id="%s"' % target in page]
    assert found[:3] == targets[:3] and len(found) >= 4  # 最後一區：目標校系或五年資料夾，至少有一個
    for target in found:
        assert re.search(r'id="%s" data-jump-target' % target, page), target
    assert page.index("data-section-jumpbar") < page.index('class="today"')  # 放在各區塊外面，才黏得住整頁
