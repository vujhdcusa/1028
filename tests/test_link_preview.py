"""雲端連結嵌入預覽：只認白名單網域，僅為測試資料。"""
import pytest
from flask import render_template_string

from app.services.link_preview import embed_url, source_label
from tests.test_cloud_storage_routes import make_app


@pytest.mark.parametrize("url, expected", [
    ("https://drive.google.com/file/d/AbC_1/view?usp=sharing", "https://drive.google.com/file/d/AbC_1/preview"),
    ("https://www.canva.com/design/DAF1/xyz/view", "https://www.canva.com/design/DAF1/xyz/view?embed"),
    ("https://onedrive.live.com/embed?resid=1", "https://onedrive.live.com/embed?resid=1"),
    ("https://1drv.ms/p/s!abc", None),
    ("https://evil.example/drive.google.com/file/d/x/view", None),
    ("javascript:alert(1)", None),
    ("http://drive.google.com/file/d/AbC_1/view", None),
    ("", None),
    ("https://drive.google.com.evil.com/file/d/x/view", None),
    ("https://evil@drive.google.com/file/d/x/view", None),
    ("https://drive.google.com/file/d/x\n/view", None),
    ("https://drive.google.com/file/d/x\t/view", None),
    ("https://drive.google.com/file/d/x\x00/view", None),
    ("https://user:pw@onedrive.live.com/embed?resid=1", None),
    ("https://onedrive.live.com:8443/embed?resid=1", None),
    ("https://onedrive.live.com/x/embed/y?resid=1", None),
    ("https://onedrive.live.com/embed?resid=1&evil=1&authkey=a#frag", "https://onedrive.live.com/embed?resid=1&authkey=a"),
    ("https://www.canva.com/design/DAF1/xyz/edit", None),
    ("https://www.canva.com/design/DAF1/xyz/view/extra", None),
])
def test_embed_url(url, expected):
    assert embed_url(url) == expected


@pytest.mark.parametrize("url, label", [
    ("https://1drv.ms/p/s!abc", "OneDrive"),
    ("https://drive.google.com/file/d/AbC_1/view", "Google 雲端"),
    ("https://www.canva.com/design/DAF1/xyz/view", "Canva"),
    ("https://example.com/a", "連結"),
])
def test_source_label(url, label):
    assert source_label(url) == label


def test_macro_renders_iframe_only_when_embeddable(tmp_path):
    app = make_app(tmp_path)

    class Ev:
        def __init__(self, url):
            self.external_url = url
            self.display_name = "測試連結"

    tpl = ('{% from "partials/link_preview.html" import link_preview %}'
           '{{ link_preview(ev) }}')
    with app.test_request_context():
        ok = render_template_string(tpl, ev=Ev("https://drive.google.com/file/d/AbC_1/view"))
        no = render_template_string(tpl, ev=Ev("https://1drv.ms/p/s!abc"))
    assert "<iframe" in ok and 'loading="lazy"' in ok and 'referrerpolicy="no-referrer"' in ok
    assert "/file/d/AbC_1/preview" in ok and "在新分頁開啟" in ok
    assert "<iframe" not in no and "在新分頁開啟" in no


def _render(app, url):
    class Ev:
        external_url = url
        display_name = "測試連結"

    tpl = ('{% from "partials/link_preview.html" import link_preview %}'
           '{{ link_preview(ev) }}')
    with app.test_request_context():
        return render_template_string(tpl, ev=Ev())


def test_macro_does_not_link_javascript_or_inject_html(tmp_path):
    app = make_app(tmp_path)
    assert 'href="javascript:' not in _render(app, "javascript:alert(1)")
    assert "<script>" not in _render(app, 'https://example.com/"><script>alert(1)</script>')


def test_macro_accepts_missing_url(tmp_path):
    app = make_app(tmp_path)
    html = _render(app, None)
    assert "<iframe" not in html and "<a " not in html
