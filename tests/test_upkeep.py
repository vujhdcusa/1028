"""規則與年度資料（2026-12-17 使用者）：管理員自己改規則檔、日期、門檻、網址。只用假帳號，僅為測試資料。"""
import io
import json
from datetime import date

import pytest

from app import create_app
from app.extensions import db
from app.models import AuditLog, CredentialRecord, StudentProfile, User
from app.services import (agent_skills, graduation_check_service, knowledge_service, pathways, technical_bonus, technical_bonus_calc,
                          upkeep_files, upkeep_values, year_data)
from app.services.school_form_links import school_form_links

SKILL = "read-brochure-rules"
PAGE = f"/admin/upkeep/file/skill/{SKILL}"


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "UPKEEP_FOLDER": str(tmp_path / "upkeep")})
    with app.app_context():
        db.create_all()
        for username, role in (("adm", "admin"), ("stf", "staff"), ("tea", "teacher"), ("stu", "student")):
            user = User(username=username, display_name=username, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.commit()
        yield app


def login(app, username="adm"):
    client = app.test_client()
    with client.session_transaction() as state:
        state["user_id"] = User.query.filter_by(username=username).one().id
    return client


def changed(extra="\n- 測試加的一條規則。\n"):
    text = upkeep_files.original("skill", SKILL)
    return text.rstrip() + extra if "## 給 AI 的指示" in text.split("\n## ")[-1] else text.replace("## 給 AI 的指示\n", "## 給 AI 的指示\n" + extra, 1)


def post(client, url=PAGE, **data):
    return client.post(url, data={"based_on": "0", "action": "save", **data})


def test_every_original_passes_its_own_check(app):
    for kind, name in upkeep_files._paths():
        assert upkeep_files.check(kind, name, upkeep_files.original(kind, name)) == [], (kind, name)


def test_only_admin(app):
    for username in ("stf", "tea", "stu"):
        client = login(app, username)
        assert client.get("/admin/upkeep").status_code in (302, 403)
        assert client.get(PAGE).status_code in (302, 403)
        assert post(client, content=changed()).status_code in (302, 403)
        assert client.post("/admin/upkeep/value/certificate/save", data={"from": 116, "minimum": 4, "input_limit": 1, "basis": "x"}).status_code in (302, 403)
    assert upkeep_files.active("skill", SKILL) == 0 and len(upkeep_values.certificate_rules()) == 1


def test_save_uses_new_version_and_restore_brings_back_original(app):
    client, before = login(app), agent_skills.instructions(SKILL)
    assert post(client, content=changed(), note="加一條").status_code == 302
    assert "測試加的一條規則" in agent_skills.instructions(SKILL)
    assert "測試加的一條規則" not in upkeep_files.original("skill", SKILL)      # 原版檔案沒有被動到
    assert upkeep_files.history("skill", SKILL)[0]["note"] == "加一條"
    assert client.post(f"{PAGE}/restore/0").status_code == 302
    assert agent_skills.instructions(SKILL) == before
    assert len(upkeep_files.history("skill", SKILL)) == 1                       # 版本還在
    client.post(f"{PAGE}/restore/1")
    assert "測試加的一條規則" in agent_skills.instructions(SKILL)
    assert client.post(f"{PAGE}/restore/9").status_code == 404
    actions = [row.action for row in AuditLog.query.order_by(AuditLog.id)]
    assert actions == ["upkeep.file.save", "upkeep.file.restore", "upkeep.file.restore"]


@pytest.mark.parametrize("old, new, message", [
    ("## 給 AI 的指示", "## 指示", "給 AI 的指示"),
    ("| 輸出 |", "| 結果 |", "輸出"),
    ("name: " + SKILL, "name: other", "name"),
    ("{{資料類別}}", "資料類別", "資料類別"),
    ("{{資料類別}}", "{{資料類別}}{{密碼}}", "密碼"),
])
def test_missing_parts_cannot_be_saved(app, old, new, message):
    text = upkeep_files.original("skill", SKILL)
    assert old in text
    response = post(login(app), content=text.replace(old, new))
    assert response.status_code == 400 and message in response.get_data(as_text=True)
    assert upkeep_files.active("skill", SKILL) == 0


def test_trial_does_not_change_anything(app):
    sent = []

    def fake(prompt, schema):
        sent.append(prompt)
        return {"departments": [{"name": "測試科系"}]}, "假的 AI"
    app.config["UPKEEP_TRIAL_AI"] = fake
    response = post(login(app), action="trial", content=changed(), sample="資訊管理系 書面資料審查 100%，備審資料請上傳。" * 4)
    html = response.get_data(as_text=True)
    assert response.status_code == 200 and "測試科系" in html and "測試加的一條規則" in html
    assert "測試加的一條規則" in sent[0] and "書面資料審查 100%" in sent[0]
    assert upkeep_files.active("skill", SKILL) == 0 and "測試加的一條規則" not in agent_skills.instructions(SKILL)
    assert post(login(app), action="trial", content=changed(), sample="太短").status_code == 400


def test_every_readable_skill_can_be_tried(app):
    from app.services import upkeep_trial
    for slug in agent_skills.slugs():
        if upkeep_trial.mode("skill", slug) == "ai":
            answer, _ = upkeep_trial.run_ai(slug, upkeep_files.original("skill", slug), "資訊管理系 書審 100%" * 10,
                                            lambda prompt, schema: (prompt, schema["type"]))
            assert "資訊管理系 書審 100%" in answer and "{{" not in answer, slug


def test_someone_else_saved_first(app):
    client = login(app)
    post(client, content=changed("\n- 甲\n"))
    response = post(client, content=changed("\n- 乙\n"))            # based_on 還是 0
    assert response.status_code == 400 and "剛剛被別人改過" in response.get_data(as_text=True)
    assert "- 甲" in agent_skills.instructions(SKILL)


def test_document_edit_changes_assistant_answer(app):
    name = sorted(n for k, n in upkeep_files._paths() if k == "doc")[0]
    text = upkeep_files.original("doc", name) + "\n## 紫色貓頭鷹獎學金\n\n紫色貓頭鷹獎學金每學期申請一次，僅為測試資料，請勿當真。\n"
    client, url = login(app), f"/admin/upkeep/file/doc/{name}"
    trial = post(client, url, action="trial", content=text, sample="紫色貓頭鷹獎學金怎麼申請")
    assert "紫色貓頭鷹獎學金每學期" in trial.get_data(as_text=True)
    assert not any("紫色貓頭鷹" in row["text"] for row in knowledge_service.search("紫色貓頭鷹獎學金怎麼申請"))
    assert post(client, url, content=text).status_code == 302
    assert "紫色貓頭鷹" in knowledge_service.search("紫色貓頭鷹獎學金怎麼申請")[0]["text"]
    assert post(client, url, content="沒有檔頭").status_code == 400


def test_form_links_only_accept_school_sites(app):
    client, url = login(app), "/admin/upkeep/file/links/school_form_links"
    good = "## 測試分類\n測試表單 | https://im.ukn.edu.tw/test.pdf\n"
    for bad in ("## 測試\n表單 | https://evil.example/ukn.edu.tw/\n", "## 測試\n表單 | https://ukn.edu.tw.evil.example/a\n",
                "表單 | https://im.ukn.edu.tw/a\n", "## 測試\n"):
        assert post(client, url, content=bad).status_code == 400
    assert post(client, url, content=good).status_code == 302
    assert school_form_links() == (("測試分類", (("測試表單", "https://im.ukn.edu.tw/test.pdf"),)),)
    assert "測試表單" in login(app, "stu").get("/forms").get_data(as_text=True)


def upload(client, name, data, filename="new.json", based_on="0"):
    raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
    return client.post(f"/admin/upkeep/file/data/{name}", data={"action": "save", "based_on": based_on, "file": (io.BytesIO(raw), filename)},
                       content_type="multipart/form-data")


def test_new_year_bonus_file(app):
    client = login(app)
    table = json.loads(upkeep_files.original("data", "technical-bonus"))
    table["source"].update(school_year=117, table_printed_pages=[13, 14])
    for bad, name in ((b"", "a.json"), (b"MZ\x90", "a.json"), (table, "a.exe"), ({"rows": []}, "a.json"),
                      ({**table, "source": {**table["source"], "school_year": "一一七"}}, "a.json"),
                      ({**table, "rows": [r for r in table["rows"] if r["id"] != "cert-b"]}, "a.json")):
        assert upload(client, "technical-bonus", bad, name).status_code == 400, name
    assert upload(client, "technical-bonus", table).status_code == 302
    assert technical_bonus.source_label() == "117 學年度技優保送及甄審簡章 第 13～14 頁"
    html = login(app, "stu").get(technical_bonus.PAGE_URL).get_data(as_text=True)
    assert "第 13～14 頁" in html and "第 11～12 頁" not in html and "原頁截圖" not in html
    relevance = json.loads(upkeep_files.original("data", "bonus-relevance"))
    relevance["source"]["school_year"] = 117
    assert upload(client, "bonus-relevance", relevance).status_code == 302
    assert technical_bonus_calc.school_year() == 117
    states = {row["key"]: row["state"] for row in year_data.items(date(2027, 12, 1))}
    assert states["technical-bonus"] == states["bonus-relevance"] == "ok" and states["tcte-brochure"] == "expired"


def test_exam_dates(app):
    client, url = login(app), "/admin/upkeep/value/dates/two"
    client.post(url, data={"start": "2027-11-29", "end": "2027-12-06", "exam": "2028-04-23"})
    notice = pathways.tcte_notice(date(2027, 12, 1))
    assert notice["urgent"] and notice["exam"] == date(2028, 4, 23)
    for start, end, exam in (("2028-12-06", "2028-11-29", "2029-04-23"), ("", "2028-12-06", "2029-04-23"), ("2026-11-29", "2028-12-06", "2029-04-23")):
        client.post(url, data={"start": start, "end": end, "exam": exam})
        assert upkeep_values.exam_dates("two")["year"] == 117
    assert upkeep_values.exam_dates("four")["year"] == 116
    assert client.post("/admin/upkeep/value/dates/none", data={}).status_code == 404


def test_certificate_rule_follows_entry_year(app):
    student = User.query.filter_by(username="stu").one()
    profile = StudentProfile(user_id=student.id, student_no="115534999", admission_year=115)
    db.session.add(profile)
    for name in ("電腦軟體應用丙級", "電腦軟體應用乙級", "網頁設計丙級"):
        db.session.add(CredentialRecord(student_id=student.id, credential_name=name, confirmation_status="confirmed"))
    db.session.commit()
    client = login(app)
    assert graduation_check_service.certificate_status(student)["missing"] == 0
    client.post("/admin/upkeep/value/certificate/save", data={"from": 116, "minimum": 5, "input_limit": 2, "basis": "測試要點（僅為測試資料）"})
    assert graduation_check_service.certificate_status(student)["missing"] == 0      # 舊生不變
    profile.admission_year = 117
    db.session.commit()
    status = graduation_check_service.certificate_status(student)
    assert (status["needed"], status["missing"], status["input_limit"], status["basis"]) == (5, 2, 2, "測試要點（僅為測試資料）")
    client.post("/admin/upkeep/value/certificate/116")
    assert graduation_check_service.certificate_status(student)["needed"] == 3
    for bad in ({"from": 108}, {"minimum": 1}, {"basis": ""}, {"minimum": "三"}):
        client.post("/admin/upkeep/value/certificate/save", data={"from": 116, "minimum": 5, "input_limit": 2, "basis": "x", **bad})
        assert len(upkeep_values.certificate_rules()) == 1


def test_source_urls(app):
    client, url = login(app), "/admin/upkeep/value/url/curriculum-index"
    for bad in ("http://im.ukn.edu.tw/a", "https://example.com/", "https://im.ukn.edu.tw@evil.example/", "https://ukn.edu.tw.evil.example/a"):
        client.post(url, data={"url": bad})
        assert not any(row["changed"] for row in upkeep_values.urls())
    client.post(url, data={"url": "https://im.ukn.edu.tw/new"})
    assert upkeep_values.url("curriculum-index") == "https://im.ukn.edu.tw/new"
    client.post("/admin/upkeep/value/url/form-im-project", data={"url": "https://im.ukn.edu.tw/project"})
    from app.services import form_source_agent
    assert "https://im.ukn.edu.tw/project" in [row.url for row in form_source_agent.current_sources()]
    client.post(url, data={"url": ""})
    assert upkeep_values.url("curriculum-index") == upkeep_values.URLS["curriculum-index"][2]


def test_form_sources_all_have_editable_url():
    from app.services import form_source_agent
    for source in form_source_agent.SOURCES:
        assert upkeep_values.URLS[f"form-{source.key}"][2] == source.url


def test_pages_open(app):
    client = login(app)
    html = client.get("/admin/upkeep").get_data(as_text=True)
    for kind, name in upkeep_files._paths():
        assert f"/admin/upkeep/file/{kind}/{name}" in html
        page = client.get(f"/admin/upkeep/file/{kind}/{name}")
        assert page.status_code == 200 and "存成新版本並使用" in page.get_data(as_text=True)
        assert client.get(f"/admin/upkeep/file/{kind}/{name}/download/0").status_code == 200
    assert client.get("/admin/upkeep/file/skill/../../config").status_code == 404
    assert client.get("/admin/upkeep/file/none/x").status_code == 404

# ---------- 2026-12-23：改壞的保護、版本紀錄看得到誰改的和差在哪 ----------

def _broken():
    """「## 給 AI 的指示」寫了兩次、前面那個是空的：以前存得進去，執行時卻讀不到。"""
    return upkeep_files.original("skill", SKILL).replace("## 給 AI 的指示\n", "## 給 AI 的指示\n\n## 給 AI 的指示\n", 1)


def test_repeated_heading_cannot_be_saved(app):
    assert any("不能出現兩次" in text for text in upkeep_files.check("skill", SKILL, _broken()))
    assert post(login(app), content=_broken()).status_code == 400
    assert upkeep_files.active("skill", SKILL) == 0


def test_check_and_runtime_read_the_same_section(app):
    for slug in agent_skills.slugs():
        text = upkeep_files.original("skill", slug)
        assert upkeep_files.check("skill", slug, text) == []
        assert upkeep_files.skill_instructions(text)                 # 檢查會過的，執行時一定讀得到


def test_unreadable_saved_version_falls_back_to_original(app):
    client, before = login(app), agent_skills.instructions(SKILL)
    post(client, content=changed())
    slot = upkeep_files._slot("skill", SKILL)
    (slot / "1.txt").write_text(_broken(), encoding="utf-8")         # 模擬以前存進去的壞版本
    assert agent_skills.instructions(SKILL) == before                # 不丟例外，改用原版


def test_history_shows_who_and_taipei_time_and_compare(app):
    client = login(app)
    post(client, content=changed(), note="第一次")
    index = upkeep_files._slot("skill", SKILL) / "index.json"
    data = json.loads(index.read_text(encoding="utf-8"))
    data["versions"][0]["at"] = "2026-12-17T20:30:00+00:00"          # 臺灣時間是隔天 04:30
    index.write_text(json.dumps(data), encoding="utf-8")
    client.post(PAGE, data={"based_on": "1", "action": "save", "note": "第二次", "content": changed("\n- 第二條。\n")})
    page = client.get(PAGE).get_data(as_text=True)
    assert "2026-12-18 04:30" in page and "誰改的" in page and ">adm<" in page
    compared = client.get(f"{PAGE}?a=1&b=2").get_data(as_text=True)
    assert "第 1 版 和 第 2 版 差在哪裡" in compared and "第二條" in compared and "測試加的一條規則" in compared
    assert "原版 和 第 1 版" in client.get(f"{PAGE}?a=0&b=1").get_data(as_text=True)
    assert client.get(f"{PAGE}?a=0&b=9").status_code == 404
    assert upkeep_files.active("skill", SKILL) == 2                  # 比對只是看，沒有改到


def test_audit_page_names_the_file_and_version(app):
    client = login(app)
    post(client, content=changed())
    page = client.get("/admin/audit-logs").get_data(as_text=True)
    assert f"Agent 技能檔：{SKILL}" in page and "第 1 版" in page


# ---------- 2026-12-23：唯讀公開頁（老師、科辦看得到 Agent 照什麼規則做） ----------

def test_rules_page_is_read_only_and_follows_active_version(app):
    assert login(app, "stu").get("/agent/rules").status_code in (302, 403)
    for username in ("tea", "stf"):
        page = login(app, username).get("/agent/rules").get_data(as_text=True)
        assert all(f'data-rule="{slug}"' in page for slug in agent_skills.slugs())
        body = page.split("data-agent-rules", 1)[1].split("<style>", 1)[0]      # 只看這一頁自己的內容（每頁都有的小助手對話框不算）
        assert "修改這一份" not in body and "<textarea" not in body and "<form" not in body and "<button" not in body
    admin = login(app)
    post(admin, content=changed(), note="加一條")
    page = login(app, "tea").get("/agent/rules").get_data(as_text=True)
    assert "測試加的一條規則" in page and "第 1 版" in page            # 管理員改了，這一頁跟著變
    assert "修改這一份" in admin.get("/agent/rules").get_data(as_text=True)
