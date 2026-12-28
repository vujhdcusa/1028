"""AI 功能清單（2026-11-28，G 批）：管理員「AI 總覽」頁的資料來源。

程式裡每一個會呼叫 AI 的地方都要列在這裡（tests/test_ai_catalog.py 會用語法樹掃描 app/ 底下每一個直接呼叫 AI 的函式
（generate_json、gemini_client.chat、search_web、AiDecider、ollama_client.），沒有登記在任何一項 `calls` 的就算漏列）。新增 AI 功能時，請在 ITEMS 加一項，不要只改畫面。

欄位：
- key：代號；name：白話功能名稱；group：誰在用（GROUPS 的代號）
- where：在哪一頁（文字）；link：管理員頁面的 endpoint（學生、導師頁面不放連結，管理員打不開）
- go：點積木要去的管理員頁（該功能的設定頁或說明）
- reads：會讀哪些資料；saves：會不會存結果
- usage：最近 30 天次數的來源，("autobiography", "draft") 這種；沒有就是 None（顯示「沒有紀錄」）
- switch：受不受功能開關控制（文字說明）
- modules：呼叫 AI 的程式檔，給掃描測試核對
"""
from app.extensions import db
from app.services import ai_gateway, ai_run_log

GROUPS = (
    ("student", "學生在用"),
    ("teacher", "導師在用"),
    ("staff", "科辦與主任在用"),
    ("admin", "管理員在用"),
    ("system", "系統自動（Agent 巡檢）"),
)

NO_SWITCH = "不受功能開關控制；「AI 設定」沒有啟用任何 AI 時，改走不用 AI 的固定流程。"

ITEMS = (
    # ---------- 學生 ----------
    {"key": "autobiography_draft", "name": "幫學生擬自傳草稿", "group": "student",
     "where": "學生端「自傳」頁的「產生草稿」", "link": None, "go": "admin.ai_settings_page",
     "reads": "學生已確認的成績、證照與經歷、目標校系；姓名、學號先遮蔽再送出。",
     "saves": "存成草稿，學生讀過、修改、按存檔才算數；有留操作紀錄。",
     "usage": ("autobiography", "draft"), "switch": NO_SWITCH,
     "modules": ["app/services/autobiography_service.py", "app/services/agent_trial.py"],
     "calls": ["app/services/autobiography_service.py:generate_draft", "app/services/agent_trial.py:_autobiography_draft"]},
    {"key": "autobiography_assistant", "name": "自傳小助手（改寫建議）", "group": "student",
     "where": "學生端「自傳」頁的小助手", "link": None, "go": "admin.ai_settings_page",
     "reads": "學生正在寫的那一段自傳與已確認資料。",
     "saves": "只存「建議」，學生按接受才會改到自傳。",
     "usage": ("autobiography", "rewrite"), "switch": NO_SWITCH,
     "modules": ["app/services/autobiography_assistant_service.py"],
     "calls": ["app/services/autobiography_assistant_service.py:generate_rewrite"]},
    {"key": "assistant_chat", "name": "右下角小助手聊天", "group": "student",
     "where": "學生與導師端右下角的小助手", "link": "admin.ai_assistant_page", "go": "admin.ai_assistant_page",
     "reads": "科上規定文件，以及學生本人的資料概況（導師看自己班的學生，用代號代替姓名）。",
     "saves": "對話不存；「規劃待辦」要學生按同意才建立紀錄。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/services/assistant_service.py", "app/services/assistant_tools.py"],
     "calls": ["app/services/assistant_service.py:ask", "app/services/assistant_service.py:gateway_answer"]},
    {"key": "record_summary", "name": "幫學生把實習與學習檔案整理成摘要", "group": "student",
     "where": "學生端實習、學習檔案的「請 AI 整理」", "link": None, "go": "admin.ai_settings_page",
     "reads": "學生上傳的檔案或貼的連結；圖片先在本機辨識成文字，不會把圖片送給 AI；送出前遮蔽個資。",
     "saves": "先出草稿，學生改好按「存進這筆經歷」才寫入，之後仍要按確認才進備審。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/services/record_summary.py"],
     "calls": ["app/services/record_summary.py:draft_summary"]},
    {"key": "project_analyze", "name": "專題作品分析", "group": "student",
     "where": "學生端專題作品的「分析」", "link": None, "go": "admin.ai_settings_page",
     "reads": "專題作品的說明文字與學生貼的連結內容，送出前遮蔽個資。",
     "saves": "分析結果顯示給學生參考，學生自己決定要不要採用。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/routes/student.py"],
     "calls": ["app/routes/student.py:_analyze_project_link"]},
    {"key": "award_classify", "name": "獎懲紀錄分類", "group": "student",
     "where": "學生端上傳獎懲紀錄後的辨識", "link": None, "go": "admin.ai_settings_page",
     "reads": "獎懲紀錄文件轉成的文字（圖片先在本機辨識成文字，不會把圖片送給 AI）；姓名、學號換成代號。缺曠不送 AI。",
     "saves": "分類結果要學生核對確認才生效；用學校金鑰會扣每日額度。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/services/award_record_service.py"],
     "calls": ["app/services/award_record_service.py:extract_rows"]},
    {"key": "graduation_policy", "name": "畢業規定摘要", "group": "student",
     "where": "學生端小助手「畢業規定」", "link": None, "go": "admin.ai_settings_page",
     "reads": "學校公開的證照畢業規定網頁。",
     "saves": "摘要快取在系統，到期才重新整理。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/services/graduation_policy_summary.py"],
     "calls": ["app/services/graduation_policy_summary.py:refresh_if_due"]},
    {"key": "internship_resume_bio", "name": "實習履歷自傳（四段）", "group": "student",
     "where": "學生端「實習履歷」的一鍵生成", "link": None, "go": "admin.ai_settings_page",
     "reads": "學生勾選的已確認資料，以及學生自己寫的文字；不編造家庭與感受。",
     "saves": "只是預填，學生逐段修改、按儲存才算數。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/services/resume_bio_ai.py", "app/services/internship_resume_draft.py"],
     "calls": ["app/services/internship_resume_draft.py:family_paragraph", "app/services/resume_bio_ai.py:generate"]},
    {"key": "student_agent", "name": "學生的升學 Agent（請小助手幫我規劃升學）", "group": "student",
     "where": "學生端「推薦排序」頁的「請小助手幫我規劃升學」", "link": None, "go": "admin.ai_settings_page",
     "reads": "學生已確認的資料與校系加權，由 Agent 排序校系、查目標校系、必要時替已選的目標校系準備自傳草稿；送出前遮蔽個資。",
     "saves": "只存這次規劃的紀錄與自傳草稿，學生檢查修改後才算數；不會替學生決定目標校系。",
     "usage": None, "switch": "和背景巡檢是兩個獨立的開關；關閉後這顆按鈕不出現，網址打開也不會執行。",
     "modules": ["app/services/agent_advisor.py", "app/services/agent_engine.py"],
     "calls": ["app/services/agent_advisor.py:advisor_decider", "app/services/agent_engine.py:AiDecider.__call__", "app/services/agent_engine.py:GatewayDecider.__call__", "app/services/agent_engine.py:pick_decider"]},
    # ---------- 導師 ----------
    {"key": "teacher_summary", "name": "導師班級資料 AI 摘要", "group": "teacher",
     "where": "導師端班級總覽的「AI 摘要」", "link": None, "go": "admin.ai_settings_page",
     "reads": "只有匿名的總數（人數、有已確認資料的人數），沒有姓名、自由文字或缺曠。",
     "saves": "只顯示在畫面，不存。",
     "usage": None, "switch": NO_SWITCH,
     "modules": ["app/services/teacher_ai_summary.py"],
     "calls": ["app/services/teacher_ai_summary.py:summarize"]},
    {"key": "term_review", "name": "學期檢視草稿（概況、比較、改善建議）", "group": "teacher",
     "where": "導師端「學期回顧」；科主任端「學期回顧」（看全科）", "link": None, "go": "admin.ai_settings_page",
     "reads": "彙總後的匿名整數；範圍少於 5 人不送外部 AI，改用規則。",
     "saves": "草稿要負責人按「確認成立」才生效，「不採用」也留紀錄。",
     "usage": None, "switch": "導師權限「學期回顧」可由主任關閉；其餘不受功能開關控制。",
     "modules": ["app/services/term_review_service.py", "app/services/agent_trial.py"],
     "calls": ["app/services/term_review_service.py:generate", "app/services/agent_trial.py:_term_review"]},
    # ---------- 科辦與主任 ----------
    {"key": "staff_rules_search", "name": "科上規定文件查詢（本機，不用 AI）", "group": "staff",
     "where": "科辦與主任端右下角的小助手", "link": "admin.ai_assistant_page", "go": "admin.ai_assistant_page",
     "reads": "科上規定文件的原文段落。",
     "saves": "不存。這一項不呼叫外部 AI，列在這裡是讓管理員知道小助手對科辦只做文件查詢。",
     "usage": None, "switch": "不受功能開關控制。",
     "modules": ["app/services/assistant_service.py"],
     "calls": []},
    # ---------- 管理員 ----------
    {"key": "security_check", "name": "資安檢查（確認送出前遮蔽個資）", "group": "admin",
     "where": "管理員「資安檢查」頁", "link": "admin_security.security_check_page",
     "go": "admin_security.security_check_page",
     "reads": "只讀系統設定（有哪幾家 AI、有沒有金鑰），不送任何資料給 AI。",
     "saves": "只顯示檢查結果。",
     "usage": None, "switch": "不受功能開關控制。",
     "modules": ["app/services/security_check.py"],
     "calls": []},
    {"key": "admission_agent", "name": "升學簡章 Agent（擷取校系與加權）", "group": "admin",
     "where": "管理員「升學管道與簡章 Agent」頁；「規則與年度資料」頁按試跑時", "link": "admin.agent_home", "go": "admin.agent_home",
     "reads": "管理員上傳、貼上或系統抓到的公開簡章（先轉成文字）。「找來源」會用 Gemini 搜尋網頁（Google 搜尋）找各校官方網址，關閉時不搜尋，只用既有的來源清單。",
     "saves": "只存「候選」校系，管理員核准後學生才看得到。",
     "usage": ("brochure", None), "usage_note": "簡章擷取與巡檢兩者合計", "switch": "定期自動巡查可在 Agent 頁關閉。",
     "modules": ["app/services/admission_agent_service.py", "app/services/admission_channel_agents.py", "app/services/admission_forms_agent.py", "app/services/upkeep_trial.py"],
     "calls": ["app/services/upkeep_trial.py:run_ai", "app/services/admission_agent_service.py:discover_sources", "app/services/admission_agent_service.py:extract_programs", "app/services/admission_channel_agents.py:run", "app/services/admission_channel_agents.py:run.generate", "app/services/admission_forms_agent.py:collect", "app/services/admission_forms_agent.py:collect.generate"]},
    # ---------- 系統自動 ----------
    {"key": "agent_patrol", "name": "Agent 巡檢（定期檢查官方來源有沒有更新）", "group": "system",
     "where": "管理員「升學管道與簡章 Agent」頁的自動巡查", "link": "admin.agent_home", "go": "admin.agent_home",
     "reads": "各校公開的招生網頁；Agent 用工具決定下一步（讀來源、比對差異、擷取）。",
     "saves": "擷取結果都是候選；Agent 不會自己發布。AI 不能用時改走固定流程。",
     "usage": ("brochure", None), "usage_note": "簡章擷取與巡檢兩者合計", "switch": "定期自動巡查可在 Agent 頁調整間隔或關閉。",
     "modules": ["app/services/agent_engine.py", "app/services/agent_patrol.py"],
     "calls": ["app/services/agent_patrol.py:patrol_decider", "app/services/agent_engine.py:AiDecider.__call__", "app/services/agent_engine.py:GatewayDecider.__call__", "app/services/agent_engine.py:pick_decider"]},
)

# 不呼叫 AI 的項目（只是列出讓管理員知道），沒有功能開關
NO_SWITCH_KEYS = ("staff_rules_search", "security_check")
SWITCH_PREFIX = "ai_feature_"  # system_settings 的鍵：ai_feature_<key>，值 "1" 開啟、"0" 關閉
SWITCH_ACTION = "ai.feature_switch"

# 定義或轉接 AI 呼叫的檔案本身，不算「呼叫點」
DEFINERS = ("app/services/gemini_client.py", "app/services/ollama_client.py", "app/services/ai_gateway.py")


# 功能 A-16｜共用程式
def get_item(key):
    return next((item for item in ITEMS if item["key"] == key), None)


# 這個 AI 功能可不可以讓管理員開關
# 功能 A-16｜共用程式
def switchable(key):
    return get_item(key) is not None and key not in NO_SWITCH_KEYS


# 讀寫的資料表：系統設定
# 功能 A-07、A-16、C-06、F-28、S-06、S-26、S-39、S-40、S-53、S-66、S-67、S-69｜共用程式
# 功能 T-02、T-12、T-18、T-23｜共用程式
def enabled(key):
    """這個 AI 功能目前有沒有開。沒設定過＝開啟（跟 feature_switches 的 default: True 一樣）。

    資料庫讀取出錯時也當作「開啟」：和 feature_switches.is_enabled（出錯當關閉）刻意相反。
    那邊是「不把可能壞掉的入口亮出來」；這裡若出錯就關掉，整站的 AI 功能會因為一次資料庫小錯誤全部失效，
    傷害更大。功能真的要關，是管理員在總覽按的，不該被錯誤誤觸發。
    """
    from sqlalchemy.exc import SQLAlchemyError

    from app.models import SystemSetting
    try:
        # 這個檢查會在呼叫端的交易中途執行：不能 autoflush（會把呼叫端還沒寫完的變更送出去），
        # 出錯也不能 rollback（會把呼叫端沒提交的變更丟掉），所以只讀、出錯就當開啟
        with db.session.no_autoflush:
            row = SystemSetting.query.filter_by(key=SWITCH_PREFIX + key).first()
    except SQLAlchemyError:
        return True
    return row is None or row.value != "0"


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 A-16｜共用程式
def save_enabled(key, on, actor):
    """存開關並寫操作紀錄（資料與歷史都不刪）；呼叫端負責 commit。回傳 (有沒有變動)。"""
    from app.models import AuditLog, SystemSetting
    if not switchable(key):
        raise KeyError(key)
    previous = enabled(key)
    row = SystemSetting.query.filter_by(key=SWITCH_PREFIX + key).first()
    value = "1" if on else "0"
    if row:
        row.value, row.updated_by_id = value, actor.id
    else:
        db.session.add(SystemSetting(key=SWITCH_PREFIX + key, value=value, updated_by_id=actor.id))
    db.session.add(AuditLog(user_id=actor.id, action=SWITCH_ACTION, target_type="system_setting",
                            detail_json={"feature": key, "from": previous, "to": bool(on)}))
    return previous != bool(on)


# 把 AI 功能清單依分組整理好，給管理員「AI 總覽」頁顯示
# 功能 A-16｜共用程式
def grouped():
    return [(code, label, [i for i in ITEMS if i["group"] == code]) for code, label in GROUPS]


def all_calls():
    """清單裡登記的呼叫點（檔案:函式名稱）。"""
    return {call for item in ITEMS for call in item["calls"]}


def _usage_counts():
    """最近 30 天各功能的次數 {(功能, 子類或 None): 次數}；取不到回傳 None。"""
    try:
        counts = {}
        for section in ai_run_log.summary():
            counts[(section["key"], None)] = section["total"]
            for run in section["runs"]:
                sub = run.get("sub")
                if sub:
                    counts[(section["key"], sub)] = counts.get((section["key"], sub), 0) + 1
        return counts
    except Exception:  # 紀錄表有問題時總覽頁仍要能開
        return None


# 讀寫的資料表：AI 每日用量
# 功能 A-16｜共用程式
def usage_month():
    """頁首「用量與額度」積木：近 30 天 AI 執行總數、今天學校金鑰已扣次數與每人上限。取不到就是 None。"""
    try:
        # 成績單辨識（transcript）是本機 OCR，不是 AI，不算進 AI 次數
        total = sum(section["total"] for section in ai_run_log.summary() if section["key"] != "transcript")
        quota = ai_run_log.quota_summary()
        return {"total": total, "today_used": quota["today_used"], "limit": quota["limit"], "unlimited": quota["unlimited"]}
    except Exception:
        return None


# 功能 A-16｜共用程式
def usage_text(item, counts):
    if not item["usage"] or counts is None:
        return "沒有紀錄"
    text = f"{counts.get(tuple(item['usage']), 0)} 次"
    return f"{text}（{item['usage_note']}）" if item.get("usage_note") else text


# 讀寫的資料表：AI 每日用量、系統設定
# 功能 A-16｜共用程式
def overview():
    """總覽頁要的資料：目前狀態＋分組的功能清單。"""
    order = ai_gateway.order()
    models = [(name, ai_gateway.PROVIDERS[name]["label"], ai_gateway.model(name), ai_gateway.has_key(name))
              for name in order]
    counts = _usage_counts()
    groups = [{"code": code, "label": label,
               "items": [{**item, "usage_text": usage_text(item, counts), "switchable": switchable(item["key"]),
                          "on": enabled(item["key"])} for item in items]}
              for code, label, items in grouped()]
    return {"order": order, "models": models, "groups": groups, "item_count": len(ITEMS), "month": usage_month()}
