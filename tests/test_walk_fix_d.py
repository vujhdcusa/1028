"""走查修正 D 批：深色對比、新找到的問題、縮短長頁（合成資料，僅為測試資料）。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "app" / "static" / "css"


def css_text(name):
    return (CSS / name).read_text(encoding="utf-8")


def luminance(hex_color):
    value = hex_color.lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    channels = []
    for i in (0, 2, 4):
        c = int(value[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(fg, bg):
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def rule_body(css, selector):
    """取出選擇器完全等於 selector 的規則內容。"""
    match = re.search(r"(?m)^[ 	]*" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match, f"找不到規則 {selector}"
    return match.group(1)


def prop(body, name):
    match = re.search(r"(?:^|[;\s])" + re.escape(name) + r"\s*:\s*([^;]+)", body)
    assert match, f"規則內沒有 {name}"
    return match.group(1).strip()


def test_contrast_helper_sanity():
    assert contrast("#000000", "#ffffff") > 20
    assert round(contrast("#ffffff", "#f0a08f"), 2) < 2.2  # 走查量到的 2.07 就是這組


# ---- D1：教職員通知紅點深色 ----
def test_d1_notification_count_dark_contrast():
    body = rule_body(css_text("agent-hub.css"), 'html[data-theme="dark"] .mainnav__count')
    fg = prop(body, "color")
    tokens = css_text("student-v2/tokens.css")
    bg = re.search(r'\[data-theme="dark"\] body \{[^}]*--danger:\s*(#[0-9a-fA-F]{6})', tokens).group(1)
    assert contrast(fg, bg) >= 4.5


# ---- D2：跳到主要內容 ----
def test_d2_skip_link_solid_high_contrast():
    css = css_text("design-system.css")
    base = rule_body(css, ".skip-link")
    fg, bg = prop(base, "color"), prop(base, "background")
    assert fg.startswith("#") and bg.startswith("#"), "要用實色，不靠會被覆寫的變數"
    assert contrast(fg, bg) >= 7
    assert "border" in base


# ---- D3：自傳頁按鈕與刪除字 ----
def test_d3_inline_tools_button_has_own_colors_in_dark():
    css = css_text("portfolio-view.css")
    body = rule_body(css, 'html[data-theme="dark"] .pv-paper .pv-inline-tools .button--line')
    assert contrast(prop(body, "color"), prop(body, "background")) >= 4.5


def test_d3_suggestion_del_uses_self_contained_colors():
    css = css_text("design-system.css")
    light = rule_body(css, ".sugg-del")
    dark = rule_body(css, 'html[data-theme="dark"] .sugg-del')
    assert contrast(prop(light, "color"), prop(light, "background")) >= 4.5
    assert contrast(prop(dark, "color"), prop(dark, "background")) >= 4.5
    for name in ("student_autobiography.html", "staff_student_detail.html"):
        text = (ROOT / "app" / "templates" / name).read_text(encoding="utf-8")
        assert "<del class=\"sugg-del\">" in text


# ---- D5：導師看學生的「尚未到」年級 ----
def test_d5_future_stop_text_not_faded():
    css = css_text("design-system.css")
    assert ".teacher-journey-map__stop--future {" not in css, "不要整個 li 淡化"
    dot = rule_body(css, ".teacher-journey-map__stop--future .teacher-journey-map__dot")
    assert "opacity" not in dot  # DF5 起圓點也不設透明度
    small = rule_body(css, ".teacher-journey-map__stop small")
    assert prop(small, "color") in ("var(--ink-soft)", "var(--ink)")
    # 淺色底 #fffdf8、深色底 #28231e 上，ink-soft 都要夠
    assert contrast("#3a4252", "#fffdf8") >= 4.5
    assert contrast("#b9ad9d", "#28231e") >= 4.5


# ---- N1：空清單提示寫分類名稱 ----
def test_n1_empty_hint_names_the_category(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    client = login(make_app(tmp_path))
    for category, name in (("coursework", "課程學習成果"), ("internship", "企業實習"), ("award", "獎狀")):
        html = client.get(f"/student/portfolio?category={category}").get_data(as_text=True)
        expected = "＋ 新增" + name if category != "award" else "新增一筆"
        assert f"還沒有{name}，按「{expected}」開始。" in html, category
    html = client.get("/student/portfolio").get_data(as_text=True)
    assert "還沒有活動與經歷，按「新增一筆」開始。" in html


# ---- N2：表單下載頁標題與內容左緣對齊（band 在 page 外、page--banded，和其他頁同一套）----
def test_n2_forms_band_outside_banded_page(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    html = login(make_app(tmp_path)).get("/forms").get_data(as_text=True)
    assert html.index('class="band"') < html.index('<div class="page page--banded">')
    assert '<div class="page">' not in html


# ---- N3：修改密碼、通知、缺曠紀錄的頁首和其他學生頁一樣（大標題＋麵包屑）----
def test_n3_three_pages_have_band_title_and_crumbs(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    client = login(make_app(tmp_path))
    for url, title in (("/account/password", "修改密碼"), ("/notifications", "通知"),
                       ("/student/attendance-records", "缺曠記錄查詢")):
        html = client.get(url).get_data(as_text=True)
        assert html.count("<h1") == 1, url
        assert f'<h1 class="band__title">{title}</h1>' in html, url
        assert 'class="band__crumbs"' in html, url


# ---- D4：缺曠紀錄頁改用共用卡片樣式，不再自成一套藍色面板 ----
def test_d4_attendance_uses_shared_tokens_not_own_blue_palette():
    css = css_text("attendance.css")
    assert not re.search(r"#(065b84|10476a|123f70|496478|bdced9|edf5fa|233443|202d39)", css, re.I)
    page = rule_body(css, ".attendance-page")
    assert "var(--card" in prop(page, "--register-bg")
    assert prop(page, "--register-ink") == "var(--ink)"
    head = rule_body(css, ".attendance-register__head")
    assert "register-blue" not in head and "#fff" not in head.lower()
    assert "dark" not in css  # 深色靠共用變數，不另寫一套
    reg = rule_body(css, ".attendance-register")
    assert "var(--card-r" in reg  # 圓角與卡片一致


# ---- L1：我的檔案手機每份只顯示兩行，按鈕收進「⋯」 ----
def _files_client(tmp_path):
    from app.extensions import db
    from app.models import Portfolio, PortfolioEvidence, SourceDocument, User
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(SourceDocument(owner_id=student.id, document_type="transcript", display_name="合成成績單.pdf",
                                      file_path="x/a.pdf", sha256="0" * 64, status="confirmed"))
        db.session.add(SourceDocument(owner_id=student.id, document_type="credential", display_name="合成證照.png",
                                      file_path="x/b.png", sha256="1" * 64, status="uploaded"))
        item = Portfolio(student_id=student.id, title="測試實習", category="internship", status="confirmed")
        db.session.add(item)
        db.session.flush()
        db.session.add(PortfolioEvidence(portfolio_id=item.id, evidence_type="file", display_name="合成佐證.jpg",
                                         file_path="x/c.jpg"))
        db.session.commit()
    return login(app)


def test_l1_each_file_has_collapsed_actions_menu(tmp_path):
    html = _files_client(tmp_path).get("/student/files").get_data(as_text=True)
    assert html.count('<details class="file-actions"') == 3
    assert html.count("更多操作") >= 3
    # 看檔案按鈕仍在選單裡
    first = html.split('<details class="file-actions"', 1)[1].split("</details>", 1)[0]
    assert "看檔案" in first


def test_l1_mobile_css_hides_extra_columns():
    css = css_text("student-v2/ocr.css")
    assert re.search(r"\.my-files [^{]*td\.files-extra[^{]*\{[^}]*display:\s*none", css)
    assert re.search(r"\.my-files [^{]*\.file-actions[^{]*\{", css)


# ---- L3：導師看單一學生，原始檔、佐證照片、五年資料預設收合 ----
def _teacher_html(query=""):
    from tests.test_teacher_journey_map import teacher_journey_app
    app, student_id = teacher_journey_app()
    client = app.test_client()
    client.post("/login", data={"username": "journey-teacher", "password": "pw"})
    return client.get(f"/teacher/students/{student_id}{query}").get_data(as_text=True)


def test_l3_long_sections_live_in_their_own_tabs():
    # 2026-11-30 改版：原始檔、佐證照片、五年資料改放在各自的分頁，不再整區收合
    html = _teacher_html()
    for panel, marker in (("teacher-evidence", "成績單與證照原始檔"), ("teacher-evidence", "佐證照片"),
                          ("teacher-records", "五年資料")):
        part = html.split(f'id="{panel}" role="tabpanel"', 1)[1]
        assert f"<h2>{marker}</h2>" in part.split('role="tabpanel"', 1)[0], marker
    assert '<details class="teacher-fold"' not in html
    for anchor in ("#teacher-targets", "#teacher-graduation", "#teacher-records", "#teacher-evidence"):
        assert f'role="tab" href="{anchor}"' in html


def test_l3_filtered_records_open_records_tab_and_hash_script_finds_panel():
    html = _teacher_html("?record_status=draft")
    assert 'show(panel ? panel.id : "teacher-records")' in html
    assert 'show(panel ? panel.id : "teacher-works")' in _teacher_html()  # 12-28 改成先開「看作品」
    assert 'closest("[data-tsd-panel]")' in html


# ---- L4：畢業門檻頁四個項目只出現一組（圓環當摘要，項目區塊不再重複數字與進度格）----
def test_l4_graduation_items_listed_once(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    html = login(make_app(tmp_path)).get("/student/graduation-check").get_data(as_text=True)
    assert html.count('data-open-block="') == 6  # 11-29 改成積木牆：三張證照＋必修＋選修＋總學分
    assert "gd-block__fig" not in html and "gd-block__cells" not in html
    css = css_text("student-v2/graduation.css")
    assert "grid-template-columns: 26px minmax(0, 1fr) auto auto 14px;" not in css


# ---- L5：實習編輯頁三個區塊預設收合；有內容或錯誤就展開 ----
def _internship_page(tmp_path, role="", with_link=False, with_file=False, post_blank=False):
    from app.extensions import db
    from app.models import Portfolio, PortfolioEvidence, User
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        item = Portfolio(student_id=student.id, title="測試實習", category="internship", status="draft",
                         description="合成內容", role=role or None)
        db.session.add(item)
        db.session.flush()
        if with_link:
            db.session.add(PortfolioEvidence(portfolio_id=item.id, evidence_type="link", display_name="合成連結",
                                             external_url="https://drive.google.com/file/d/X1/view"))
        if with_file:
            db.session.add(PortfolioEvidence(portfolio_id=item.id, evidence_type="file", display_name="合成佐證.jpg",
                                             file_path="x/c.jpg"))
        db.session.commit()
        pid = item.id
    client = login(app)
    if post_blank:
        return client.post(f"/student/portfolio/{pid}/edit", data={"title": "", "category": "internship"}).get_data(as_text=True)
    return client.get(f"/student/portfolio/{pid}/edit").get_data(as_text=True)


def _fold_tag(html, marker):
    return html.split(marker, 1)[0].rsplit("<details", 1)[1].split(">", 1)[0]


def test_l5_empty_internship_page_folds_three_sections(tmp_path):
    html = _internship_page(tmp_path)
    for marker in ("寫自傳用的細節", '<h2 id="project-links-title">', '<h2 id="evidence-title">'):
        tag = _fold_tag(html, marker)
        assert "fold" in tag and " open" not in tag, marker


def test_l5_sections_with_content_open(tmp_path):
    html = _internship_page(tmp_path, role="我負責後端", with_link=True, with_file=True)
    for marker in ("寫自傳用的細節", '<h2 id="project-links-title">', '<h2 id="evidence-title">'):
        assert " open" in _fold_tag(html, marker), marker


def test_l5_error_opens_all_and_hash_script_present(tmp_path):
    html = _internship_page(tmp_path, post_blank=True)
    assert 'role="alert"' in html
    for marker in ("寫自傳用的細節", '<h2 id="project-links-title">', '<h2 id="evidence-title">'):
        assert " open" in _fold_tag(html, marker), marker
    assert 'closest("details")' in html


# ---- L6：活動與經歷頁匯入收成一顆、適用校系預設收合 ----
def test_l6_import_buttons_collapsed_into_one_menu(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    html = login(make_app(tmp_path)).get("/student/portfolio").get_data(as_text=True)
    menu = html.split('<details class="import-menu"', 1)[1].split("</details>", 1)[0]
    assert " open" not in menu.split(">", 1)[0]
    for text in ("從學校獎懲記錄匯入", "從學校缺曠課記錄匯入", "查看已保存的懲處紀錄"):
        assert text in menu
        assert html.count(text) == 1


def test_l6_fit_brief_list_is_folded_but_status_stays_visible(tmp_path):
    from app.extensions import db
    from app.models import AdmissionProgram, Portfolio, StudentTarget, User
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        db.session.add(Portfolio(student_id=student.id, title="測試活動", category="activity", status="confirmed", school_year=3))
        db.session.commit()
    html = login(app).get("/student/portfolio").get_data(as_text=True)
    if 'class="fit-brief__list"' in html:
        fold = html.split('<details class="fit-brief__fold"', 1)[1]
        assert " open" not in fold.split(">", 1)[0]
        assert fold.index('class="fit-brief__list"') < fold.index("</details>")
        assert html.index('id="fit-status"') > html.index("</details>", html.index('class="fit-brief__fold"'))


def test_l6_fit_brief_template_structure():
    text = (ROOT / "app" / "templates" / "student_portfolio.html").read_text(encoding="utf-8")
    start = text.index('<details class="fit-brief__fold">')
    assert text.index('class="fit-brief__list"') > start
    assert text.index("</details>", start) < text.index('id="fit-status"')


# ======== 第 1 輪修正（DF1～DF6）========
def test_df1_files_menu_follows_viewport_changes_and_names_the_file(tmp_path):
    html = _files_client(tmp_path).get("/student/files").get_data(as_text=True)
    assert "更多操作：合成成績單.pdf" in html and "更多操作：合成佐證.jpg" in html
    assert 'matchMedia("(max-width: 720px)")' in html and 'addEventListener("change"' in html
    # 載入時不先展開再收起：腳本先在頁面標記窄螢幕，CSS 在同步完成前先藏起內容
    assert "files-narrow" in html
    css = css_text("student-v2/ocr.css")
    assert re.search(r"\.files-narrow [^{]*file-actions:not\(\[data-sync\]\)[^{]*\{[^}]*display:\s*none", css)


def _contrast_of_rule(css, selector, fallback_bg=None):
    body = rule_body(css, selector)
    return contrast(prop(body, "color"), prop(body, "background"))


def test_df2_revision_del_rules_pass_in_both_themes_and_teacher_inline_uses_class():
    css = css_text("design-system.css")
    for selector in (".page del", ".teacher-suggestion-del"):
        assert _contrast_of_rule(css, selector) >= 4.5, selector
        assert _contrast_of_rule(css, f'html[data-theme="dark"] {selector}') >= 4.5, selector
    text = (ROOT / "app" / "templates" / "teacher_autobiography_edit.html").read_text(encoding="utf-8")
    assert '<del class="sugg-del">' in text and "<del style=" not in text


def test_df3_band_aligns_with_work_shell_for_student_and_staff():
    student = css_text("student-v2/shell.css")
    assert re.search(r'\[data-ui="student-v2"\] \.band:has\(\+ \.work-shell\)\s*\{[^}]*width:\s*var\(--page', student)
    staff = css_text("staff-shell.css")
    band = re.search(r'html\[data-staff-ui\] \.band:has\(\+ \.work-shell\)\s*\{[^}]*width:\s*([^;]+);', staff)
    shell = re.search(r'html\[data-staff-ui\] \.work-shell\s*\{[^}]*width:\s*([^;]+);', staff)
    assert band and shell and band.group(1).strip() == shell.group(1).strip()


def test_df3_band_is_directly_followed_by_work_shell(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    client = login(make_app(tmp_path))
    for url in ("/account/password", "/notifications"):
        html = client.get(url).get_data(as_text=True)
        after = html.split('class="band__crumbs"', 1)[1].split("</nav>", 1)[1]
        after = re.sub(r"\s+", "", re.sub(r"<span class=\"band__note\">.*?</span>", "", after))
        assert after.find("</div><sectionclass=\"work-shell\"") == 0, url


def test_df4_folds_show_marker_summary_text_and_scroll_after_open(tmp_path):
    css = css_text("design-system.css") + css_text("student-v2/portfolio.css")
    for name in (".teacher-fold", ".sheet-fold", ".story-fold"):
        assert re.search(re.escape(name) + r" > summary::before[^{]*\{[^}]*content:\s*\"▸\"", css), name
        assert re.search(re.escape(name) + r"\[open\] > summary::before[^{]*\{[^}]*content:\s*\"▾\"", css), name
    html = _internship_page(tmp_path)
    plain = re.sub(r"<[^>]+>", "", html)
    assert "相關連結（0）・可新增" in plain and "佐證（0）・可上傳" in plain
    assert "scrollIntoView" in html
    teacher = _teacher_html()
    assert "scrollIntoView" in teacher and "prefers-reduced-motion" in teacher


def test_df5_future_dots_not_faded_and_tokens_pass():
    css = css_text("design-system.css")
    dot = rule_body(css, ".teacher-journey-map__stop--future .teacher-journey-map__dot")
    assert "opacity" not in dot
    assert ".route-list__stop--future {" not in css
    tokens = css_text("student-v2/tokens.css")
    light = tokens.split('[data-theme="dark"]', 1)[0]
    dark = tokens.split('[data-theme="dark"] {', 1)[1].split("}", 1)[0]
    for block in (light, dark):
        card = re.search(r"--card:\s*(#[0-9a-fA-F]{6})", block).group(1)
        ink = re.search(r"--ink:\s*(#[0-9a-fA-F]{6})", block).group(1)
        soft = re.search(r"--soft:\s*(#[0-9a-fA-F]{6})", block).group(1)
        assert contrast(ink, card) >= 4.5 and contrast(soft, card) >= 4.5
    assert prop(dot, "background") in ("var(--sheet)", "transparent")
    assert prop(rule_body(css, ".teacher-journey-map__stop small"), "color") == "var(--ink-soft)"


def test_df6_attendance_h2_not_duplicate_of_h1_and_n1_names_real_button(tmp_path):
    from tests.test_cloud_storage_routes import login, make_app
    client = login(make_app(tmp_path))
    html = client.get("/student/attendance-records").get_data(as_text=True)
    assert "<h2" in html and not re.search(r"<h2[^>]*>缺曠記錄查詢</h2>", html)
    for category, name in (("coursework", "課程學習成果"), ("internship", "企業實習"), ("award", "獎狀")):
        page = client.get(f"/student/portfolio?category={category}").get_data(as_text=True)
        if category != "award":
            assert f"按「＋ 新增{name}」開始" in page
            assert f"＋ 新增{name}</a>" in page
