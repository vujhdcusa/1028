"""學生對話 Agent 的安全導引與同意式計畫。

AI 可以閱讀資料、提出下一步；但建立可追蹤的規劃紀錄前，必須由學生按下同意。
站內連結完全由伺服器產生，模型不會提供任意 URL。
"""

import re
from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import AgentTask, SourceDocument, StudentTarget
from app.services.gap_service import analyze_gap
from app.services.journey_service import CATEGORY_LABELS, build_journey


PLAN_WORDS = ("規劃", "計畫", "待辦", "下一步", "幫我安排", "重新分析", "更新準備度")
PLAN_EXPIRY = timedelta(hours=24)


SAFE_PATHS = {
    "grades": "/student/learning-profile",
    "credentials": "/student/learning-profile/credentials",
    "activities": "/student/portfolio",
    "targets": "/student/targets",
    "autobiography": "/student/autobiography/overview",
    "schedule": "/student/schedule",
    "graduation": "/student/graduation-check",
    "files": "/student/files",
    "workbench": "/student/workbench",
    "matching": "/student/matching",
    "attendance": "/student/attendance-records",
    "pathways": "/student/pathways",
}

CATEGORY_PATHS = {
    "grades": "grades", "credential": "credentials", "activity": "activities",
    "competition": "activities", "service": "activities", "leadership": "activities",
}


def _link(label, path_name):
    """只使用白名單內的站內路徑，服務在背景執行時也能安全回傳連結。"""
    return {"label": label, "url": SAFE_PATHS[path_name]}


FILE_WORDS = ("檔案", "上傳的", "傳上去", "原檔", "佐證")
WHERE_WORDS = ("在哪", "哪裡", "放哪", "去哪", "找不到", "不見")


# 功能 C-06、S-03｜共用程式
def is_file_question(message):
    """「我剛剛上傳的成績單在哪裡？」這類找檔案的問題（B27，2026-11-14 假學生實測：沒開 AI 時回了重補修段落）。"""
    text = message or ""
    return "我的檔案" in text or (any(w in text for w in FILE_WORDS + ("上傳",)) and any(w in text for w in WHERE_WORDS))


FILE_ANSWER = ("你上傳過的檔案都在「我的資料 → 我的檔案」：成績單、證照的原始檔，還有每一筆活動與經歷的佐證，"
               "每一筆都寫了存在哪、會不會放進備審。按下面的按鈕就能過去。")


GRADUATION_ASK_WORDS = ("差", "缺", "還要", "還需", "夠不夠", "夠嗎", "能畢業", "可以畢業", "畢得了", "幾學分", "多少學分",
                        "達到", "達成", "過了", "符合", "通過")
# 沒講「畢業」也算問自己的缺口：「我的學分夠不夠」「我還缺幾張證照」（12-01 實測這兩句交給 AI 答錯）
CREDIT_ASK_WORDS = ("夠", "還差", "還缺", "差幾", "缺幾", "差多少", "缺多少")
# 不放「幾張」：「畢業門檻要幾張證照？」是問規定，要交給科上文件回答
CERTIFICATE_ASK_WORDS = ("夠", "還差", "還缺", "差幾", "缺幾")
# 問規定或辦法的說法，不當成問自己的現況
RULE_WORDS = ("怎麼", "如何", "哪裡", "在哪", "規定", "要幾", "需要幾", "是什麼", "什麼是")
NOT_OWN_STATUS_WORDS = RULE_WORDS + ("抵免", "重補修", "報名", "考試")


# 功能 C-06｜共用程式
def is_own_graduation_question(message):
    """學生問自己畢業門檻、學分、證照夠不夠。問規定、問辦法（怎麼、哪裡、要幾張、抵免…）不算。"""
    text = (message or "").replace(" ", "").replace("　", "")
    if any(word in text for word in ("畢業", "門檻")) and any(word in text for word in GRADUATION_ASK_WORDS):
        return not any(word in text for word in RULE_WORDS)
    if any(word in text for word in NOT_OWN_STATUS_WORDS):
        return False
    if "學分" in text and any(word in text for word in CREDIT_ASK_WORDS):
        return True
    return "證照" in text and any(word in text for word in CERTIFICATE_ASK_WORDS)


# 讀寫的資料表：證照成果、課程規劃版本、課程與成績紀錄、系統設定
# 功能 C-06｜共用程式
def graduation_gap_answer(user, message):
    """學生問「我畢業還差什麼」這類問題：直接用畢業門檻頁同一套計算回答，不交給 AI 猜。不是這類問題回傳 None。
    （12-01 實測：本機 AI 照科上文件回答「還差三張證照」，但這位學生三張都已採計，缺的是學分。）"""
    if getattr(user, "role", None) != "student" or not is_own_graduation_question(message):
        return None
    from app.services.assistant_settings import is_on
    if not is_on("student", "get_my_overview"):  # 管理員關掉「查你的資料」，畢業現況也不讀
        return None
    from app.services import graduation_check_service as check
    year, lines = check.summary_lines(user)
    head = f"依你已確認的資料（{year} 學年度入學）：" if year else "依你已確認的資料："
    return head + "\n" + "\n".join(lines) + "\n" + "這是提醒，不是正式審查；正式畢業資格以教務處為準。"


# ---------- 系統直接回答的操作與建議問題（12-01 深度實測第 7 項） ----------
# 本機小模型對這幾類問題答錯：問適合哪間學校答「康寧大學」、問怎麼打包只列簡章文件、問缺曠講學分。
# 這些答案系統自己就有，不交給 AI。

PACKAGE_WORDS = ("打包", "zip", "壓縮檔", "下載備審", "備審下載", "匯出備審", "產出備審")
RECOMMEND_WORDS = ("適合", "推薦", "可以報", "能報", "報哪", "選哪", "建議我報", "建議報")
RECOMMEND_OBJECTS = ("學校", "校系", "科系", "哪間", "哪些", "哪一間", "哪所", "二技", "大學")
ATTENDANCE_WORDS = ("缺曠", "曠課", "缺課", "請假", "扣考")


# ---------- 有固定答案的規定問題（12-24 回報 F-291） ----------
# 本機 AI 把「準備度」當成報名資格、說不出四技和二技差在哪；答案系統裡都有出處，直接回答。

# 要明確在問「可以報幾個」才答：「報幾個系」「最多…系」「報的系有上限」；不跨標點
_THING, _GAP = "(?:校系|科系|系|志願|學校)", "[^，。？?！!、；]"
LIMIT_ASK = (f"(?:報名?|填|選)(?!告){_GAP}{{0,4}}(?:幾|多少)(?:個|間|所)?{_THING}"
             f"|(?:最多|上限){_GAP}{{0,4}}(?:報名?|填|選)(?!告){_GAP}{{0,5}}{_THING}"
             f"|(?:報名?|填|選)(?!告){_GAP}{{0,6}}{_THING}{_GAP}{{0,4}}上限")


def _limit_answer(user, message, text):
    """「臺中科大最多可以報幾個系？」：照各校簡章的報名限制回答；查不到就說查不到，不說沒有限制。"""
    if not re.search(LIMIT_ASK, text) or any(w in text for w in ("統測", "加權", "配分", "系可以選", "系可選", "系能選")):
        return None
    from app.services import application_limits, assistant_service
    programs, _missing = assistant_service.mentioned_programs(message, user)
    if not programs:
        return None
    # 問了哪個管道就只答那個；沒說就日間部、進修部、技優都列（插大各校規定多，問到才列）
    asked = [key for key, words in (("day", ("日間",)), ("night", ("進修",)), ("skill", ("技優", "甄審")),
                                    ("transfer", ("插大", "轉學"))) if any(w in text for w in words)]
    channels = asked or ["day", "night", "skill"]
    lines, sources = [], []
    for school in dict.fromkeys(p.school_name for p in programs):
        years = [p.admission_year for p in programs if p.school_name == school]
        rules = application_limits.for_school(school, channels, max(years))
        for rule in {r["text"]: r for r in rules}.values():
            lines.append(f"・{school}：{rule['text']}" + ("" if rule["checked"] else "（系統自動找到，還沒有人核對）"))
            if rule["link"]:
                sources.append({"title": f"{school}簡章第 {rule['page']} 頁", "url": rule["link"]})
        if not rules:
            lines.append(f"・{school}：系統裡沒有這所學校{('、'.join({'day': '日間部', 'night': '進修部', 'skill': '技優甄審', 'transfer': '插大'}[k] for k in asked))}「最多報幾個系」的規定。這不代表沒有限制，請看簡章或問招生單位。")
    lines.append("準備度只是看你的資料準備到哪裡，不是報名資格，也不影響你能報幾個系；報名規定以招生簡章為準。")
    return "\n".join(lines), sources, ["查各校報名限制"], [_link("看目標校系", "targets")]


def _pathway_answer(text):
    """「四技二專和二技差在哪裡？」：用「升學路線比較」頁同一份內容。"""
    if not ("二技" in text and any(w in text for w in ("四技", "插大", "轉學考"))
            and any(w in text for w in ("差在", "差別", "差異", "什麼差", "差什麼", "差哪", "不同", "不一樣", "比較", "區別"))) or any(
            w in text for w in ("統測", "考科", "科目", "準備度", "分數", "學費", "學分", "還差", "報名", "時間")):
        return None
    from app.services import pathways
    wanted = ["twotech"] + (["fouryear"] if "四技" in text else []) + (["transfer"] if "插大" in text or "轉學" in text else [])
    paths = {p["key"]: p for p in pathways.build_pathways("", "")}
    lines = []
    for key in wanted:
        lines.append(f"【{paths[key]['title']}】")
        lines += [f"・{label}：{value}" for label, value in paths[key]["facts"][:3]]
        if paths[key]["warning"]:
            lines.append(f"・注意：{paths[key]['warning']}")
    lines.append("五專畢業生一般走二技。")
    return "\n".join(lines), [{"title": "升學路線比較", "url": SAFE_PATHS["pathways"]}], ["查升學路線比較"], [
        _link("看升學路線比較", "pathways")]


def _certificate_remedy_answer(user, text):
    """「證照沒考到 3 張怎麼辦？」：先列科上規定的補救方式，再附學生自己的現況。"""
    if not ("證照" in text and any(w in text for w in ("補救", "沒考到", "考不到", "沒考過", "考不過", "考不滿", "沒有考到"))
            and any(w in text for w in ("張", "畢業", "門檻", "補救", "怎麼辦"))):
        return None
    if "學分" in text and any(w in text for w in CREDIT_ASK_WORDS):  # 同時問學分還差多少：交給畢業現況回答
        return None
    from app.services import upkeep_files, upkeep_values
    content = upkeep_files.text("doc", "graduation-requirements") or ""  # 管理員改過就用那一版
    start = content.find("### 配套措施")
    if start < 0:
        return None
    section = content[start:].split("\n六、")[0].strip().lstrip("# ")
    profile = getattr(user, "student_profile", None)
    minimum = upkeep_values.certificate_rule(profile.admission_year if profile else None)["minimum"]
    answer = f"你這一屆的畢業門檻要 {minimum} 張證照。沒考到的話，" + section[section.index("可以"):] if "可以" in section else section
    from app.services.assistant_settings import is_on
    if is_on("student", "get_my_overview"):
        from app.services import graduation_check_service as check
        mine = [line for line in check.summary_lines(user)[1] if "證照" in line]
        if mine:
            answer += "\n\n你目前的狀況：\n" + "\n".join(mine)
    return (answer + "\n要用哪一種補救，請先和導師或科辦確認。",
            [{"title": "資訊管理科學生畢業門檻實施要點", "url": SAFE_PATHS["graduation"]}], ["查科上規定"],
            [_link("看畢業門檻", "graduation")])


# 讀寫的資料表：招生規則版本、證照成果、課程規劃版本、課程與成績紀錄、學生升學目標、系統設定
# 功能 C-06｜共用程式
def rule_answer(user, message):
    """回傳 (回答, 來源, 步驟, 連結) 或 None：報名系數限制、二技和四技差別、證照沒考到的補救。"""
    if getattr(user, "role", None) != "student":
        return None
    text = (message or "").replace(" ", "").replace("　", "")
    return _limit_answer(user, message, text) or _pathway_answer(text) or _certificate_remedy_answer(user, text)


# 讀寫的資料表：招生規則版本、招生時程、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出、學習歷程成果、學校……
# 功能 C-06｜共用程式
def guide_answer(user, message):
    """回傳 (回答, 來源, 步驟, 連結) 或 None。只處理學生：找檔案、怎麼打包、適合報哪些校系、缺曠規定。"""
    if getattr(user, "role", None) != "student":
        return None
    text = (message or "").replace(" ", "").lower()
    if is_file_question(message):
        return FILE_ANSWER, [], ["指路"], [_link("前往我的檔案", "files")]
    if any(w in text for w in PACKAGE_WORDS):
        answer = ("打包備審資料的步驟：\n1. 到「備審資料 → 各校備審進度」，點你要打包的目標校系。\n"
                  "2. 在那一頁往下找到「產出備審資料」。\n"
                  "3. 「產出備審資料」上方就有「下載 Word 備審」和「打包 ZIP」兩個按鈕，不用展開；ZIP 會把自傳、成績單、證照和佐證打包在一起。\n"
                  "還沒選目標校系的話，要先到「目標校系」加一間。")
        return answer, [], ["指路"], [_link("前往各校備審進度", "workbench"), _link("前往目標校系", "targets")]
    if any(w in text for w in ATTENDANCE_WORDS):
        answer = ("科上文件裡沒有寫缺曠、扣考的規定，這部分請看學生手冊或直接問導師、學務處。\n"
                  "你自己的學期缺曠合計在「缺曠記錄」可以看；缺曠資料只有你、導師和科辦看得到，系統不會送給 AI。")
        return answer, [], ["指路"], [_link("前往缺曠記錄", "attendance")]
    if any(w in text for w in RECOMMEND_WORDS) and any(w in text for w in RECOMMEND_OBJECTS):
        return _recommend_answer(user)
    return None


def _recommend_answer(user):
    """用「推薦排序」頁同一套排序列出前幾間二技校系；管理員關掉查校系資料時不回答。"""
    from app.services.assistant_settings import is_on
    if not is_on("student", "list_admission_programs"):
        return None
    from app.services.admission_service import published_programs
    from app.services.matching_service import is_transfer, low_relation, rank_programs
    programs = published_programs()
    rows = [r for r in rank_programs(user, programs) if not is_transfer(r["program"]) and r["status"] != "ineligible"]
    class_name = user.student_profile.class_name if user.student_profile else ""
    home = any(name in (class_name or "") for name in ("資管科", "資訊管理科"))

    def is_home(program):
        department = (program.department_name or "").split("（", 1)[0].split("(", 1)[0].replace(" ", "")
        return home and department in {"資管系", "資訊管理系", "資訊管理學系"}

    rows.sort(key=lambda r: (low_relation(r["program"], r["related"], is_home(r["program"]), home),
                             r["fit"] is None, -(r["fit"] or 0), r["program"].school_name, r["program"].department_name))
    related = [r for r in rows if is_home(r["program"]) or r["related"] is True] or rows
    top, seen = [], set()
    for r in related:  # 同一間學校同一個系有不同招生管道時只列準備度最高的那一筆
        key = (r["program"].school_name, (r["program"].department_name or "").split("（", 1)[0].split("(", 1)[0])
        if key not in seen:
            seen.add(key)
            top.append(r)
        if len(top) == 5:
            break
    if not top:
        return None
    lines = [f"{index}. {r['program'].school_name} {r['program'].department_name}"
             + (f"：準備度 {r['fit']}%" if r["fit"] is not None else "：準備度還算不出來")
             for index, r in enumerate(top, start=1)]
    answer = ("依你已確認的資料，系統裡和你的科別相關、準備度最高的二技校系是：\n" + "\n".join(lines)
              + "\n準備度是你的資料對照各校簡章評分項目算出來的，不是錄取機率；能不能報名以招生簡章為準。"
              "完整排行和每一間的理由在「推薦排序」。")
    return answer, [{"title": "推薦排序", "url": "/student/matching"}], ["查校系資料", "排序校系"], [
        _link("前往推薦排序", "matching"), _link("前往目標校系", "targets")]


# 功能 C-06、S-03｜共用程式
def navigation_links(user, message):
    """依學生的問題回傳最多兩個安全的站內導引連結。"""
    if user.role != "student":
        return []
    text = (message or "").lower()
    links = []
    if is_file_question(message):
        links.append(_link("前往我的檔案", "files"))
    if any(word in text for word in ("畢業", "門檻", "學分")):
        links.append(_link("查看畢業門檻提醒", "graduation"))
    if any(word in text for word in ("ocr", "辨識", "核對", "成績單", "成績", "上傳")):
        links.append(_link("前往成績單與 OCR 核對", "grades"))
    if any(word in text for word in ("證照", "證書", "檢定")):
        links.append(_link("前往證照資料", "credentials"))
    if any(word in text for word in ("活動", "競賽", "服務", "幹部", "經歷")):
        links.append(_link("前往活動與經歷", "activities"))
    if any(word in text for word in ("校系", "志願", "準備度", "缺什麼", "缺件", "二技")):
        links.append(_link("前往目標校系", "targets"))
    if any(word in text for word in ("自傳", "備審", "書審")):
        links.append(_link("前往備審資料與自傳", "autobiography"))
    if any(word in text for word in ("報名", "時程", "日期")):
        links.append(_link("查看升學時程", "schedule"))
    unique = []
    for link in links:
        if link not in unique:
            unique.append(link)
    return unique[:2]


def _plan_payload(task):
    # JSON 欄位不可原地修改；建立新 dict 才能讓 SQLAlchemy 確實寫入待辦與執行結果。
    payload = dict(task.result_json or {})
    return {
        "id": task.id,
        "title": payload.get("title", "整理我的學習歷程計畫"),
        "reason": payload.get("reason", ""),
        "steps": payload.get("steps", []),
        "preview_todos": payload.get("preview_todos", []),
        "status": task.status,
        "action_url": f"/assistant/plans/{task.id}/approve",
        "reject_url": f"/assistant/plans/{task.id}/reject",
    }


def _todo(title, note, path_name, key, **metadata):
    """待辦只連到站內白名單頁面，不能由模型或資料庫任意指定網址。"""
    return {"key": key, "title": title, "note": note, "url": SAFE_PATHS[path_name],
            "status": "open", **metadata}


def _unconfirmed_document_count(user):
    return SourceDocument.query.filter(
        SourceDocument.owner_id == user.id, SourceDocument.status != "confirmed"
    ).count()


def _build_todos(user, journey, targets, unconfirmed):
    """根據已確認資料建立學生自己可追蹤的下一步，不改動任何學習歷程。"""
    todos = []
    if unconfirmed:
        todos.append(_todo("核對 OCR 資料", f"還有 {unconfirmed} 份上傳資料尚未確認；確認前不會納入分析。",
                           "grades", "confirm-ocr", kind="confirm_ocr"))

    if not targets:
        todos.append(_todo("選擇目標校系", "先選擇想申請的校系，Agent 才能依實際加權整理缺件。",
                           "targets", "choose-targets", kind="choose_targets"))
    else:
        target_items = []
        for target in targets:
            gap = analyze_gap(user, target.program, journey)
            for item in gap["items"]:
                if item["status"] not in ("missing", "partial") or not item["missing"]:
                    continue
                target_items.append((item["weight"], target, item))
        # 每個待辦保留校系與原始項目，依真正的簡章加權排序，而不是把所有校系的缺件混在一起。
        for weight, target, item in sorted(target_items, key=lambda row: -row[0])[:3]:
            missing = item["missing"]
            path_name = CATEGORY_PATHS.get(missing[0], "targets")
            labels = "、".join(CATEGORY_LABELS[key] for key in missing)
            school = f"{target.program.school_name}{target.program.department_name}"
            todos.append(_todo(
                f"{school}：補強「{item['name']}」",
                f"此項占 {weight}%；目前缺少：{labels}。",
                path_name, f"target-{target.id}-item-{item['id']}", kind="target_gap",
                target_id=target.id, item_id=item["id"], weight=weight,
            ))

    if journey["totals"]["grades"] == 0:
        todos.append(_todo("補上成績資料", "上傳成績單後，請逐筆核對 OCR 結果。",
                           "grades", "add-grades", kind="category", category="grades"))
    if journey["totals"]["credential"] == 0:
        todos.append(_todo("整理證照資料", "新增或確認已取得的證照，讓準備度分析更完整。",
                           "credentials", "add-credentials", kind="category", category="credential"))
    if not any(journey["totals"][key] for key in ("activity", "competition", "service", "leadership")):
        todos.append(_todo("補充活動與經歷", "填入已確認的活動、競賽、服務或幹部經歷。",
                           "activities", "add-experience", kind="experience"))
    if targets:
        todos.append(_todo("檢查備審與自傳", "依目標校系加權檢查缺件與自傳佐證。",
                           "autobiography", "check-autobiography", kind="autobiography"))
    return todos[:5]


def _todo_state(user, todo, journey=None):
    """待辦一旦因學生補齊真實資料而完成，紀錄頁就自動顯示完成。

    學生自己按過「標記完成／重新開啟」的待辦（manual），以學生的選擇為準，不再自動判斷，
    否則資料已補齊的待辦按「重新開啟」也會立刻被改回完成。
    """
    if todo.get("manual"):
        return todo.get("status", "open")
    kind = todo.get("kind")
    journey = journey or build_journey(user)
    if kind == "confirm_ocr":
        return "completed" if _unconfirmed_document_count(user) == 0 else todo.get("status", "open")
    if kind == "choose_targets":
        return "completed" if StudentTarget.query.filter_by(student_id=user.id, is_favorite=False).count() else todo.get("status", "open")
    if kind == "category":
        return "completed" if journey["totals"].get(todo.get("category"), 0) else todo.get("status", "open")
    if kind == "experience":
        return "completed" if any(journey["totals"][key] for key in ("activity", "competition", "service", "leadership")) else todo.get("status", "open")
    if kind == "target_gap":
        target = db.session.get(StudentTarget, todo.get("target_id"))
        if target and target.student_id == user.id:
            gap = analyze_gap(user, target.program, journey)
            item = next((row for row in gap["items"] if row["id"] == todo.get("item_id")), None)
            if item and item["status"] == "complete":
                return "completed"
    return todo.get("status", "open")


# 讀寫的資料表：AI 代理工作、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、原始文件、學生升學目標
# 功能 C-06、S-01、S-02、S-03、S-04｜共用程式
def plan_history(user, limit=8):
    """學生只讀取自己的 Agent 計畫紀錄；不回傳對話內容。"""
    query = (AgentTask.query.filter_by(task_type="assistant_plan", requester_id=user.id)
             .order_by(AgentTask.created_at.desc(), AgentTask.id.desc()))
    rows = (query.limit(limit) if limit else query).all()
    entries = []
    for task in rows:
        payload = task.result_json or {}
        entries.append({
            "id": task.id,
            "title": payload.get("title", "整理我的下一步計畫"),
            "status": task.status,
            "created_at": task.created_at.isoformat() if task.created_at else "",
            "finished_at": task.finished_at.isoformat() if task.finished_at else "",
            "executed_at": payload.get("executed_at", ""),
            "reason": payload.get("reason", ""),
            "steps": payload.get("steps", []),
            "preview_todos": payload.get("preview_todos", []),
            "todos": [{**todo, "status": _todo_state(user, todo)} for todo in payload.get("todos", [])]
            if task.status == "succeeded" else [],
        })
    return entries


def _expire_if_old(task):
    """未決定超過 24 小時的計畫改成取消；回傳是否已過期。"""
    created_at = task.created_at
    # SQLite 會讀回沒有 tzinfo 的時間；系統所有 Agent 時間都以 UTC 儲存。
    if created_at and created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if created_at and created_at < datetime.now(timezone.utc) - PLAN_EXPIRY:
        task.status = "cancelled"
        task.finished_at = datetime.now(timezone.utc)
        db.session.commit()
        return True
    return False


# 讀寫的資料表：AI 代理工作、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、原始文件、學生升學目標
# 功能 C-06、S-02｜共用程式
def propose_plan(user, message):
    """只提出可控計畫；同一位學生先前尚未決定的計畫不重複建立。"""
    if user.role != "student" or not any(word in (message or "") for word in PLAN_WORDS):
        return None
    pending = (AgentTask.query.filter_by(task_type="assistant_plan", requester_id=user.id, status="pending")
               .order_by(AgentTask.id.desc()).first())
    if pending:
        if not _expire_if_old(pending):
            return _plan_payload(pending)

    unconfirmed = _unconfirmed_document_count(user)
    targets = StudentTarget.query.filter_by(student_id=user.id, is_favorite=False).order_by(StudentTarget.selected_at).all()
    target_count = len(targets)
    # 規格：同意前就要讓學生看到「會產生哪些待辦」；同意時依當下資料重新產生，以免資料已變動。
    preview = _build_todos(user, build_journey(user), targets, unconfirmed)
    steps = ["讀取你的已確認成績、證照與學習歷程資料"]
    if unconfirmed:
        steps.append(f"保留 {unconfirmed} 份尚未確認的 OCR 資料，不納入分析")
    if target_count:
        steps.append("依已選目標校系重新整理準備度與缺件")
    else:
        steps.append("確認你尚未選目標校系，提供選校系導引")
    steps.append("建立這次可回看的 Agent 建議與下一步連結")
    task = AgentTask(
        task_type="assistant_plan", requester_id=user.id, target_type="student", target_id=user.id,
        status="pending", result_json={
            "title": "整理我的下一步計畫",
            "reason": "我會讀取已確認的個人資料、重新整理準備度與缺件；不會新增、修改或刪除你的學習歷程資料。",
            "steps": steps,
            "preview_todos": [{"title": todo["title"], "note": todo["note"], "kind": todo.get("kind")}
                              for todo in preview],
        },
    )
    db.session.add(task)
    db.session.commit()
    return _plan_payload(task)


# 學生採用或略過小助手提出的建議計畫
# 讀寫的資料表：AI 代理工作、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、原始文件、學生升學目標
# 功能 C-06、S-03｜共用程式
def decide_plan(user, plan_id, decision):
    task = db.session.get(AgentTask, plan_id)
    if not task or task.task_type != "assistant_plan" or task.requester_id != user.id:
        return None
    if task.status == "pending" and _expire_if_old(task):
        # 過期的計畫不能再同意：資料可能已經變了，請學生重新請 Agent 規劃。
        return {"status": "cancelled", "message": "這份計畫已超過 24 小時，已自動取消；請重新輸入「幫我規劃下一步」。",
                "links": []}
    if task.status != "pending":
        return {"status": task.status, "message": "這份計畫已經處理過了。", "links": []}
    if decision == "reject":
        task.status = "cancelled"
        task.finished_at = datetime.now(timezone.utc)
        db.session.commit()
        return {"status": "cancelled", "message": "好的，這份 Agent 計畫沒有執行。", "links": []}
    if decision != "approve":
        return None

    journey = build_journey(user)
    targets = StudentTarget.query.filter_by(student_id=user.id, is_favorite=False).order_by(StudentTarget.selected_at).all()
    todos = _build_todos(user, journey, targets, _unconfirmed_document_count(user))
    if targets:
        readiness = [analyze_gap(user, target.program, journey)["readiness"] for target in targets]
        summary = f"已依 {len(targets)} 所目標校系與已確認資料完成本次準備度整理。"
        result = {"target_count": len(targets), "readiness": readiness}
        links = navigation_links(user, "校系 缺件")
    else:
        summary = "已完成資料盤點；你還沒有選目標校系，選定後我才能做個人化準備度分析。"
        result = {"target_count": 0, "readiness": []}
        links = [_link("前往選擇目標校系", "targets")]
    # JSON 欄位不可原地修改；建立新 dict 才能讓 SQLAlchemy 確實寫入待辦與執行結果。
    payload = dict(task.result_json or {})
    payload.update({
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "result": result,
        "todos": todos,
    })
    task.result_json = payload
    task.status = "succeeded"
    task.finished_at = datetime.now(timezone.utc)
    db.session.commit()
    return {"status": "succeeded", "message": summary, "links": links, "todos": todos, "plan_id": task.id}


# 讀寫的資料表：AI 代理工作、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、原始文件、學生升學目標
# 功能 C-06、S-01｜共用程式
def set_todo_status(user, plan_id, todo_index, status):
    """學生手動完成或重新開啟自己的 Agent 待辦；不改任何學習歷程資料。"""
    task = db.session.get(AgentTask, plan_id)
    if not task or task.task_type != "assistant_plan" or task.requester_id != user.id or task.status != "succeeded":
        return None
    payload = dict(task.result_json or {})
    todos = list(payload.get("todos") or [])
    if todo_index < 0 or todo_index >= len(todos) or status not in {"open", "completed"}:
        return None
    todo = dict(todos[todo_index])
    now = datetime.now(timezone.utc).isoformat()
    # 行動紀錄用：每次「標記完成／重新開啟」都留一筆動作與時間，不記任何對話內容
    todo["history"] = list(todo.get("history") or []) + [{"action": status, "at": now}]
    todo["status"] = status
    todo["manual"] = True
    todo["completed_at"] = now if status == "completed" else None
    todos[todo_index] = todo
    payload["todos"] = todos
    task.result_json = payload
    db.session.commit()
    return {**todo, "status": _todo_state(user, todo), "plan_id": task.id, "todo_index": todo_index}


# 讀寫的資料表：AI 代理工作、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、原始文件、學生升學目標
def open_todo_count(user):
    """選單上的數字：還沒完成的待辦幾項、有沒有等你同意的計畫。整理資料只做一次，避免每頁都變慢。"""
    rows = (AgentTask.query.filter(AgentTask.task_type == "assistant_plan", AgentTask.requester_id == user.id,
                                   AgentTask.status.in_(("pending", "succeeded")))
            .order_by(AgentTask.created_at.desc(), AgentTask.id.desc()).all())
    pending = any(task.status == "pending" for task in rows)
    # 和待辦頁一致：同一個待辦在好幾份計畫都出現時只算最新那份
    todos, seen = [], set()
    for task in rows:
        for todo in (task.result_json or {}).get("todos", []) if task.status == "succeeded" else []:
            if todo.get("key") in seen:
                continue
            seen.add(todo.get("key"))
            todos.append(todo)
    if not todos:
        return {"open": 0, "pending_plan": pending}
    journey = build_journey(user)
    return {"open": sum(1 for todo in todos if _todo_state(user, todo, journey) != "completed"), "pending_plan": pending}
