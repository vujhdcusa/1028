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


def planning():
    """「規劃待辦」：只有學生，訊息裡出現這些詞才會提出計畫，要學生按同意才建立。"""
    return {"words": list(assistant_agent_service.PLAN_WORDS),
            "hours": int(assistant_agent_service.PLAN_EXPIRY.total_seconds() // 3600)}


def offline_passages():
    return assistant_service.OFFLINE_PASSAGES


# ---------- 預覽送給 AI 的資料（2026-12-01 使用者要求：看得到系統給了小助手什麼） ----------

PREVIEW_LIMIT = 3000  # 每個工具最多顯示幾個字，自傳很長時不撐爆頁面


def preview_choices(limit=8):
    """預覽的快速選項，回傳 [(學號, 姓名)]。
    展示站只列登入頁「Demo 快速登入」的學生（不會列到真實帳號或延畢測試名單）；
    正式站沒有示範帳號，改列有目標校系的學生（資料最完整）。"""
    from flask import current_app

    from app.models import StudentProfile, StudentTarget, User
    query = StudentProfile.query.join(User, User.id == StudentProfile.user_id).filter(User.role == "student")
    demo = [a.get("username") for a in (current_app.config.get("DEMO_ACCOUNTS") or []) if a.get("role") == "student"]
    if demo:
        query = query.filter(User.username.in_(demo))
    else:
        query = query.filter(StudentProfile.user_id.in_(StudentTarget.query.with_entities(StudentTarget.student_id)))
    return [(p.student_no, p.user.display_name) for p in query.order_by(StudentProfile.student_no).limit(limit)]


def _shown(value):
    import json
    text = json.dumps(value, ensure_ascii=False, indent=2)
    return text if len(text) <= PREVIEW_LIMIT else text[:PREVIEW_LIMIT] + f"\n…（後面還有 {len(text) - PREVIEW_LIMIT} 字，這裡省略）"


def preview_for_student(student_no, actor):
    """以這位學生的身分，列出小助手會送給 AI 的東西：開場說明，以及每項資料「開著的話會送什麼」。
    只讀資料；會寫一筆操作紀錄（管理員看了誰）。呼叫端負責 commit。"""
    from app.models import AuditLog, StudentProfile, StudentTarget
    from app.services import assistant_settings, knowledge_service
    from app.services.ai_privacy import outbound_payload
    from app.services.deidentify import known_values_for
    profile = StudentProfile.query.filter_by(student_no=student_no).first()
    if not profile or not profile.user or profile.user.role != "student":
        return {"error": f"找不到學號 {student_no} 的學生。"}
    student = profile.user
    known = known_values_for(student)
    off = assistant_settings.disabled()["student"]
    target = StudentTarget.query.filter_by(student_id=student.id).order_by(StudentTarget.selected_at).first()
    code = target.program.program_code if target else None

    def payload(name):
        if name == "search_department_rules":
            return {"說明": "依學生問的問題，從下面這些文件找最相關的段落送出；送什麼段落要看問題而定。",
                    "可查的文件": knowledge_service.documents()}
        if name == "list_admission_programs":
            programs = assistant_tools.list_admission_programs(student)["programs"]
            return {"說明": f"共 {len(programs)} 個正式校系，下面只列前 3 個。", "programs": programs[:3]}
        if name == "get_my_overview":
            return assistant_tools.get_my_overview(student)
        if not code:
            return {"說明": "這位學生還沒選目標校系，問到這項時小助手會請學生先選。"}
        if name == "get_my_target_gap":
            return {"說明": f"以第一個目標校系（志願代碼 {code}）為例。", **assistant_tools.get_my_target_gap(student, code)}
        if name == "check_my_autobiography":
            return {"說明": f"以第一個目標校系（志願代碼 {code}）為例。", **assistant_tools.check_my_autobiography(student, code)}
        return {}

    tools = []
    for name, (_function, _declaration, label) in assistant_tools.STUDENT_TOOLS.items():
        row = {"name": name, "label": label, "off": name in off, "locked": name in assistant_settings.LOCKED}
        if not row["off"]:
            try:
                row["text"] = _shown(outbound_payload(payload(name), known))
            except assistant_tools.ToolError as exc:
                row["text"] = str(exc)
        tools.append(row)
    db_note = AuditLog(user_id=actor.id, action=assistant_settings.PREVIEW_ACTION, target_type="user",
                       target_id=student.id, detail_json={"page": "admin.ai_assistant_page"})
    from app.extensions import db
    db.session.add(db_note)
    return {"student_no": student_no, "name": student.display_name,
            "instruction": outbound_payload(assistant_service.system_instruction(student, "（管理員預覽）"), known),
            "tools": tools}
