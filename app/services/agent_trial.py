"""Agent 組織圖另外三排（學生、導師、科辦的小助手）派出去時做的事：用寫死的假資料真的跑一次（2026-12-28 使用者要求四排都能派）。

- 跑的是每個小助手平常用的那一支程式，不是另外寫的樣子；所以派得出去，就代表那項功能現在會動。
- 資料全部是下面寫的假資料，不讀任何學生的資料；結果只寫在派工進度，不存成草稿、不寫進任何人的紀錄。
- 「畢業規定」「規定查詢」「資安檢查」不需要假資料：它們本來就只看公開文件或系統設定，直接做真的。

要多一個能試做的：寫一個 _xxx(say) 回傳一句結果，再到 TRIALS 加一列。做不成就丟 RuntimeError，原因會顯示給管理員。
"""
import tempfile
from pathlib import Path
from types import SimpleNamespace

from app.services import ai_gateway

FAKE = "假資料，不是真的學生"
FAKE_STUDENT = SimpleNamespace(id=0, display_name="測試同學", username="000000000", email=None, student_profile=None)
SAMPLE_LINK = "https://github.com/pallets/flask"       # 專題分析用的公開作品：Flask 官方專案
LINE = 110


def _show(say, title, text):
    """把 AI 寫的內容一行一行放進進度；太長的切開。"""
    text = " ".join(str(text or "").split())
    size = LINE - len(title) - 1
    for start in range(0, len(text), size):
        say((f"{title}：" if not start else "　") + text[start:start + size])


def _need(text, what="內容"):
    if not str(text or "").strip():
        raise RuntimeError(f"AI 有回應，但沒有寫出{what}，請再派一次")
    return str(text).strip()


def _assistant_chat(say):
    from app.services import assistant_service
    question = "資管科的畢業門檻有哪些？"
    say(f"問它：{question}")
    answer, sources, _steps = assistant_service.gateway_answer(question, [])
    _show(say, "它回答", _need(answer, "回答"))
    return f"答得出來，依據 {len(sources)} 份科上文件"


def _autobiography_draft(say):
    from app.services import autobiography_service as service
    from app.services.ai_privacy import known_identities
    program = SimpleNamespace(school_name="合成科技大學", department_name="資訊管理系", items=[])
    facts = {"weights": [], "items": [
        {"id": "F1", "text": "成績：程式設計（2 年級，88 分）"}, {"id": "F2", "text": "證照：電腦軟體應用乙級"},
        {"id": "F3", "text": "競賽：校內專題競賽—負責資料庫設計，獲得佳作"}]}
    say(f"給它一位測試同學的三筆資料（{FAKE}），請它寫自傳初稿")
    result, _used = ai_gateway.generate_json(service._auto_prompt(FAKE_STUDENT, program, facts, {}), service.PARAGRAPH_SCHEMA,
                                             known=known_identities(), feature="autobiography_draft")
    paragraphs = [row for row in (result or {}).get("paragraphs", []) if str(row.get("text", "")).strip()]
    _need(paragraphs and paragraphs[0]["text"], "自傳段落")
    _show(say, "第一段", paragraphs[0]["text"])
    return f"寫出 {len(paragraphs)} 段自傳初稿，沒有存進任何學生的自傳"


def _autobiography_assistant(say):
    from app.services import autobiography_assistant_service as service
    before = "我覺得我在專題裡面學到很多很多東西，我負責做資料庫，然後遇到很大的一個問題後來有解決。"
    _show(say, "原句", before)
    after = service.generate_rewrite(before)
    if after == service._generate_rule_based_rewrite(before):
        raise RuntimeError("AI 沒有回應，只用固定規則改了幾個字")
    _show(say, "改寫後", after)
    return "改寫得出來，沒有動到任何學生的自傳"


def _student_agent(say):
    from app.services import agent_advisor, agent_engine
    ranked = {"summary": "合成科技大學資管系準備度 82、合成商業大學資管系準備度 71", "programs": [
        {"school": "合成科技大學", "department": "資訊管理系", "status": "可報", "readiness": 82, "missing": ["專題成果說明"]},
        {"school": "合成商業大學", "department": "資訊管理系", "status": "可報", "readiness": 71, "missing": ["語文證照"]}]}
    targets = {"summary": "已選 1 個目標校系：合成科技大學資訊管理系，自傳還沒寫", "targets": ["合成科技大學 資訊管理系"]}
    tools = [agent_engine.Tool("rank_programs", "排序校系", "依學生已確認資料排序校系", lambda: ranked),
             agent_engine.Tool("list_my_targets", "查目標校系", "查學生已選的目標校系", lambda: targets)]
    decide = agent_engine.pick_decider(agent_advisor.INSTRUCTION, feature="student_agent")
    say(f"請它替一位測試同學規劃升學（{FAKE}）")
    steps = []
    for _ in range(4):
        try:
            decision = decide("推薦適合我的二技校系並說明理由。", steps, tools)
        except ai_gateway.AIUnavailable as reason:
            if not steps:
                raise
            say(f"AI 停下來了：{reason}")
            return f"它自己查了 {len(steps)} 步資料，最後的建議沒有寫完；學生那邊遇到這種情形會改由固定流程整理"
        if "finish" in decision:
            _show(say, "它的建議", _need(agent_engine._plain(decision["finish"]), "建議"))
            return f"它自己查了 {len(steps)} 步資料，寫出升學建議"
        tool = next((item for item in tools if item.name == decision["tool"]), None)
        if tool is None:
            raise RuntimeError("AI 選了不存在的工具")
        result = tool.run()
        say(f"它決定{tool.label}：{result['summary']}")
        steps.append({"tool": tool.name, "label": tool.label, "args": decision.get("args") or {},
                      "model_parts": decision.get("model_parts"), "result": result, "summary": result["summary"]})
    return f"它自己查了 {len(steps)} 步資料，還沒有寫出結論"


def _graduation_policy(say):
    from datetime import datetime, timezone

    from app.models import SystemSetting
    from app.services import graduation_policy_summary
    say("讀學校公開的證照畢業規定（這份是真的公開文件）")
    result = graduation_policy_summary.refresh_if_due()
    if not result["checked_on"]:
        raise RuntimeError("這次沒有整理成功，學生看到的是預先寫好的說明；約 15 分鐘後可以再試")
    row = SystemSetting.query.filter_by(key=graduation_policy_summary.KEY).first()
    if row and row.updated_at and datetime.now(timezone.utc) - row.updated_at.replace(tzinfo=timezone.utc) >= graduation_policy_summary.REFRESH_AFTER:
        raise RuntimeError(f"這次沒有讀到規定，學生看到的是 {result['checked_on']} 的舊摘要；約 15 分鐘後可以再試")
    _show(say, "摘要", result["summary"])
    return f"摘要可以用，最近一次讀規定是 {result['checked_on']}（一天內讀過就不重讀）"


def _award_classify(say):
    from app.services import award_record_service
    text = ("獎懲記錄查詢\n獎懲日期 獎懲名稱 數量 獎懲事由 銷過\n"
            "2025/10/15 嘉獎 1 1141學期擔任班級資訊股長表現良好\n2025/12/30 小功 1 1141學期參加校外程式設計競賽獲得佳作\n")
    say(f"給它兩筆獎懲紀錄（{FAKE}），請它逐列讀出來分類")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "trial.txt"
        path.write_text(text, encoding="utf-8")
        rows, warnings = award_record_service.extract_rows(str(path), "trial.pdf")
    if not rows:
        raise RuntimeError("；".join(warnings) or "沒有讀出任何一列")
    for row in rows[:4]:
        _show(say, "讀到", f"{row.get('name')}｜{row.get('reason')}｜分類 {row.get('category')}")
    return f"兩筆紀錄讀出 {len(rows)} 筆，沒有匯入任何學生"


def _record_summary(say):
    from app.services import record_summary
    text = ("實習日誌整理。實習單位：合成資訊公司。期間：114 年 7 月到 8 月，共 160 小時。"
            "工作內容：整理客戶資料表、用 Python 寫報表程式，把每週報表時間從 3 小時縮短成 20 分鐘。")
    say(f"給它一份實習日誌（{FAKE}），請它整理成摘要")
    result = record_summary.draft_summary(None, FAKE_STUDENT, None, text=text)
    _show(say, "摘要", _need(result["summary"], "摘要"))
    _show(say, "成果", result["highlights"])
    return "整理得出來，沒有存進任何學生的經歷"


def _project_analyze(say):
    from app.routes.student import _analyze_project_link
    say(f"請它分析一個公開作品：{SAMPLE_LINK}")
    result, error = _analyze_project_link(FAKE_STUDENT, SimpleNamespace(external_url=SAMPLE_LINK))
    if error:
        raise RuntimeError(error)
    _show(say, "分析", _need(result.get("summary"), "分析"))
    return "讀得到公開網頁，也分析得出來"


def _internship_resume_bio(say):
    from app.services import resume_bio_ai
    choices = {"texts": {"family": "家裡開早餐店，我從國中開始幫忙結帳和點貨。", "future": "想到資訊公司實習，學會做後端程式。"},
               "experiences": [{"section": "study", "line": "擔任班級資訊股長一學期"}, {"section": "skill", "line": "校內專題負責資料庫設計"}],
               "credentials": [{"name": "電腦軟體應用乙級"}]}
    say(f"給它一位測試同學的履歷資料（{FAKE}），請它寫四段自傳")
    result = resume_bio_ai.generate(FAKE_STUDENT, choices)
    if result["provider"] == "rules":
        raise RuntimeError(result["note"])
    written = {key: text for key, text in result["sections"].items() if text}
    for key, text in written.items():
        _show(say, resume_bio_ai.SECTION_TITLES[key], text[:200])
    return f"四段寫出 {len(written)} 段，沒有存進任何學生的履歷"


def _teacher_summary(say):
    from app.services import teacher_ai_summary
    stats = {"人數": 40, "有已確認成績的人數": 32, "有已確認證照的人數": 18, "有已確認經歷的人數": 25}
    say("給它一個班的人數（" + "、".join(f"{name} {value}" for name, value in stats.items()) + f"；{FAKE}）")
    result = teacher_ai_summary.summarize([], stats=stats)
    if result["mode"] != "ai":
        raise RuntimeError("AI 沒有回應，導師那邊會改顯示本機統計")
    _show(say, "給導師的建議", result["text"].split("AI 建議（僅供參考）：")[-1])
    return "寫得出班級建議，只用人數，沒有任何學生資料"


def _term_review(say):
    from app.services import term_review_service as service
    now = {"students": 40, "grad_met": 26, "grad_gap": 14, "cert_have": 30, "review_base": 28, "review_done": 15, "returned": 4,
           "no_target": 12, "alerts": 6}
    before = {**now, "grad_met": 20, "grad_gap": 20, "cert_have": 24, "no_target": 18}
    say(f"給它這學期和上學期的人數（{FAKE}），請它寫學期檢視")
    result, _used = ai_gateway.generate_json(service.build_prompt(service.ai_payload(now, before), "測試班級", "本學期", "上學期"),
                                             service.SCHEMA, feature="term_review")
    result = service._clean_ai(result, [])
    if result is None:
        raise RuntimeError("AI 回的格式不對，導師那邊會改用固定規則產生")
    _show(say, "整體概況", result["overview"])
    for row in result["suggestions"][:3]:
        _show(say, "建議", row["text"])
    return f"寫得出學期檢視，含 {len(result['suggestions'])} 條建議，沒有存檔"


def _staff_rules_search(say):
    from app.services import assistant_service
    question = "重補修"
    say(f"查「{question}」（查的是真的科上文件，不用 AI）")
    answer, sources = assistant_service.offline_answer(question, "")
    if not sources:
        raise RuntimeError(f"科上文件裡找不到「{question}」")
    for row in sources[:4]:
        _show(say, "找到", row["title"])
    return f"找得到，來自 {len(sources)} 份科上文件"


def _security_check(say):
    from app.services import security_check
    items = security_check.run()
    count = security_check.summary(items)
    for row in items:
        if row["status"] != "ok":
            _show(say, "要注意" if row["status"] == "warn" else "有風險", f"{row['label']}：{row['text']}")
    return f"檢查 {len(items)} 項：正常 {count['ok']}、要注意 {count['warn']}、有風險 {count['bad']}"


def _trial(label, run, does, ai=True, endpoint=None):
    return {"label": label, "run": run, "does": does, "ai": ai, "endpoint": endpoint, "anchor": None, "fields": (), "trial": True}


SAFE = "用寫好的假資料，不碰任何學生的資料；結果只顯示在派工進度，不會存起來。"
# 代號和 ai_catalog.ITEMS 的 key 一樣，也就是「AI 總覽」那個開關；在那裡關掉的，這裡派了也不會跑
TRIALS = {
    "assistant_chat": _trial("右下角聊天", _assistant_chat, "問它一題畢業門檻，看它答不答得出來。只查科上文件，不查任何人的資料。"),
    "autobiography_draft": _trial("自傳草稿", _autobiography_draft, "請它替一位測試同學寫自傳初稿。" + SAFE),
    "autobiography_assistant": _trial("自傳改寫", _autobiography_assistant, "給它一句話，看它怎麼改寫。" + SAFE),
    "student_agent": _trial("升學規劃", _student_agent, "請它替一位測試同學規劃升學，看它自己決定查哪些資料。" + SAFE),
    "graduation_policy": _trial("畢業規定", _graduation_policy, "讀學校公開的證照畢業規定，整理成學生看到的那段摘要。和平常做的一樣，一天內讀過就不重讀。"),
    "award_classify": _trial("獎懲分類", _award_classify, "給它兩筆獎懲紀錄，看它讀不讀得出來、分到哪一類。" + SAFE),
    "record_summary": _trial("實習摘要", _record_summary, "給它一份實習日誌，看它整理成什麼摘要。" + SAFE),
    "project_analyze": _trial("專題分析", _project_analyze, "請它讀一個公開的 GitHub 專案並分析，不碰任何學生的作品；結果只顯示在派工進度。"),
    "internship_resume_bio": _trial("實習履歷", _internship_resume_bio, "請它替一位測試同學寫履歷自傳四段。" + SAFE),
    "teacher_summary": _trial("班級摘要", _teacher_summary, "給它一個班的人數，看它給導師什麼建議。" + SAFE),
    "term_review": _trial("學期檢視", _term_review, "給它兩個學期的人數，看它寫出什麼檢視與建議。" + SAFE),
    "staff_rules_search": _trial("規定查詢", _staff_rules_search, "查「重補修」，看找不找得到科上文件。查的是真的文件，不用 AI。", ai=False),
    "security_check": _trial("資安檢查", _security_check, "真的檢查一次系統的安全設定，只看設定，不改任何東西。", ai=False,
                             endpoint="admin_security.security_check_page"),
}


# 讀寫的資料表：系統設定
# 功能 A-07｜共用程式
def run(key, say):
    """跑一個試做，回傳一句結果。用量記在這個小助手自己的功能底下。"""
    with ai_gateway.counting_as(key):
        return TRIALS[key]["run"](say)
