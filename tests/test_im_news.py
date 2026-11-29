"""公開首頁「資管科最新活動」：抓官網最新活動訊息與資管科新聞，分六類、依學年分組（11-29 使用者）。

測試一律用假網頁，不連官網。標題是測試用的假標題，僅為測試資料。
"""
import json

import pytest

from app import create_app
from app.extensions import db
from app.services import im_news


def _page(titles, start_id=50000, rcg=16):
    rows = "".join(
        f'<div class="mtitle"><a href="https://im.ukn.edu.tw/p/406-1028-{start_id - i},r{rcg}.php?Lang=zh-tw" title="">\n\t\t{t}\n\t</a></div>'
        for i, t in enumerate(titles))
    return f"<html><body><div id='pageptlist'>{rows}</div>totalPage:1,</body></html>".encode("utf-8")


@pytest.fixture()
def app(tmp_path):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                      "WTF_CSRF_ENABLED": False, "INSTANCE_DIR_OVERRIDE": str(tmp_path)})
    app.instance_path = str(tmp_path)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.mark.parametrize("title,source,expected", [
    ("115學年度專題初審結果", "activity", "project"),
    ("114學年度專題競賽結果公告", "activity", "project"),
    ("1142學年度專題暑(搶)修結果公告", "activity", "project"),
    ("114學年度網頁設計課程檢核相關資訊", "activity", "course"),
    ("113學年度Java程式語言審查(複評)結果", "activity", "course"),
    ("114學年度實習生第四次返校座談會", "activity", "intern"),
    ("114年實習單位錄取名單", "activity", "intern"),
    ("資管科第20屆程式設計比賽成績公告", "activity", "award"),
    ("2024國際創新發明展 康寧資管榮獲二金二銀九銅佳績", "news", "award"),
    ("康寧資管 再傳捷報", "news", "award"),
    ("感謝師恩活動", "news", "event"),
    ("企業參訪 拓展學生視野(二)", "news", "event"),
    ("創造自我亮點-資管科傑出校友", "news", "alumni"),
    ("成長與蛻變", "news", "alumni"),
    ("某個沒看過的公告", "activity", "other"),
])
def test_classify(title, source, expected):
    assert im_news.classify(title, source) == expected


@pytest.mark.parametrize("title,year", [
    ("115學年度專題初審結果", 115),
    ("1142學年度專題暑(搶)修結果公告", 114),
    ("114學年專題複評結果公告", 114),
    ("2024國際創新發明展 康寧資管榮獲佳績", 113),
    ("感謝師恩活動", None),
])
def test_academic_year(title, year):
    assert im_news.academic_year(title) == year


def test_parse_items_reads_titles_links_and_ids():
    items = im_news.parse_items(_page(["115學年度專題初審結果", "114學年度實習生第四次返校座談會"]).decode())
    assert [i["title"] for i in items] == ["115學年度專題初審結果", "114學年度實習生第四次返校座談會"]
    assert items[0]["id"] == 50000 and items[0]["url"].startswith("https://im.ukn.edu.tw/p/406-1028-50000")


def test_refresh_writes_cache_and_groups_by_category_and_year(app):
    pages = {
        "16": _page(["115學年度專題初審結果", "114學年度專題複評結果公告", "114學年度網頁設計課程審查結果",
                     "114學年度網頁設計課程檢核相關資訊", "113學年度專題複評時程公告", "114年實習單位錄取名單"]),
        "337": _page(["感謝師恩活動", "成長與蛻變", "康寧資管 再傳捷報"], start_id=40000, rcg=337),
    }

    def fake_fetch(url):
        return pages["337" if "-337-" in url else "16"] if url.endswith("-1.php?Lang=zh-tw") else _page([])

    assert im_news.refresh(fetcher=fake_fetch, pause=0) is True
    data = im_news.home_data(background=False)
    keys = [c["key"] for c in data["categories"]]
    assert keys[:6] == ["project", "course", "intern", "award", "event", "alumni"]
    project = data["categories"][0]
    assert project["count"] == 3
    assert [y["label"] for y in project["years"]] == ["115 學年度", "114 學年度", "113 學年度"]
    # 今年只有 1 則，前一年也展開；更早的收起來
    assert [y["open"] for y in project["years"]] == [True, True, False]
    # 同一門課檢核排在一起：先「相關資訊」再「審查結果」（官網編號小的在前）
    course = next(c for c in data["categories"] if c["key"] == "course")
    assert [i["title"] for i in course["years"][0]["items"]] == ["114學年度網頁設計課程檢核相關資訊", "114學年度網頁設計課程審查結果"]
    assert data["fetched_at"]


def test_failed_refresh_keeps_previous_cache(app):
    im_news.refresh(fetcher=lambda url: _page(["115學年度專題初審結果"]) if url.endswith("-1.php?Lang=zh-tw") else _page([]), pause=0)

    def broken(url):
        raise OSError("連不上")

    assert im_news.refresh(fetcher=broken, pause=0) is False
    assert im_news.home_data(background=False)["categories"][0]["count"] >= 1


def test_homepage_shows_six_tabs_and_links_to_official_site(app):
    im_news.refresh(fetcher=lambda url: (_page(["115學年度專題初審結果"]) if "-16-1." in url
                                         else _page(["感謝師恩活動"], start_id=40000, rcg=337) if "-337-1." in url
                                         else _page([])), pause=0)
    page = app.test_client().get("/").get_data(as_text=True)
    assert "資管科最新活動" in page
    for label in ("實務專題", "課程檢核", "企業實習", "競賽與榮譽", "科內活動", "學長姊與校友"):
        assert label in page
    assert 'href="https://im.ukn.edu.tw/p/406-1028-50000' in page
    assert "以官網為準" in page


def test_homepage_without_cache_links_to_official_site(app):
    page = app.test_client().get("/").get_data(as_text=True)
    assert "資管科最新活動" in page
    assert "https://im.ukn.edu.tw/p/403-1028-16-1.php" in page
    # 沒有公開公告時，不再顯示空的「最新公告」區
    assert "目前沒有公開的公告" not in page


def test_cache_file_lives_in_instance_folder(app):
    im_news.refresh(fetcher=lambda url: _page(["115學年度專題初審結果"]) if url.endswith("-1.php?Lang=zh-tw") else _page([]), pause=0)
    path = im_news.cache_path()
    assert path.startswith(app.instance_path)
    assert json.load(open(path, encoding="utf-8"))["items"]
