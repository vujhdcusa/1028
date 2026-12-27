"""走查修正 B 批 R4a：成績單依年級學期收合（合成資料）。"""
from app import create_app
from app.extensions import db
from app.models import LearningCourseRecord, StudentProfile, User


def _client(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        student = User(username="stu", display_name="合成學生", role="student")
        student.set_password("pw")
        db.session.add(student)
        db.session.flush()
        db.session.add(StudentProfile(user_id=student.id, student_no="SYN0001", admission_year=113))
        for year, sem, name, score in [(1, "1", "甲課", 80), (1, "1", "乙課", 90),
                                       (1, "2", "丙課", 70), (2, "1", "丁課", 60)]:
            db.session.add(LearningCourseRecord(
                student_id=student.id, course_name=name, normalized_course_name=name,
                school_year=year, semester=sem, credits=2, score=score, confirmation_status="confirmed"))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "stu", "password": "pw"})
    return client


def test_courses_grouped_in_details_and_only_latest_open(tmp_path):
    # 11-29 起成績單照證照的做法：依專一到專五、上下學期分組，一學期一張卡片＋一個點開視窗（取代原本的展開收合）
    html = _client(tmp_path).get("/student/learning-profile").get_data(as_text=True)
    assert html.count('class="cred-dialog tr-dialog"') == 3  # 三個學期各一個視窗
    assert html.count('class="record-card cred-card"') == 3
    dialogs = html.split('class="cred-dialog tr-dialog"')[1:]
    assert any("丁課" in d.split("</dialog>", 1)[0] for d in dialogs)


def test_group_summary_shows_count_and_average(tmp_path):
    html = _client(tmp_path).get("/student/learning-profile").get_data(as_text=True)
    assert "2 門" in html and "平均 85" in html


# ---- 對齊分頁列：AI 整理頁、專題分析頁（走查 B 批）----
def test_ai_pages_have_page_names_and_shell_aligns_them(tmp_path):
    from app.models import Portfolio
    from tests.test_cloud_storage_routes import login, make_app
    app = make_app(tmp_path)
    with app.app_context():
        student = User.query.filter_by(username="student_syn").one()
        intern = Portfolio(student_id=student.id, title="測試實習", category="internship", status="confirmed")
        proj = Portfolio(student_id=student.id, title="測試專題", category="project", status="confirmed")
        db.session.add_all([intern, proj])
        db.session.commit()
        ids = (intern.id, proj.id)
    client = login(app)
    assert b'data-page="student-record-summary"' in client.get(f"/student/portfolio/{ids[0]}/summarize").data
    assert b'data-page="student-project-analysis"' in client.get(f"/student/portfolio/{ids[1]}/analyze").data
    css = open("app/static/css/student-v2/shell.css", encoding="utf-8").read()
    rule = [l for l in css.splitlines() if 'data-page="student-my-data"' in l and "min(1100px" in l][0]
    assert 'data-page="student-record-summary"' in rule and 'data-page="student-project-analysis"' in rule


def test_workbench_grid_is_centered_and_limited_on_wide_screens():
    css = open("app/static/css/workbench.css", encoding="utf-8").read()
    block = css.split("@media (min-width: 1280px)", 1)[1]
    assert "max-width: 1100px" in block and "margin-inline: auto" in block


# ---- R8 首頁待確認可點、頁名一致、筆數註明 ----
def test_home_pending_is_a_link_and_agent_page_named_like_menu(tmp_path):
    from app.models import Portfolio
    client = _client(tmp_path)
    with client.application.app_context():  # 12-28 E-11：0 筆時首頁不顯示「待確認」，所以先放一筆草稿
        student = User.query.filter_by(username="stu").one()
        db.session.add(Portfolio(student_id=student.id, title="合成草稿", category="service", school_year=1))
        db.session.commit()
    html = client.get("/student/dashboard").get_data(as_text=True)
    assert "待處理" not in html.split('class="today__stats"', 1)[1].split("</p>", 1)[0]
    stats = html.split('class="today__stats"', 1)[1].split("</p>", 1)[0]
    assert '<a class="today__pending" href="/student/files">待確認 <b>' in stats
    todo = client.get("/student/agent/issues").get_data(as_text=True)
    assert "<title>我的待辦" in todo
    assert "小助手規劃</h1>" not in todo


# ---- R11 畢業門檻：自己的缺口在前，校方連結在最下面 ----
def test_graduation_gap_comes_before_official_links(tmp_path):
    html = _client(tmp_path).get("/student/graduation-check").get_data(as_text=True)
    assert html.index('id="gd-top-heading"') < html.index('id="graduation-sources"')
    assert html.index('id="gd-ask"') < html.index('id="graduation-sources"')


# ---- P2：R14、R15 ----
def test_home_activity_maker_short_label_on_phone(tmp_path):
    html = _client(tmp_path).get("/student/dashboard").get_data(as_text=True)
    assert '＋<span class="maker__long">手動記</span>活動' in html
    css = open("app/static/css/student-v2/home-desk.css", encoding="utf-8").read()
    assert ".today .maker .maker__long { display: none; }" in css


def test_tour_invite_text_is_short():
    js = open("app/static/js/components.js", encoding="utf-8").read()
    assert '"需要導覽這一頁嗎？"' in js and "需要導覽【" not in js


# ---- P2：R16、R17、R19 ----
def test_award_cards_stack_filename_and_source_and_gap_typo_fixed(tmp_path):
    tpl = open("app/templates/student_awards.html", encoding="utf-8").read()  # 測試帳號沒有獎狀照片，直接查模板
    # 11-29 起獎狀照證照的做法：卡片寫名稱、說明（檔名）與來源標籤，點開視窗看獎狀
    assert "award-card" in tpl and "award-tag" in tpl and "card.sub" in tpl and "cred-dialog" in tpl
    assert "寫自傳寫" not in open("app/templates/student_gap.html", encoding="utf-8").read()
    ds = open("app/static/css/design-system.css", encoding="utf-8").read()
    assert ".evidence-grid--awards { grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); }" in ds


def test_touch_targets_at_least_44px_in_css():
    def css(path):
        return open(path, encoding="utf-8").read()
    assert "min-height: 44px; min-width: 44px" in css("app/static/css/student-my-data.css").split(".md-card__add", 1)[1].split("}", 1)[0]
    assert '[data-ui="student-v2"] .band__crumbs a { display: inline-flex; align-items: center; min-height: 44px' in css("app/static/css/student-v2/shell.css")
    assert ".hub-chip { display: inline-flex; align-items: center; min-height: 44px; }" in css("app/static/css/agent-hub.css")
    assert ".evidence-tile .link-button { min-height: 44px; min-width: 44px; }" in css("app/static/css/design-system.css")


# ---- P2：R20 ----
def test_phone_small_text_is_scoped_to_student_main_and_token_unchanged():
    shell = open("app/static/css/student-v2/shell.css", encoding="utf-8").read()
    rule = shell.split("R20（走查 B 批，C3 收窄）", 1)[1].split("}", 1)[0]
    assert ":where([data-ui=\"student-v2\"] :is(.page, .work-shell)) :is(p, li):is(.small, .muted)" in rule
    assert "main#main-content" not in rule and "small, p.muted" not in rule
    ds = open("app/static/css/design-system.css", encoding="utf-8").read()
    assert "--fs-xs: .78rem;" in ds  # 全站字級變數不動，教職員頁不受影響
    review = open("app/templates/learning_profile_review.html", encoding="utf-8").read()
    assert 'data-heading-text>{{ heading }}（{{ entries|length }} 門）</span></h4>' in review


# ---- A1：手機分頁列自動捲到目前所在那一格 ----
def test_subnav_current_tab_is_centered_without_scrolling_the_page():
    js = open("app/static/js/student-v2.js", encoding="utf-8").read()
    body = js.split("function centerCurrentSubnavTab()", 1)[1]
    assert '.subnav a[aria-current]' in body
    assert "scroller.scrollTo(" in body and "prefers-reduced-motion: reduce" in body
    assert "scrollIntoView" not in body  # 不用會連整頁一起捲的做法
    assert "centerCurrentSubnavTab();" in body


# ---- C1、C2：桌上筆數說明要符合實際情況 ----
def _desk_summary(html):
    return html.split("<summary>列出桌上的", 1)[1].split("</summary>", 1)[0]


def test_c1_desk_note_only_for_real_cases(tmp_path):
    # 12-01 使用者：括號裡的計算說明太技術，清單標題只留張數
    html = _client(tmp_path).get("/student/dashboard").get_data(as_text=True)
    note = _desk_summary(html)
    assert "合成一張歷年成績" not in note and "（" not in note
    assert "desk__more" not in html                   # 沒超過 24 張就不說


def test_c1_desk_note_mentions_limit_when_over_24(tmp_path):
    from app.models import Portfolio
    client = _client(tmp_path)
    app = client.application
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        for n in range(26):
            db.session.add(Portfolio(student_id=student.id, title=f"活動{n}", category="activity", school_year=4))
        db.session.commit()
    html = client.get("/student/dashboard").get_data(as_text=True)
    assert "桌上放最新的 24 張" in html.split('class="small muted desk__more"', 1)[1].split("</p>", 1)[0]


# 62ff4b16 把目標校系與備審資料拆兩項後，退回的備審改到「備審資料」頁看
def test_c2_pending_note_points_returned_reviews_to_workbench(tmp_path):
    html = _client(tmp_path).get("/student/dashboard").get_data(as_text=True)
    # 12-01 使用者：統計列只留數字，說明移到下一句小字（會收進「?」）
    note = html.split('today__note"', 1)[1].split("</p>", 1)[0]
    assert "被導師退回的備審請到" in note and "/student/workbench" in note


# ---- C5：路線圖平板寬度不被切 ----
def test_c5_route_board_keeps_side_margin_on_tablet():
    css = open("app/static/css/student-v2/home-desk.css", encoding="utf-8").read()
    block = css.split("C5（走查 B 批）", 1)[1]
    assert "@media (min-width: 721px) and (max-width: 1099.98px)" in block
    assert ".route-board { width: calc(100% - 24px); }" in block


# ---- C6：獎狀檔名兩行 ----
def test_c6_award_filename_clamps_to_two_lines():
    css = open("app/static/css/design-system.css", encoding="utf-8").read()
    rule = css.split(".evidence-tile__bar--stack > span {", 1)[1].split("}", 1)[0]
    assert "-webkit-line-clamp: 2" in rule and "white-space: normal" in rule


def test_c8_group_heading_uses_academic_year_when_over_10(tmp_path):
    client = _client(tmp_path)
    with client.application.app_context():
        student = User.query.filter_by(username="stu").one()
        db.session.add(LearningCourseRecord(student_id=student.id, course_name="戊課", normalized_course_name="戊課",
                                            school_year=112, semester="1", credits=2, score=75,
                                            confirmation_status="confirmed"))
        db.session.commit()
    html = client.get("/student/learning-profile").get_data(as_text=True)
    # 11-29 起分組標題改成「專一～專五」：民國學年度用入學年換算，不能寫成「112年級」；換不出來就放「年級不明」
    assert "112年級" not in html and "戊課" in html
    assert "專一" in html  # 小於等於 5 的照舊當年級
