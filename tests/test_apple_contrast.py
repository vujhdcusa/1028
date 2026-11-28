"""降低透明度、增強對比時毛玻璃改實心（#14、#21）；四處對比不足（#13）。資料僅為合成資料。"""
import pytest

from app.extensions import db
from app.models import User
from tests.mobile_browser import browser, open_page  # noqa: F401（browser 是 fixture）
from tests.test_cloud_storage_routes import login, make_app

GLASS = """() => [...document.querySelectorAll('body *')].filter(e => {
  const f = getComputedStyle(e).backdropFilter; return f && f !== 'none' && e.getBoundingClientRect().width > 1;
}).map(e => String(e.className || e.tagName).slice(0, 30)).slice(0, 6)"""

# 回傳 [字色對底色的對比]；底色從元素往上疊半透明背景算出來
CONTRAST = """selector => {
  const c = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const rgba = v => { c.clearRect(0,0,1,1); c.fillStyle = v; c.fillRect(0,0,1,1); const d = c.getImageData(0,0,1,1).data; return [d[0],d[1],d[2],d[3]/255]; };
  const lum = k => { const f = x => { x /= 255; return x <= .03928 ? x/12.92 : ((x+.055)/1.055)**2.4; }; return .2126*f(k[0])+.7152*f(k[1])+.0722*f(k[2]); };
  const over = (t, u) => [0,1,2].map(i => t[i]*t[3] + u[i]*(1-t[3])).concat(1);
  const e = document.querySelector(selector), stack = [];
  for (let p = e; p; p = p.parentElement) { const col = rgba(getComputedStyle(p).backgroundColor); if (col[3] > 0) stack.push(col); if (col[3] >= .99) break; }
  let base = rgba(getComputedStyle(document.body).backgroundColor); if (base[3] < .5) base = [255,255,255,1];
  for (let i = stack.length - 1; i >= 0; i--) base = over(stack[i], base);
  const a = lum(over(rgba(getComputedStyle(e).color), base)), b = lum(base);
  return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
}"""


def emulate(page, **features):
    session = page.context.new_cdp_session(page)
    session.send("Emulation.setEmulatedMedia",
                 {"features": [{"name": k.replace("_", "-"), "value": v} for k, v in features.items()]})
    page.wait_for_timeout(200)


@pytest.mark.parametrize("feature", [{"prefers_reduced_transparency": "reduce"}, {"prefers_contrast": "more"}])
@pytest.mark.parametrize("path", ["/student/my-data", "/student/graduation-check", "/student/targets"])
def test_glass_becomes_solid(browser, tmp_path, path, feature):
    client = login(make_app(tmp_path))
    with open_page(browser, client, path) as page:
        # 先固定成「沒有要求減少透明度」：這台電腦的 Windows 可能把透明效果關掉了
        emulate(page, prefers_reduced_transparency="no-preference", prefers_contrast="no-preference")
        assert page.evaluate(GLASS), "平常有毛玻璃，這個測試才有意義"
        emulate(page, **feature)
        assert page.evaluate(GLASS) == []
        alphas = page.evaluate("""() => [...document.querySelectorAll('.md-card, .notice, .gd-block, .masthead__inner')]
          .map(e => getComputedStyle(e).backgroundColor)
          .filter(v => /^rgba\\(.*,\\s*0?\\.\\d+\\)$/.test(v) || /\\/\\s*0?\\.\\d+\\)$/.test(v))""")
        assert alphas == [], "卡片和頂端列要改成不透明底"


def inject(page, html, css=None):
    page.evaluate("""([html, css]) => new Promise(done => {
      document.querySelector('main').insertAdjacentHTML('beforeend', html);
      if (!css) return done();
      const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = css; link.onload = done;
      document.head.insertBefore(link, document.querySelector('link[href*="apple-mobile"]'));
    })""", [html, css])


def test_skip_link_is_readable_when_focused(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data") as page:
        page.focus(".skip-link")
        assert page.evaluate(CONTRAST, ".skip-link") >= 4.5


def test_red_tag_on_teacher_pages_is_readable(browser, tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        teacher = User(username="teacher_syn", display_name="合成導師", role="teacher")
        teacher.set_password("pw")
        db.session.add(teacher)
        db.session.commit()
    with open_page(browser, login(app, "teacher_syn"), "/teacher/dashboard") as page:
        inject(page, '<div class="sheet"><span class="tag tag--danger" id="probe">有缺口</span></div>')
        assert page.evaluate(CONTRAST, "#probe") >= 4.5


@pytest.mark.parametrize("color", ["teal", "amber", "blue", "brick", "olive", "stone", "rose"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_calendar_date_block_is_readable(browser, tmp_path, theme, color):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/schedule", storage={"ui-theme": theme}, color_scheme=theme) as page:
        inject(page, f'<ol class="smonth__next-list"><li><a class="smonth__next-item" data-color="{color}">'
                     '<span class="smonth__next-date"><small class="smonth__year" id="year">2026</small>'
                     '<small id="month">12 月</small></span></a></li></ol>')
        assert page.evaluate("getComputedStyle(document.querySelector('#year')).opacity") == "1"
        assert page.evaluate(CONTRAST, "#month") >= 4.5


def test_deleted_text_is_readable_in_dark_mode(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data", storage={"ui-theme": "dark"},
                   color_scheme="dark") as page:
        inject(page, '<div class="f5"><div class="f5-track"><del id="probe">刪掉的字</del></div></div>',
               "/static/css/student-writing-layout.css")
        assert page.evaluate(CONTRAST, "#probe") >= 4.5


def test_user_chosen_glass_is_kept_when_transparency_is_reduced(browser, tmp_path):
    client = login(make_app(tmp_path))
    with open_page(browser, client, "/student/my-data", storage={"ui-glass-v": "40"}) as page:
        emulate(page, prefers_reduced_transparency="reduce", prefers_contrast="no-preference")
        assert page.evaluate(GLASS), "使用者自己調過「玻璃效果」就照他的選擇"
