"""管理員「小助手」頁的資料（2026-11-28，G5）：小助手能做什麼，直接從程式登記的工具讀出來，不手寫清單。

- 工具名稱、說明、誰可以用：來自 assistant_tools 的 STUDENT_TOOLS、TEACHER_TOOLS（`_decl` 的 name 與 description）。
- 「會讀哪些資料」「範例問法」是人話補充，放在下面的 READS、EXAMPLES；新增工具卻沒補，tests/test_admin_ai_hub.py 會失敗。
- 科辦與管理員沒有登記工具：小助手只做科上文件查詢（assistant 路由直接呼叫 offline_answer）。
"""
from app.services import assistant_agent_service, assistant_service, assistant_tools

ROLE_LABEL = {"student": "學生", "teacher": "導師", "staff": "科辦與主任", "admin": "管理員"}

READS = {
    "search_department_rules": "科上規定文件的段落（畢業門檻、重補修、專題、轉科、二技時程等）。",
    "list_admission_programs": "系統裡正式的二技校系、志願代碼與備審加權。",
    "get_my_overview": "學生自己的已確認資料概況：畢業門檻現況（證照幾張、學分還差多少）、六類資料筆數、證照、目標校系、準備度、導師確認與自傳狀態。",
    "get_my_target_gap": "學生自己對某個校系的缺件比對（每個評分項目已有與缺少的資料）。",
    "check_my_autobiography": "學生自己某校系的自傳與已確認資料，檢查自傳內容有沒有依據。",
    "list_my_class_students": "導師班上學生的資料筆數、目標校系、準備度（對話裡用「學生代號」，不出現姓名）。",
    "get_student_overview": "導師班上某位學生的資料概況（用學生代號查）。",
    "get_student_target_gap": "導師班上某位學生對某校系的缺件比對。",
    "check_student_autobiography": "導師班上某位學生的自傳與已確認資料。",
}

EXAMPLES = {
    "search_department_rules": "「畢業門檻要幾張證照？」「重修怎麼選課？」",
    "list_admission_programs": "「有哪些二技校系可以選？」「某校系的備審加權是多少？」",
    "get_my_overview": "「我現在準備到哪裡了？」「我有哪些證照？」",
    "get_my_target_gap": "「我報某某校系還缺什麼資料？」",
    "check_my_autobiography": "「幫我檢查自傳有沒有寫到沒有證明的事」",
    "list_my_class_students": "「我班上誰還沒選目標校系？」",
    "get_student_overview": "「學生代號1 的資料到哪了？」",
    "get_student_target_gap": "「學生代號2 報某校系還缺什麼？」",
    "check_student_autobiography": "「學生代號3 的自傳有依據嗎？」",
}


# 功能 A-17｜共用程式
def tools():
    """每項工具一列：{name, label, description, roles, reads, example}；roles 是可以用的角色名稱。"""
    rows = {}
    for role, registry in (("student", assistant_tools.STUDENT_TOOLS), ("teacher", assistant_tools.TEACHER_TOOLS)):
        for name, (_function, declaration, label) in registry.items():
            row = rows.setdefault(name, {"name": name, "label": label, "description": declaration["description"],
                                         "roles": [], "role_keys": [], "reads": READS.get(name, ""),
                                         "example": EXAMPLES.get(name, "")})
            row["roles"].append(ROLE_LABEL[role])
            row["role_keys"].append(role)
    return list(rows.values())


# 功能 A-17｜共用程式
def planning():
    """「規劃待辦」：只有學生，訊息裡出現這些詞才會提出計畫，要學生按同意才建立。"""
    return {"words": list(assistant_agent_service.PLAN_WORDS),
            "hours": int(assistant_agent_service.PLAN_EXPIRY.total_seconds() // 3600)}


# 小助手沒連 AI 時可以直接回答的內建段落
# 功能 A-17｜共用程式
def offline_passages():
    return assistant_service.OFFLINE_PASSAGES
