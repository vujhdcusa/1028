"""招生管道 Agent（2026-12-13 使用者：全部學校都補，每個管道一個 Agent、各自的按鈕）。

AI、搜尋、連線一律用假物件。以下學校、簡章、網址皆僅為測試資料。
"""
import json

import pytest

from app.extensions import db
from app.models import AdmissionProgram, AdmissionRequiredForm, AgentTask
from app.services import admission_agent_service as base
from app.services import admission_channel_agents as channels
from app.services import admission_forms_agent as forms
from app.services import agent_skills
from app.services.gemini_client import AIUnavailable
from tests.test_admission_agent import admin, app  # noqa: F401  (app 是 fixture)

SITE, HOME = "https://exam.test.edu.tw", "https://exam.test.edu.tw/home"
BROCHURE, WINNERS = f"{SITE}/115.pdf", f"{SITE}/winners.pdf"
LIST = f"{channels.TECHADMI}historical/hist115/edutype_list.php?type=2&type2=comd02&yy=115"
PAGES = ["測試科技大學 115 學年度 二技進修部 單獨招生 簡章", "資訊管理系 夜間班 名額 30 名 上課時間為週一至週五晚上", "計分方式 在校成績 40% 書面審查 60%",
         "報名資格", "日程", "報到", "附錄", "附表"]
FILES = {BROCHURE: PAGES, WINNERS: ["測試科技大學 115 學年度 二技進修部 錄取名單 依簡章辦理。正取生請於期限內完成報到，逾期視同放棄。"]}
WEB = {
    LIST: '<a href="edutype_list_detail.php?type=2&type2=comd02&school=1&item=dd&yy=115">測試科技大學</a>',
    f"{channels.TECHADMI}historical/hist115/edutype_list_detail.php?type=2&type2=comd02&school=1&item=dd&yy=115":
        '招生校系(科)組<a href="detail.php?pid=2211&yy=115">資訊管理系(夜間班)</a><a href="detail.php?pid=2211&yy=115">30 名</a>'
        '<a href="detail.php?pid=2212&yy=115">護理系</a><a href="detail.php?pid=2212&yy=115">50 名</a>',
    f"{channels.TECHADMI}historical/hist115/detail.php?pid=2211&yy=115": f'<a href="{HOME}">本校招生網頁</a>',
    HOME: '<a href="/winners.pdf">115 學年度二技錄取名單</a><a href="/115.pdf">115 學年度進修部二技簡章</a>',
}
ANSWER = {"departments": [{"number": 1, "page": 2, "items_page": 3, "items": [
    {"name": "在校成績", "weight": 40, "categories": ["grades"]}, {"name": "書面審查", "weight": 60, "categories": ["不存在的類別"]}]}]}


@pytest.fixture(autouse=True)
def fake_pdf(monkeypatch):
    monkeypatch.setattr(forms, "_pdf_pages", lambda content: FILES[content.decode().removeprefix("%PDF-")])
    monkeypatch.setattr(base, "resolve_url", lambda url: url)


def clean():
    """示範校系連同評分項目都清掉，免得編號重複用到舊項目。"""
    for program in AdmissionProgram.query.all():
        db.session.delete(program)
    db.session.commit()


def fetch(url):
    if url in FILES:
        return f"%PDF-{url}".encode(), "application/pdf"
    if url in WEB:
        return f"<meta charset=utf-8>{WEB[url]}".encode(), "text/html"
    raise OSError("連不上")


def script(*choices):
    """照順序回答的假 AI。"""
    left = list(choices)
    return lambda goal, steps, tools: left.pop(0) if left else {"finish": "找不到"}


def use(tool, **args):
    return {"tool": tool, "args": args}


def hunt(decide, start=(HOME,)):
    return channels.hunt_brochure("測試科技大學", "night", 115, list(start), fetch,
                                  lambda query: {"sources": [{"title": "x", "uri": "https://evil.com/a.pdf"}]}, decide)


def answer(prompt, schema):
    return ANSWER if "資訊管理系(夜間班)" in prompt else {"departments": []}


def run(user, decide=None, generate=answer, school=None):
    task = AgentTask(task_type=channels.TASK_TYPE, requester_id=user.id, target_type="night", target_id=115, status="running")
    db.session.add(task)
    db.session.commit()
    return channels.run(task, "night", 115, school, fetch, generate, lambda query: {"sources": []}, decide)


def test_the_ai_decides_the_route_and_only_seen_official_urls_can_be_opened():
    brochure, steps, _ = hunt(script(use("open_pdf", url=BROCHURE), use("open_page", url=HOME), use("open_pdf", url=BROCHURE),
                                     use("adopt", urls=BROCHURE)))

    assert brochure["url"] == BROCHURE and len(brochure["pages"]) == 8
    assert "只能打開" in steps[0]           # 還沒在頁面上看到的網址不能直接打開
    assert hunt(script(use("search_web", query="q"), use("open_pdf", url="https://evil.com/a.pdf")))[0] is None


def test_result_lists_are_refused_and_giving_up_early_gets_one_more_try():
    brochure, steps, said = hunt(script(use("open_page", url=HOME), use("open_pdf", url=WINNERS), use("adopt", urls=WINNERS),
                                        {"finish": "還沒公告"}, use("open_pdf", url=BROCHURE), {"finish": "真的沒有"}))

    assert brochure is None and said == "真的沒有"
    assert any("錄取名單" in step for step in steps) and any("換一條路" in step for step in steps)


def test_a_short_file_is_questioned_once_because_the_rest_may_be_in_another_file(monkeypatch):
    monkeypatch.setitem(FILES, BROCHURE, [*PAGES[:2], "報名資格"])
    brochure, steps, _ = hunt(script(use("open_page", url=HOME), use("open_pdf", url=BROCHURE), use("adopt", urls=BROCHURE),
                                     use("adopt", urls=BROCHURE)))

    assert brochure and any("只是簡章的一部分" in step for step in steps)


def test_run_saves_every_official_department_as_candidate_and_items_only_when_the_brochure_says_so(app):
    user = admin(app)
    with app.app_context():
        clean()
        result = run(user).result_json
        rows = {row.department_name: row for row in AdmissionProgram.query}

        assert result["programs"] == 2 and result["scored"] == 1 and result["schools"][0]["status"] == "found"
        assert {row.status for row in rows.values()} == {"candidate"}
        items = rows["資訊管理系(夜間班)"].items
        assert [(i.weight_percent, i.mapped_categories, i.mapping_status) for i in items] == [(40, "grades", "pending"), (60, "", "pending")]
        assert not rows["護理系"].items         # AI 沒回答的科系只留名單，不補、不猜
        assert run(user).result_json["added"] == 0 and AdmissionProgram.query.count() == 2


def test_weights_that_are_not_on_that_page_or_do_not_add_up_are_dropped():
    good = [{"name": "成績", "weight": 40}, {"name": "書審", "weight": 60}]
    assert len(channels.check_items(good, "成績 40% 書審 60%")) == 2
    assert len(channels.check_items(good, "成績 書審 40% 60%")) == 2 and len(channels.check_items(good, "成績 書審 占分（%） 40 60")) == 2
    assert channels.check_items(good, "第 40 頁 60 名 成績與書審合計 100%") == []       # 頁碼、名額剛好同數字不算
    assert channels.check_items(good, "成績與書審") == []
    assert channels.check_items([{"name": "成績", "weight": 40}], "40%") == []


def test_ai_failure_falls_back_to_the_fixed_order_and_existing_programs_stay(app):
    user = admin(app)

    def broken(*args):
        raise AIUnavailable("額度用完")

    with app.app_context():
        clean()
        db.session.add(AdmissionProgram(program_code="MINE", admission_year=115, school_name="測試科技大學", department_name="護理系",
                                        admission_category="進修部單獨招生", status="published", source_note="人工核對"))
        db.session.commit()
        school = run(user, decide=broken).result_json["schools"][0]

        assert school["url"] == BROCHURE and "固定順序" in school["steps"][-1]
        assert AdmissionProgram.query.filter_by(program_code="MINE").one().source_note == "人工核對"
        assert AdmissionProgram.query.count() == 2


def test_year_not_announced_yet_says_so_instead_of_using_last_year():
    def waiting(url):
        return ("116學年度招生校系查詢，預計 115年12月底 公告" if "historical" not in url else "").encode(), "text/html"
    with pytest.raises(ValueError, match="還沒公告 116"):
        channels.official_schools("day", 116, waiting)


def test_transfer_list_comes_from_the_ministry_and_skips_junior_colleges():
    rows = [{"學年度": "115", "學校名稱": name, "網址": SITE, "體系別": kind} for name, kind in
            (("測試科技大學", "[2]技職"), ("測試專科學校", "[2]技職"), ("測試大學", "[1]一般"), ("測試師範大學", "[3]師範"))]

    def ministry(url):
        if url == channels.SCHOOL_LIST:
            return json.dumps(rows).encode(), "application/json"
        raise OSError("連不上")
    assert [row["school"] for row in channels.official_schools("tech_transfer", 115, ministry)] == ["測試科技大學"]
    assert [row["school"] for row in channels.official_schools("univ_transfer", 116, ministry)] == ["測試大學", "測試師範大學"]


def test_every_agent_reads_its_rules_from_its_skill_file():
    for config in channels.CHANNELS.values():
        assert agent_skills.instructions(config["skill"]) and agent_skills.read(config["skill"])["title"] == config["agent"]
    prompt = channels._prompt("測試大學", "night", 115, "內文", [{"name": "資訊管理系", "class_name": ""}])
    assert agent_skills.instructions("night-two-year-agent") in prompt and "{{" not in prompt


def test_admin_has_one_button_per_channel_and_approves_one_channel_at_a_time(app, monkeypatch):
    user, started = admin(app), []
    monkeypatch.setattr("app.routes.admin.ai_gateway_ready", lambda *a: True)
    monkeypatch.setattr(channels, "start", lambda requester, channel, year, school=None: started.append((channel, year, school)) or True)
    with app.app_context():
        clean()
        run(user)
        program = AdmissionProgram.query.filter_by(department_name="護理系").one()
        program.required_form_rows.append(AdmissionRequiredForm(label="推薦函", status="pending", filled_by="recommender"))
        db.session.add(AdmissionProgram(program_code="DAY", admission_year=115, school_name="測試科技大學", department_name="資管系",
                                        admission_category="日間部申請入學", status="candidate", data_origin="agent"))
        db.session.commit()
    client = app.test_client()
    client.post("/login", data={"username": "admin", "password": "pw"})
    page = client.get("/admin/agent?channel_year=115&channel=night").get_data(as_text=True)

    for key in channels.CHANNELS:
        assert f'action="/admin/agent/channels/{key}"' in page
    assert "核准 2 個校系" in page and "核准 1 筆表件" in page and "測試科技大學" in page
    client.post("/admin/agent/channels/night", data={"year": "115", "school": "測試科技大學"})
    assert started == [("night", 115, "測試科技大學")]
    assert client.post("/admin/agent/channels/nothing", data={"year": "115"}).status_code == 404
    client.post("/admin/agent/channels/night/approve", data={"year": "115", "what": "programs"})
    client.post("/admin/agent/channels/night/approve", data={"year": "115", "what": "forms"})
    with app.app_context():
        assert {row.program_code for row in AdmissionProgram.query.filter_by(status="candidate")} == {"DAY"}
        assert AdmissionRequiredForm.query.one().status == "confirmed"
    assert "給 AI 的指示" in client.get("/admin/agent/skills/night-two-year-agent").get_data(as_text=True)
    assert client.get("/admin/agent/skills/..%2Fsecret").status_code == 404


def test_links_have_short_codes_and_interviews_are_not_paper_review():
    brochure, _, _ = hunt(script(use("open_page", url="L1"), use("open_pdf", url="L2"), use("adopt", urls="L2, L3")))
    assert brochure and brochure["url"] == BROCHURE     # 簡章排在錄取名單前面，所以是 L2

    text = "資料審查 50% 面試 50% 自傳 20% 成績 30%"
    paper = channels.check_items([{"name": "資料審查", "weight": 50}, {"name": "面試", "weight": 50}], text)
    assert [(item["name"], item["weight"]) for item in paper] == [("資料審查", 100)]
    split = [{"name": "自傳", "weight": 20}, {"name": "成績", "weight": 30}, {"name": "面試", "weight": 50}]
    assert [item["weight"] for item in channels.check_items(split, text)] == [40, 60]


def test_transfer_brochure_lists_departments_first_then_asks_for_scores_and_finds_the_right_page():
    pages = ["測試大學 115 學年度 轉學生 簡章", "數學系二年級 5 名 數學系三年級 3 名", "其他規定", "其他規定", "其他規定", "成績單 50% 自傳 50%"]

    def two_steps(prompt, schema):
        if schema is channels.OPEN_SCHEMA:
            return {"departments": [{"name": "數學系二年級", "grades": "二年級 5 名", "page": 2},
                                    {"name": "數學系三年級", "grades": "三年級 3 名", "page": 2}, {"name": "物理系", "page": 2}]}
        return {"departments": [{"number": 1, "page": 2, "items_page": 2,      # 頁碼報錯，程式自己找到第 6 頁
                                 "items": [{"name": "成績單", "weight": 50}, {"name": "自傳", "weight": 50}]}]}
    rows = channels.read_brochure("測試大學", "univ_transfer", 115, {"url": BROCHURE, "pages": pages}, [], two_steps)

    assert [(row["name"], row["quota_text"], len(row["items"])) for row in rows] == [("數學系", "二年級 5 名；三年級 3 名", 2)]


def test_a_department_never_gets_the_scores_printed_for_another_department():
    pages = ["總則", "數學系 成績單 50% 自傳 50%", "物理學系 資料審查 50% 面試 50%", "各系共同規定 成績單 40% 自傳 60%"]
    math = {"items_page": 2, "items": [{"name": "成績單", "weight": 50}, {"name": "自傳", "weight": 50}]}
    shared = {"items": [{"name": "成績單", "weight": 40}, {"name": "自傳", "weight": 60}]}
    names = ["數學系", "物理學系光電組"]

    assert channels.find_items(math, pages, "數學系", names)
    assert channels.find_items(math, pages, "物理學系光電組", names) == []
    assert channels.find_items(shared, pages, "物理學系光電組", names)       # 全校共用的規定可以用
    only_paper = {"page": 3, "items": [{"name": "資料審查", "weight": 50}]}     # AI 沒列面試，原文有寫另外 50%
    assert channels.find_items(only_paper, pages, "物理學系光電組", names)[0]["weight"] == 100


def test_answers_are_matched_by_department_name_not_by_the_code_printed_in_the_brochure():
    programs = [{"name": "中國文學學系"}, {"name": "資訊管理學系"}, {"name": "機械系(日間)"}, {"name": "機械系(夜間)"}]
    batch = [0, 1, 2, 3]

    assert channels.match_program({"number": 12440, "name": "資訊管理學系三年級"}, programs, batch) == 1
    assert channels.match_program({"number": 1, "name": "資訊管理學系"}, programs, batch) == 1       # 編號錯、名稱對
    assert channels.match_program({"number": 4, "name": "機械系(夜間)"}, programs, batch) == 3
    assert channels.match_program({"number": 99, "name": "護理系"}, programs, batch) is None


def test_results_can_be_moved_to_another_database_and_stay_pending(app):
    from scripts import admission_agent_results as transfer
    user = admin(app)
    with app.app_context():
        clean()
        run(user)
        program = AdmissionProgram.query.filter_by(department_name="護理系").one()
        program.required_form_rows.append(AdmissionRequiredForm(label="推薦函", status="pending", filled_by="recommender"))
        db.session.commit()
        rows = json.loads(json.dumps(transfer.export(115)))
        clean()

        assert transfer.load(rows) == (2, 0, 1) and transfer.load(rows) == (0, 2, 0)      # 重複匯入不會變兩份
        assert {row.status for row in AdmissionProgram.query} == {"candidate"}
        assert AdmissionRequiredForm.query.one().status == "pending"


def test_made_up_shares_become_one_item_that_lists_what_to_hand_in():
    page = "資訊管理系 書面審查佔 95% 統測 5% 一、歷年成績單 二、自傳 三、其他有利資料"
    raw = {"items": [{"name": "歷年成績單", "weight": 20, "categories": ["grades"]}, {"name": "自傳", "weight": 20},
                     {"name": "其他有利資料", "weight": 60}]}
    items = channels.find_items(raw, [page], "資訊管理系", ["資訊管理系"])

    assert [(item["name"], item["weight"], item["categories"]) for item in items] == [("書面審查", 100, ["grades"])]
    assert "歷年成績單、自傳、其他有利資料" in items[0]["requirement"]
    split = [{"name": "學習能力", "weight": 50}, {"name": "專業能力", "weight": 50}]       # 吳鳳的寫法：在校成績另外算
    assert channels.find_items({"items": split}, ["幼兒保育系 書面資料審查成績 90% 學習能力 專業能力 學業分數 10%"], "幼兒保育系", ["幼兒保育系"]) == []
    points = "護理系 書面審查 1,000 分 在校成績佔 400 分 自傳佔 600 分"
    raw = {"items": [{"name": "在校成績", "weight": 40}, {"name": "自傳", "weight": 60}]}
    assert [item["weight"] for item in channels.find_items(raw, [points], "護理系", ["護理系"])] == [40, 60]


def test_program_page_lists_one_channel_and_splits_into_pages_when_there_are_too_many(app, monkeypatch):
    admin(app)
    monkeypatch.setattr("app.routes.admin.PROGRAMS_AT_ONCE", 20)
    with app.app_context():
        clean()
        db.session.add_all([AdmissionProgram(program_code=f"N{n:02}", admission_year=115, school_name="測試科技大學", department_name=f"第{n}系",
                                             admission_category="進修部單獨招生", status="candidate") for n in range(30)])
        db.session.add(AdmissionProgram(program_code="D1", admission_year=115, school_name="測試科技大學", department_name="日間系",
                                        admission_category="日間部申請入學", status="candidate"))
        db.session.commit()
        last = AdmissionProgram.query.filter_by(program_code="N29").one().id
    client = app.test_client()
    client.post("/login", data={"username": "admin", "password": "pw"})

    def cards(query):
        return client.get(f"/admin/programs?{query}").get_data(as_text=True).count("data-program-card data-program-text")
    assert (cards("year=115&channel=night"), cards("year=115&channel=night&page=2"), cards("year=115&channel=day")) == (20, 10, 1)
    assert cards("year=115&channel=night&q=第7系") == 1
    assert f'id="program-{last}"' in client.get(f"/admin/programs?open={last}").get_data(as_text=True)      # 直接開某一個一定找得到


def test_a_transfer_program_without_review_items_is_not_called_exam_only_unless_subjects_are_known(app):
    row = {"page": 3, "quota": 2}
    result = {"url": "https://x.edu.tw/a.pdf", "files": []}
    notes = {exam: channels._note("univ_transfer", 115, {**row, "exam": exam}, result)
             for exam in ("英文、普通生物學", "115年7月7日（星期二）", "聯合招生", "資料審查 100%")}
    assert ["考科" in note for note in notes.values()] == [True, False, False, False]

    from app.models import User
    from app.services.matching_service import NO_FIT_TRANSFER, NO_FIT_UNKNOWN, rank_programs
    admin(app)
    with app.app_context():
        clean()
        student = User(username="s1", display_name="測試生", role="student", password_hash="x")
        programs = [AdmissionProgram(program_code=f"T{n}", admission_year=115, school_name="測試大學", department_name=f"第{n}系", status="active",
                                     admission_category="插大（轉學考）", data_origin="agent", source_note=note)
                    for n, note in enumerate((notes["英文、普通生物學"], notes["聯合招生"]))]
        db.session.add_all([student, *programs])
        db.session.commit()
        rows = rank_programs(student, programs)
        said = {row["program"].program_code: row["fit_note"] for row in rows}
        assert {row["status_label"] for row in rows} == {"需確認"}       # 報考資格沒核對過，不能說可報
    assert said == {"T0": NO_FIT_TRANSFER, "T1": NO_FIT_UNKNOWN}


def test_when_the_ai_credit_runs_out_the_run_stops_and_keeps_what_was_found_before(app):
    def broke(prompt, schema):
        raise AIUnavailable("Google Gemini：Google AI 的預付額度用完了，要由系統管理員到 Google AI Studio 儲值後才能再用。")
    user = admin(app)
    with app.app_context():
        clean()
        first = run(user, generate=broke).result_json
        assert "預付額度用完" in first["stopped"] and first["schools"][0]["status"] == "skipped"

        AgentTask.query.delete()
        good = run(user).result_json
        again = run(user, generate=broke).result_json
        assert "預付額度用完" in again["stopped"] and not good["stopped"]
        assert again["schools"] == good["schools"] and (again["programs"], again["scored"]) == (2, 1)
        assert len(AdmissionProgram.query.filter_by(department_name="資訊管理系(夜間班)").one().items) == 2


def test_checking_one_school_again_updates_the_table_of_the_whole_channel(app):
    user = admin(app)
    with app.app_context():
        clean()
        run(user, generate=lambda prompt, schema: {"departments": []})
        assert channels.latest("night", 115).result_json["scored"] == 0
        run(user, school="測試科技大學")
        whole = channels.latest("night", 115).result_json
        assert not whole["school"] and (whole["scored"], whole["schools"][0]["scored"]) == (1, 1)


def test_night_only_brochure_is_not_taken_as_the_day_brochure():
    """實測：北護 115 日間部申請入學的公告撤掉後，系統拿「二年制進修部」那本當成日間部的簡章。"""
    from app.services import admission_channel_agents as agents
    rules = "壹、報名資格 專科畢業。報名費 1000 元。"
    night = ["國立臺北護理健康大學 115 學年度二年制進修部 申請入學單獨招生簡章", rules]
    both = ["國立高雄餐旅大學 115 學年度二技日 間 部 進 修 部申請入學簡章", rules]
    day = ["國立臺北護理健康大學 115 學年度二年制日間部申請入學單獨招生簡章", rules]
    assert not agents.is_brochure(night, "國立臺北護理健康大學", "day", 115)
    assert agents.is_brochure(night, "國立臺北護理健康大學", "night", 115)
    assert agents.is_brochure(both, "國立高雄餐旅大學", "day", 115)
    assert agents.is_brochure(day, "國立臺北護理健康大學", "day", 115)


def test_percent_borrowed_from_the_next_page_does_not_count():
    """實測臺中科大進修部：第 17 頁只列四樣應繳資料，「25%」是第 18 頁退伍軍人加分的，AI 平均分成四項各 25% 卻通過核對。"""
    from app.services import admission_channel_agents as agents
    pages = ["封面",
             "◎商業經營系(平日班) 書面資料審查 100 分 70% 專科以上在校學(畢)業總平均成績 100 分 30% 應繳資料 "
             "1.自傳、讀書計畫。 2.相關證照或競賽成果。 3.作品集或專題製作成果。 4.其他有利審查相關資料。",
             "加分優待標準 退伍軍人 在營服役期間五年以上 25% 原住民 10%"]
    raw = {"items_page": 2, "items": [{"name": name, "weight": 25} for name in
                                      ("自傳、讀書計畫", "相關證照或競賽成果", "作品集或專題製作成果", "其他有利審查相關資料")]}
    assert [item["weight"] for item in agents.find_items(raw, pages, "商業經營系(平日班)")] != [25, 25, 25, 25]


def test_table_that_really_continues_on_the_next_page_still_counts():
    from app.services import admission_channel_agents as agents
    pages = ["資訊管理系 書面審查評分 1.歷年成績 40%", "2.專題與證照 60% 備註：無"]
    raw = {"items_page": 1, "items": [{"name": "歷年成績", "weight": 40}, {"name": "專題與證照", "weight": 60}]}
    assert [item["weight"] for item in agents.find_items(raw, pages, "資訊管理系")] == [40, 60]


def test_when_the_official_list_is_unreachable_the_saved_schools_are_used(app, monkeypatch):
    """12-24 回報 F-308：招策會網站憑證驗證失敗時，改用已存的名單繼續查，錯誤用中文。"""
    import ssl
    from app.models import User
    from urllib.error import URLError
    broken = URLError(ssl.SSLCertVerificationError("CERTIFICATE_VERIFY_FAILED"))

    def offline(url):
        if url.startswith(channels.TECHADMI):
            raise broken
        return fetch(url)

    with app.app_context():
        user = User.query.filter_by(username="admin").one()

        def go():
            task = AgentTask(task_type=channels.TASK_TYPE, requester_id=user.id, target_type="night", target_id=115, status="running")
            db.session.add(task)
            db.session.commit()
            return channels.run(task, "night", 115, fetch=offline, generate=answer)
        with pytest.raises(ValueError, match="連不到官方網站"):     # 沒有已存的名單才停下來
            go()
        clean()
        db.session.add(AdmissionProgram(program_code="SAVED", admission_year=115, school_name="測試科技大學", department_name="護理系",
                                        admission_category="進修部單獨招生", status="candidate", data_origin="agent",
                                        source_url=BROCHURE, source_note="115 學年度日間部；名額 30 名；簡章"))
        db.session.commit()
        monkeypatch.setattr(channels.forms, "channel_of", lambda row: "night")
        result = go().result_json
        assert "改用系統已存的名單" in result["list_note"]
        assert result["schools"][0]["url"] == BROCHURE
    assert "SSL" not in channels.base.readable_error(broken)


def test_local_ai_gets_only_the_pages_with_scores_in_small_batches(monkeypatch):
    """12-24 實測：本機 AI 讀不下整本簡章，會回 400；只送有科系又有配分的頁。"""
    monkeypatch.setattr(channels, "_local_only", lambda: True)
    pages = ["封面" * 3000, "資訊管理系 在校成績 40% 書面審查 60%", "附錄" * 3000, "護理系 在校成績 40% 書面審查 60%"]
    seen = []

    def generate(prompt, schema):
        seen.append(prompt)
        return {"departments": []}
    programs = [{"name": name, "class_name": "", "pid": "", "quota": None} for name in ("資訊管理系", "護理系")]
    channels.read_brochure("測試科技大學", "night", 115, {"url": BROCHURE, "pages": pages}, programs, generate)
    assert seen and all("附錄附錄" not in prompt and "封面封面" not in prompt for prompt in seen)
    assert "【PDF 第 2 頁】" in seen[0] and "【PDF 第 4 頁】" in seen[0]
    assert channels._split_pages(["a" * 5000] * 3, [1, 2, 3], 8000) == [[1], [2], [3]]
