"""到各校招生網站找簡章連結（2026-11-27）：不靠 AI 搜尋，任何一家 AI 設定都能巡查。（僅為測試資料）"""
import pytest

from app import create_app
from app.extensions import db
from app.models import PublicSource
from app.services import school_site_crawler as crawler

PAGE = """
<html><body>
<a href="/files/116-twotech.pdf">116學年度二技日間部申請入學招生簡章</a>
<a href="https://admission.example.edu.tw/transfer.pdf">115學年度第2學期轉學生招生簡章</a>
<a href="/grad.pdf">116學年度碩士班招生簡章</a>
<a href="/news">最新消息</a>
<a href="https://evil.example.com/twotech.pdf">二技招生簡章（非官方）</a>
</body></html>
"""


@pytest.fixture()
def app():
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        db.create_all()
        yield app


def test_brochure_links_keep_only_official_twotech_or_transfer_brochures():
    links = crawler.brochure_links(PAGE, "https://admission.example.edu.tw/")
    urls = [url for _title, url in links]
    assert urls == ["https://admission.example.edu.tw/files/116-twotech.pdf",
                    "https://admission.example.edu.tw/transfer.pdf"]


FILTER_PAGE = """
<html><body>
<a href="/t/115summer.pdf">115暑轉（定案）簡章</a>
<a href="/t/114summer.pdf">114暑轉簡章（定案）</a>
<a href="/t/113summer.pdf">113暑轉簡章（核定版）</a>
<a href="/t/116twotech.pdf">116學年度二技招生簡章</a>
<a href="/docs/veteran.pdf">進修部_退除役官兵簡章</a>
<a href="https://recruit.example.edu.tw/">二技轉學招生簡章</a>
</body></html>
"""


def test_brochure_links_keep_latest_year_and_skip_veteran_and_home_pages():
    links = crawler.brochure_links(FILTER_PAGE, "https://recruit.example.edu.tw/")
    urls = [url for _title, url in links]
    assert urls == ["https://recruit.example.edu.tw/t/115summer.pdf",
                    "https://recruit.example.edu.tw/t/116twotech.pdf"]


def test_crawl_registers_new_links_once_and_survives_broken_sites(app):
    schools = [("測試科技大學", "https://admission.example.edu.tw/"), ("連不上大學", "https://down.example.edu.tw/")]

    def fake_fetch(url):
        if "down" in url:
            raise TimeoutError("逾時")
        return PAGE.encode("utf-8"), "text/html"

    first = crawler.crawl(fetch=fake_fetch, schools=schools)
    assert len(first["added"]) == 2 and first["opened"] == 1 and first["failed"] == ["連不上大學（TimeoutError）"]
    assert all(source.name.startswith(crawler.SOURCE_PREFIX + "測試科技大學") for source in PublicSource.query.all())
    second = crawler.crawl(fetch=fake_fetch, schools=schools)
    assert second["added"] == [] and second["already_known"] == 2 and PublicSource.query.count() == 2


def test_crawl_skips_network_in_tests_without_fake_fetch(app):
    assert crawler.crawl()["schools"] == 0


def test_school_list_comes_from_official_admission_sites(app):
    rows = crawler.school_admission_urls()
    assert len(rows) >= 50 and all(".edu.tw" in url or ".gov.tw" in url for _school, url in rows)
    assert len({url for _school, url in rows}) == len(rows)
