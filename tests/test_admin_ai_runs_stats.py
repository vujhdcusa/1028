"""AI 執行紀錄：日期區間、每日趨勢、成功率、估計費用、CSV、單筆詳情、篩選件數、學校金鑰額度。僅為測試資料（合成）。"""
import csv
import io
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from app import create_app
from app.extensions import db
from app.models import (AdmissionProgram, AgentTask, AiDailyUsage, AuditLog, AutobiographySuggestion,
                        DocumentExtraction, SourceDocument, StudentProfile, User)
from app.services import ai_run_log

NAME = "王小測"
NUMBER = "113534901"


@pytest.fixture()
def app(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True, "WTF_CSRF_ENABLED": False,
                      "TWO_FACTOR_REQUIRED": False, "ADMIN_TWO_FACTOR_REQUIRED": False,
                      "UPLOAD_FOLDER": str(tmp_path), "SCHOOL_AI_DAILY_LIMIT": 5})
    with app.app_context():
        db.create_all()
        for username, role, name in (("adm", "admin", "合成管理員"), ("tea", "teacher", "合成老師"), (NUMBER, "student", NAME)):
            user = User(username=username, display_name=name, role=role)
            user.set_password("pw")
            db.session.add(user)
        db.session.flush()
        stu = User.query.filter_by(username=NUMBER).one()
        db.session.add(StudentProfile(user_id=stu.id, student_no=NUMBER, class_name="資管科三甲", admission_year=113))
        db.session.commit()
    return app


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": "pw"})
    return client


def ltoday():
    """台灣今天（服務也用這個分日，避免午夜前後系統日期不同）。"""
    return ai_run_log.local_now().date()


def utc(days_ago, hour=4):
    """台灣日期往前 days_ago 天的中午（UTC 04:00），避免跨日邊界。"""
    return datetime.combine(ltoday() - timedelta(days=days_ago), datetime.min.time()).replace(hour=hour)


def seed(app):
    """3 天前：成績單 2（1 成功已確認、1 失敗）＋自傳草稿 2；40 天前：簡章 1 成功、成績單 1 成功；今天：簡章 1 失敗。"""
    with app.app_context():
        stu = User.query.filter_by(username=NUMBER).one()
        adm = User.query.filter_by(username="adm").one()

        def transcript(days, status, confirmed=False, error=None, provider="rapidocr"):
            doc = SourceDocument(owner_id=stu.id, document_type="transcript", display_name=f"{NAME}成績單.pdf",
                                 file_path="x", sha256=str(db.session.query(SourceDocument).count()) * 64, status=status)
            db.session.add(doc)
            db.session.flush()
            db.session.add(DocumentExtraction(source_document_id=doc.id, provider=provider, status=status,
                                              error_message=error, created_at=utc(days),
                                              confirmed_at=utc(days) if confirmed else None))
        transcript(3, "confirmed", confirmed=True)
        transcript(3, "failed", error=f"{NAME} {NUMBER} 的檔案讀不出來")
        transcript(40, "extracted")
        for _ in range(2):
            db.session.add(AuditLog(user_id=stu.id, action="autobiography.generate", target_type="learning_profile_output",
                                    target_id=1, detail_json={"provider": "gemini"}, created_at=utc(3)))
        db.session.add(AuditLog(user_id=stu.id, action="autobiography.manual", created_at=utc(3)))
        db.session.add(AgentTask(task_type="admission_extract", requester_id=adm.id, status="succeeded",
                                 result_json={"created": ["A1"], "provider": "gemini"}, created_at=utc(40)))
        db.session.add(AgentTask(task_type="admission_extract", requester_id=adm.id, status="failed",
                                 error_message="找不到這次抓取的檔案", created_at=utc(0)))
        db.session.add(AiDailyUsage(user_id=stu.id, usage_date=ltoday(), key_kind="school", count=5))
        db.session.add(AiDailyUsage(user_id=stu.id, usage_date=ltoday() - timedelta(days=2), key_kind="school", count=3))
        db.session.commit()


def section(html, key):
    return re.search(rf'data-ai-run="{key}".*?</section>', html, re.S).group(0)


def test_default_range_is_30_days_and_chips_switch(app):
    seed(app)
    admin = login(app, "adm")
    html = admin.get("/admin/ai-runs").get_data(as_text=True)
    assert 'data-range="30"' in html and 'data-total="2"' in section(html, "transcript")   # 40 天前的不算
    html90 = admin.get("/admin/ai-runs?range=90").get_data(as_text=True)
    assert 'data-total="3"' in section(html90, "transcript") and 'data-total="2"' in section(html90, "brochure")
    assert 'data-total="2"' in section(admin.get("/admin/ai-runs?range=7").get_data(as_text=True), "autobiography")


def test_custom_range_and_bad_values_fall_back(app):
    seed(app)
    admin = login(app, "adm")
    start, end = (ltoday() - timedelta(days=45)).isoformat(), (ltoday() - timedelta(days=35)).isoformat()
    html = admin.get(f"/admin/ai-runs?start={start}&end={end}").get_data(as_text=True)
    assert 'data-range="custom"' in html and 'data-total="1"' in section(html, "brochure")
    assert 'data-total="0"' in section(html, "autobiography")
    swapped = admin.get(f"/admin/ai-runs?start={end}&end={start}").get_data(as_text=True)   # 起訖顛倒要自動對調
    assert 'data-total="1"' in section(swapped, "brochure")
    for bad in ("?range=abc", "?start=2026-99-99&end=x", "?range=-5"):
        assert admin.get("/admin/ai-runs" + bad).status_code == 200
    too_long = admin.get(f"/admin/ai-runs?start=2000-01-01&end={ltoday().isoformat()}")
    assert too_long.status_code == 200 and "最多 366 天" in too_long.get_data(as_text=True)


def test_daily_trend_has_a_column_per_day_with_counts(app):
    seed(app)
    html = login(app, "adm").get("/admin/ai-runs?range=7").get_data(as_text=True)
    days = re.findall(r'data-day="(\d{4}-\d{2}-\d{2})" data-runs="(\d+)"', html)
    assert len(days) == 7
    three = (ltoday() - timedelta(days=3)).isoformat()
    assert dict(days)[three] == "4"             # 成績單 2＋自傳草稿 2
    assert dict(days)[ltoday().isoformat()] == "1"


def test_success_rate_and_unrecorded_failures(app):
    seed(app)
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    assert 'data-success-rate="50"' in section(html, "transcript")           # 1 / 2
    assert 'data-success-rate="0"' in section(html, "brochure")               # 今天那次失敗；40 天前不在區間
    assert 'data-success-rate=""' in section(html, "autobiography")           # 自傳失敗沒記錄，不能亂算
    assert "未記錄" in section(html, "autobiography")


def test_estimated_cost_is_labelled_and_shows_assumptions(app):
    seed(app)
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    cost = re.search(r"data-cost.*?</section>", html, re.S).group(0)
    assert "估算" in cost and "假設" in cost and "USD" in cost
    assert "本機辨識" in cost                                   # 成績單用本機 OCR，不計費
    with app.app_context():
        c = ai_run_log.summary(ltoday() - timedelta(days=30), ltoday())
        autobio = next(s for s in c if s["key"] == "autobiography")
        pin, pout = 0.3, 1.2
        tin, tout = ai_run_log.TOKEN_ASSUMPTION["autobiography"]
        assert autobio["cost_usd"] == pytest.approx(2 * (tin * pin + tout * pout) / 1_000_000)
        assert next(s for s in c if s["key"] == "transcript")["cost_usd"] == 0


def test_cost_prices_can_be_changed_by_config(app):
    seed(app)
    app.config["AI_PRICE_IN_PER_M"] = 3.0
    app.config["AI_PRICE_OUT_PER_M"] = 12.0
    with app.app_context():
        autobio = next(s for s in ai_run_log.summary(ltoday() - timedelta(days=30), ltoday()) if s["key"] == "autobiography")
        tin, tout = ai_run_log.TOKEN_ASSUMPTION["autobiography"]
        assert autobio["cost_usd"] == pytest.approx(2 * (tin * 3.0 + tout * 12.0) / 1_000_000)


def test_filter_chips_show_counts_and_filter_the_list(app):
    seed(app)
    admin = login(app, "adm")
    html = admin.get("/admin/ai-runs?range=90").get_data(as_text=True)
    assert re.search(r'data-filter="transcript"[^>]*>[^<]*成績單辨識[^<]*<b>3</b>', html)
    assert re.search(r'data-filter-result="failed"[^>]*>[^<]*失敗[^<]*<b>2</b>', html)   # 成績單 1＋簡章 1
    failed = admin.get("/admin/ai-runs?range=90&result=failed").get_data(as_text=True)
    assert failed.count("data-run-row") == 2
    only = admin.get("/admin/ai-runs?range=90&feature=autobiography").get_data(as_text=True)
    assert only.count("data-run-row") == 2


def test_run_list_links_to_masked_detail(app):
    seed(app)
    admin = login(app, "adm")
    html = admin.get("/admin/ai-runs?range=90&result=failed&feature=transcript").get_data(as_text=True)
    href = re.search(r'href="(/admin/ai-runs/transcript/\d+)"', html).group(1)
    page = admin.get(href)
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and "學生 #" in text and "失敗" in text
    assert NAME not in text and NUMBER not in text          # 錯誤訊息裡的姓名與學號要遮掉
    assert admin.get("/admin/ai-runs/transcript/99999").status_code == 404
    assert admin.get("/admin/ai-runs/unknown/1").status_code == 404
    assert login(app, "tea").get(href).status_code in (302, 403)


def test_csv_export_is_masked_complete_and_audited(app):
    seed(app)
    admin = login(app, "adm")
    response = admin.get("/admin/ai-runs.csv?range=90")
    assert response.status_code == 200 and "text/csv" in response.headers["Content-Type"]
    assert "attachment" in response.headers["Content-Disposition"]
    body = response.get_data(as_text=True)
    assert NAME not in body and NUMBER not in body
    rows = list(csv.reader(io.StringIO(body.lstrip("﻿"))))
    assert rows[0][:4] == ["時間", "功能", "對象", "方式"]
    assert len(rows) - 1 == 7                               # 成績單 3＋自傳草稿 2＋簡章 2
    assert any(r[1] == "成績單辨識" and "失敗" in r[4] for r in rows[1:])
    with app.app_context():
        log = AuditLog.query.filter_by(action="ai_runs.export").one()
        assert log.detail_json["rows"] == 7
    assert login(app, "tea").get("/admin/ai-runs.csv").status_code in (302, 403)


def test_csv_cells_cannot_start_formulas():
    assert ai_run_log.csv_safe("=1+1").startswith("'")
    assert ai_run_log.csv_safe("@x").startswith("'") and ai_run_log.csv_safe("學生 #1") == "學生 #1"


def test_school_key_quota_section(app):
    seed(app)
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    quota = re.search(r"data-quota.*?</section>", html, re.S).group(0)
    assert 'data-today-used="5"' in quota and 'data-limit="5"' in quota
    assert "已達上限" in quota and "學生 #" in quota
    assert NAME not in quota and NUMBER not in quota
    assert quota.count("data-quota-day") == 7
    assert "不等於" in quota                                  # 額度扣次數不等於成功次數


def test_quota_unlimited_message(app):
    app.config["SCHOOL_AI_DAILY_LIMIT"] = 0
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    assert "不限次數" in re.search(r"data-quota.*?</section>", html, re.S).group(0)


def test_suggestion_confirmation_counts_for_autobiography(app):
    with app.app_context():
        stu = User.query.filter_by(username=NUMBER).one()
        accepted = AutobiographySuggestion(student_id=stu.id, program_id=1, output_id=1, paragraph=0, start=0, end=1,
                                           original="a", replacement="b", author_id=stu.id, status="accepted")
        pending = AutobiographySuggestion(student_id=stu.id, program_id=1, output_id=1, paragraph=0, start=0, end=1,
                                          original="a", replacement="b", author_id=stu.id, status="pending")
        db.session.add_all([accepted, pending])
        db.session.flush()
        for s in (accepted, pending):
            db.session.add(AuditLog(user_id=stu.id, action="autobiography.assistant_rewrite",
                                    target_type="autobiography_suggestion", target_id=s.id, created_at=utc(1)))
        db.session.commit()
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    auto = section(html, "autobiography")
    assert 'data-total="2"' in auto and 'data-confirmed="1"' in auto


def test_stats_page_has_no_horizontal_overflow_rules():
    css = (ai_run_log.__file__.rsplit("app", 1)[0] + "app/static/css/admin-insight.css")
    text = open(css, encoding="utf-8").read()
    for selector in (".trend", ".range-bar", ".run-list"):
        assert selector in text


# ---------- 依模型估算與「改用別的模型」比較（11-25 使用者：Agent 執行統計要能針對不同模型估價） ----------

def add_run(app, provider, days_ago=1, action="autobiography.generate"):
    with app.app_context():
        stu = User.query.filter_by(username=NUMBER).one()
        db.session.add(AuditLog(user_id=stu.id, action=action, target_type="learning_profile_output", target_id=1,
                                detail_json={"provider": provider}, created_at=utc(days_ago)))
        db.session.commit()


def test_cost_is_grouped_by_model_with_each_price(app):
    add_run(app, "gemini")
    add_run(app, "anthropic")
    add_run(app, "anthropic")
    add_run(app, "ollama")                                   # 本機模型不計費
    with app.app_context():
        rows = {r["provider"]: r for r in ai_run_log.cost_by_model(ai_run_log.summary(ltoday() - timedelta(days=29), ltoday()))}
        tin, tout = ai_run_log.TOKEN_ASSUMPTION["autobiography"]
        p = ai_run_log.price_for("anthropic")
        assert rows["anthropic"]["runs"] == 2
        assert rows["anthropic"]["cost_usd"] == pytest.approx(2 * (tin * p[0] + tout * p[1]) / 1_000_000)
        assert rows["ollama"]["cost_usd"] == 0 and rows["ollama"]["local"] is True
        assert rows["gemini"]["model"] == "gemini-2.5-flash"           # 顯示預設模型名稱，方便對照


def test_price_table_can_be_overridden_and_unknown_model_uses_default(app):
    app.config["AI_PRICE_TABLE"] = {"anthropic": (2.0, 10.0)}
    with app.app_context():
        assert ai_run_log.price_for("anthropic") == (2.0, 10.0)
        assert ai_run_log.price_for("some-new-ai") == ai_run_log.price_for("gemini")   # 沒登記的用預設單價
        assert ai_run_log.price_for("ollama") == (0.0, 0.0)


def test_page_shows_per_model_table_and_what_if_comparison(app):
    seed(app)
    add_run(app, "anthropic")
    html = login(app, "adm").get("/admin/ai-runs?range=90").get_data(as_text=True)
    cost = re.search(r"data-cost.*?</section>", html, re.S).group(0)
    assert "data-model-row=\"gemini\"" in cost and "data-model-row=\"anthropic\"" in cost
    assert "gemini-2.5-flash" in cost and "claude-haiku-5-5" in cost
    whatif = re.search(r"data-what-if.*?</div>\s*</div>|data-what-if.*?</ul>", cost, re.S).group(0)
    for name in ("gemini", "openai", "anthropic", "ollama"):
        assert f'data-what-if-model="{name}"' in cost, name
    assert "若全部改用" in cost and "品質" in cost                 # 提醒只比價格，不比品質
    assert "ollama" in whatif


def test_what_if_totals_use_the_same_token_assumptions(app):
    add_run(app, "gemini")
    add_run(app, "gemini")
    with app.app_context():
        sections = ai_run_log.summary(ltoday() - timedelta(days=29), ltoday())
        table = {r["provider"]: r for r in ai_run_log.what_if(sections)}
        tin, tout = ai_run_log.TOKEN_ASSUMPTION["autobiography"]
        for name in ("gemini", "openai", "anthropic"):
            p = ai_run_log.price_for(name)
            assert table[name]["cost_usd"] == pytest.approx(2 * (tin * p[0] + tout * p[1]) / 1_000_000)
        assert table["ollama"]["cost_usd"] == 0
        assert min(table.values(), key=lambda r: r["cost_usd"])["cheapest"] is True


# ---------- 角色走查 N-01：時間一律台灣時間（UTC+8），日期區間也用台灣日期 ----------

def test_times_are_shown_in_taiwan_time_and_count_on_taiwan_date(app):
    """資料庫存 UTC：前天 17:30（UTC）＝台灣昨天 01:30，清單、詳情、CSV、趨勢都要算在台灣的昨天。"""
    taiwan_yesterday = ltoday() - timedelta(days=1)
    utc_time = datetime.combine(taiwan_yesterday - timedelta(days=1), datetime.min.time()).replace(hour=17, minute=30)
    with app.app_context():
        stu = User.query.filter_by(username=NUMBER).one()
        log = AuditLog(user_id=stu.id, action="autobiography.generate", target_type="learning_profile_output",
                       target_id=1, detail_json={"provider": "gemini"}, created_at=utc_time)
        db.session.add(log)
        db.session.commit()
        log_id = log.id
    admin = login(app, "adm")
    stamp = f"{taiwan_yesterday.strftime('%m-%d')} 01:30"
    html = admin.get("/admin/ai-runs?range=7").get_data(as_text=True)
    assert stamp in html                                              # 清單
    assert dict(re.findall(r'data-day="([\d-]+)" data-runs="(\d+)"', html))[taiwan_yesterday.isoformat()] == "1"
    wrong = (taiwan_yesterday - timedelta(days=1)).strftime("%m-%d") + " 17:30"
    assert wrong not in html                                          # 不能顯示成 UTC
    detail = admin.get(f"/admin/ai-runs/autobiography/{log_id}").get_data(as_text=True)
    assert f"{taiwan_yesterday.isoformat()} 01:30" in detail and "台灣時間" in detail
    csv_body = admin.get("/admin/ai-runs.csv?range=7").get_data(as_text=True)
    assert f"{taiwan_yesterday.isoformat()} 01:30" in csv_body


def test_custom_range_filters_by_taiwan_date_not_utc(app):
    """同一筆（UTC 前天 17:30＝台灣昨天）：選「只有台灣昨天」要看得到，選「只有 UTC 的前天」要看不到。"""
    taiwan_yesterday = ltoday() - timedelta(days=1)
    utc_time = datetime.combine(taiwan_yesterday - timedelta(days=1), datetime.min.time()).replace(hour=17, minute=30)
    with app.app_context():
        stu = User.query.filter_by(username=NUMBER).one()
        db.session.add(AuditLog(user_id=stu.id, action="autobiography.generate", target_type="learning_profile_output",
                                target_id=1, detail_json={"provider": "gemini"}, created_at=utc_time))
        db.session.commit()
    admin = login(app, "adm")
    only_tw = admin.get(f"/admin/ai-runs?start={taiwan_yesterday.isoformat()}&end={taiwan_yesterday.isoformat()}")
    assert 'data-total="1"' in section(only_tw.get_data(as_text=True), "autobiography")
    day_before = (taiwan_yesterday - timedelta(days=1)).isoformat()
    only_utc_day = admin.get(f"/admin/ai-runs?start={day_before}&end={day_before}")
    assert 'data-total="0"' in section(only_utc_day.get_data(as_text=True), "autobiography")


def test_today_boundary_uses_taiwan_clock(app, monkeypatch):
    """UTC 還是昨天 20:00 時，台灣已經是今天 04:00；「近 7 天」的結尾要是台灣的今天。"""
    fixed = datetime(2026, 11, 25, 20, 0, tzinfo=timezone.utc)

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed if tz else fixed.replace(tzinfo=None)

    monkeypatch.setattr(ai_run_log, "datetime", FakeDatetime)
    assert ai_run_log.local_now().date() == date(2026, 11, 26)
    start, end, key, _ = ai_run_log.parse_range({"range": "7"})
    assert end == date(2026, 11, 26) and start == date(2026, 11, 20) and key == "7"


# ---------- 設計評審 R4（2026-11-25）：沒有 AI 紀錄時不全標「最省」，改顯示可調人數的示範試算 ----------

def test_no_runs_shows_demo_estimate_instead_of_all_zero(app):
    with app.app_context():
        rows = ai_run_log.what_if(ai_run_log.summary(ltoday() - timedelta(days=29), ltoday()))
        assert all(r["cost_usd"] == 0 for r in rows) and not any(r["cheapest"] for r in rows)
        demo = {r["provider"]: r for r in ai_run_log.demo_what_if()}
        tin, tout = ai_run_log.TOKEN_ASSUMPTION["autobiography"]
        p = ai_run_log.price_for("gemini")
        per = ai_run_log.DEMO_SCENARIO["bio_per_student"] * (tin * p[0] + tout * p[1]) / 1_000_000
        assert demo["gemini"]["per_student"] == pytest.approx(per)
        assert demo["ollama"]["local"] and demo["ollama"]["total"] == 0
    html = login(app, "adm").get("/admin/ai-runs").get_data(as_text=True)
    assert "示範試算" in html and "data-demo-students" in html and 'class="seg range-bar__seg"' in html
