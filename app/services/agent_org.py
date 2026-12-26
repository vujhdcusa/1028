"""Agent 組織圖：把 app/agent_skills/ 每個 SKILL.md 的「定義」表整理成一張圖要用的資料。

內容都從技能檔讀，不另外抄一份；技能檔改了，圖跟著變。
「誰會用到誰」照程式實際的呼叫寫在 USES，tests/test_agent_org.py 會核對那些呼叫還在。
"""

import re

from app.services import agent_skills
from app.services.admission_channel_agents import CHANNELS

FORMS = "required-forms-agent"
SHARED = ("find-brochure", "read-brochure-rules", "read-total-scoring")
CHANNEL_SHARED = ("find-brochure", "read-brochure-rules")
PATROL_SKILL, JOINT_SKILL = "source-patrol", "extract-joint-brochure"   # 圖上是「官方來源巡查」用的兩份指示

# 每個技能檔由哪一支程式讀進去（測試會檢查這支程式裡真的有讀它）
CALLED_FROM = {
    "find-brochure": "app/services/admission_channel_agents.py",
    "read-brochure-rules": "app/services/admission_channel_agents.py",
    "read-total-scoring": "app/services/admission_score_reader.py",
    FORMS: "app/services/admission_forms_agent.py",
    PATROL_SKILL: "app/services/agent_patrol.py",
    JOINT_SKILL: "app/services/admission_agent_service.py",
}

# 怎麼啟動：畫面上的按鈕，還是本機指令
HOW = {
    "read-total-scoring": "不是畫面上的按鈕：由本機指令 scripts/fill_scores_local.py 執行，補上各校「總成績怎麼算」。",
    FORMS: "管理員在「升學管道與簡章 Agent」頁，對某個招生管道按「找指定表件」時執行。",
    "find-brochure": "招生管道 Agent 找簡章時自動使用，沒有自己的按鈕。",
    "read-brochure-rules": "招生管道 Agent 讀簡章時自動接在指示後面，沒有自己的按鈕。",
}


def definition(slug):
    """技能檔「## 定義」那張表：[(項目, [(文字, 是不是程式名稱), ...]), ...]。"""
    found = re.search(r"^## 定義\n(.*?)(?=^## |\Z)", agent_skills.read(slug)["body"], re.M | re.S)
    rows = []
    for line in (found.group(1) if found else "").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ", 1)]
        if len(cells) != 2 or cells[0] in ("項目", "---") or set(cells[0]) <= set("-: "):
            continue
        parts = [(text, index % 2 == 1) for index, text in enumerate(cells[1].split("`")) if text]
        rows.append((cells[0], parts))
    return rows


def _node(slug, group, **extra):
    skill = agent_skills.read(slug)
    return {"slug": slug, "group": group, "title": skill["title"], "description": skill.get("description", ""),
            "definition": definition(slug), "path": skill["path"], "uses": [], "used_by": [],
            "how": HOW.get(slug, ""), "waiting": 0, "forms_waiting": 0, "channel": None, "label": skill["title"], **extra}


def chart(cards=()):
    """組織圖的資料。cards：admission_channel_agents.overview() 的結果，帶各管道的待核准數（沒給就都是 0）。"""
    by_key = {card["key"]: card for card in cards}
    channels = []
    for key, config in CHANNELS.items():
        card = by_key.get(key, {})
        channels.append(_node(config["skill"], "channel", channel=key, label=config["label"],
                              uses=list(CHANNEL_SHARED), waiting=card.get("waiting", 0),
                              forms_waiting=card.get("forms_waiting", 0),
                              how=f"管理員在「升學管道與簡章 Agent」頁按「{config['label']}」的開始查時執行。"))
    shared = [_node(slug, "shared") for slug in SHARED]
    forms = _node(FORMS, "forms", label="找指定表件", forms_waiting=sum(node["forms_waiting"] for node in channels))
    nodes = {node["slug"]: node for node in [*channels, *shared, forms]}
    for node in channels:
        for slug in node["uses"]:
            nodes[slug]["used_by"].append(node["slug"])
    return {"channels": channels, "shared": shared, "forms": forms, "nodes": nodes,
            "waiting": sum(node["waiting"] for node in channels), "forms_waiting": forms["forms_waiting"]}


# ---------- 整張圖：系統裡所有會用到 AI 的小助手 ----------
# 左邊「外勤」＝管理員可以派出去查；右邊「內勤」＝學生、導師按了才會動，不能由管理員代為執行。
# 內勤的內容直接讀 ai_catalog.ITEMS（那份清單有測試保證程式裡每個 AI 呼叫都登記了），這裡只補圖上放得下的短名字。
PAGES = "prospectus-pages-agent"
FIELD_INFO = {
    PAGES: {"description": "打開每一本簡章，找出配分那一頁裁成截圖，並從聯招會簡章整理備審提醒。", "page": "admin.year_data_page",
            "rows": [("負責什麼", "補上還沒有截圖的校系，以及新學年度的技優甄審備審提醒。"),
                     ("什麼時候會動", "你在這裡派，或在「年度資料檢查」頁按一鍵更新。"),
                     ("會不會用 AI", "不會，照簡章原文比對，不花 AI 額度。"),
                     ("查到之後", "系名和配分都對得上的直接用；對不準的不給學生看，會列出來請你看。")]},
    "agent-patrol": {"description": "定期到各校公開的招生網頁看有沒有更新，有變就把差異整理給你。", "page": "admin.agent_home", "skills": (PATROL_SKILL, JOINT_SKILL),
                     "rows": [("負責什麼", "檢查系統裡登記的官方來源，有更新就比對差異、擷取成候選。"),
                              ("什麼時候會動", "你在這裡派，或照 Agent 頁設定的間隔自動查。"),
                              ("會不會用 AI", "會。AI 不能用時改走固定流程。"),
                              ("查到之後", "都是候選，你核准後學生才看得到。")]},
    "curriculum-agent": {"description": "到資管科網頁抓各入學年度的課程規劃表，有新版就列成候選。", "page": "admin.curriculum_home",
                         "rows": [("負責什麼", "比對每個入學年度的科目與學分有沒有改。"),
                                  ("什麼時候會動", "你在這裡派，或在「修業科目表」頁按檢查。"),
                                  ("會不會用 AI", "不會，用固定程式讀 PDF，不花 AI 額度。"),
                                  ("查到之後", "存成候選版本，你核准後才換掉現在用的科目表。")]},
    "form-source-agent": {"description": "到學校官網與資管科官網找表單，新的或有更新的抓回來。", "page": None,
                          "rows": [("負責什麼", "更新「表單下載區」的檔案。"),
                                   ("什麼時候會動", "你在這裡派，或科辦在「表單管理」頁按更新。"),
                                   ("會不會用 AI", "不會，不花 AI 額度。"),
                                   ("查到之後", "新表單等科辦核准後才會公開；已核准的表單有新檔就加一版。")]},
}
SHORT_NAMES = {
    "autobiography_draft": "自傳草稿", "autobiography_assistant": "自傳改寫", "assistant_chat": "右下角聊天",
    "record_summary": "實習摘要", "project_analyze": "專題分析", "award_classify": "獎懲分類",
    "graduation_policy": "畢業規定", "internship_resume_bio": "實習履歷", "student_agent": "升學規劃",
    "teacher_summary": "班級摘要", "term_review": "學期檢視", "staff_rules_search": "規定查詢", "security_check": "資安檢查",
}
# 組織圖照「誰在用」分列，再分常用、不常用（12-24 使用者：分類不夠明確）。
# 使用紀錄還太少，常用與否先依工作性質排；要調整直接把代號搬到另一邊
WHO = (
    ("student", "學生", "在自己的頁面按了才會動",
     ("assistant_chat", "autobiography_draft", "autobiography_assistant", "student_agent"),
     ("graduation_policy", "award_classify", "record_summary", "project_analyze", "internship_resume_bio")),
    ("teacher", "導師", "看自己班上的學生", ("assistant_chat", "teacher_summary"), ("term_review",)),
    ("staff", "科辦與科主任", "查規定、看全科", ("staff_rules_search",), ("term_review",)),
    ("admin", "系統管理員", "可以勾起來派去查",
     ("skill-review-agent", "day-two-year-agent", "night-two-year-agent", FORMS),
     ("tech-transfer-agent", "university-transfer-agent", PAGES, "agent-patrol", "curriculum-agent", "form-source-agent", "security_check")),
)
# 這兩項在左邊已經拆成一個一個 Agent，不再重複畫
IN_FIELD = ("admission_agent", "agent_patrol")


def _desk(item):
    from app.services import ai_catalog
    return {"key": item["key"], "label": SHORT_NAMES.get(item["key"], item["name"]), "title": item["name"], "dispatch": False,
            "description": "", "page": "admin.ai_overview", "on": ai_catalog.enabled(item["key"]), "rows": [
                ("在哪裡", item["where"]), ("會讀什麼", item["reads"]), ("結果怎麼存", item["saves"]), ("開關", item["switch"]),
                ("為什麼不能派", "要學生、導師或科辦自己按了才會動；它讀的是個人資料，管理員不能代替他們執行。"
                 if item["key"] != "security_check" else "打開「資安檢查」頁就會執行，不用派。")]}


def team(cards=()):
    """照公司組織圖排：系統管理員在中間，左右各一位主管，各帶兩欄。"""
    from app.services import agent_dispatch, ai_catalog
    base = chart(cards)
    nodes = {slug: {**node, "key": slug, "dispatch": slug in agent_dispatch.AGENTS} for slug, node in base["nodes"].items()}
    for key, info in FIELD_INFO.items():
        nodes[key] = {"key": key, "label": agent_dispatch.AGENTS[key]["label"], "title": agent_dispatch.AGENTS[key]["label"],
                      "dispatch": True, "waiting": 0, "forms_waiting": 0, **info}
    for item in ai_catalog.ITEMS:
        if item["key"] not in IN_FIELD:
            nodes[item["key"]] = _desk(item)
    for key, node in nodes.items():
        node["ai"] = agent_dispatch.AGENTS[key]["ai"] if node["dispatch"] else None
        node["fields"] = agent_dispatch.AGENTS[key]["fields"] if node["dispatch"] else ()
        node["condition"] = agent_dispatch.condition(key) if node["dispatch"] else {}
        node["what"] = agent_dispatch.describe(key, node["condition"]) if node["dispatch"] else ""
    by_group = {code: [item["key"] for item in ai_catalog.ITEMS if item["group"] == code and item["key"] not in IN_FIELD]
                for code, _label in ai_catalog.GROUPS}
    heads = [
        {"code": "field", "label": "外勤主管", "note": "可以派出去查", "columns": [
            {"code": "admission", "label": "招生簡章", "keys": [*(node["slug"] for node in base["channels"]), FORMS, PAGES]},
            {"code": "school", "label": "校務資料", "keys": [key for key in FIELD_INFO if key != PAGES]}]},
        {"code": "desk", "label": "內勤主管", "note": "有人用才會動", "columns": [
            {"code": "student", "label": "學生小助手", "keys": by_group["student"]},
            {"code": "office", "label": "導師與行政", "keys": by_group["teacher"] + by_group["staff"] + by_group["admin"] + by_group["system"]}]},
    ]
    groups = [{"code": code, "label": label, "note": note, "common": common, "rare": rare} for code, label, note, common, rare in WHO]
    return {**base, "heads": heads, "groups": groups, "people": nodes, "shared_keys": list(SHARED),
            "dispatchable": list(agent_dispatch.AGENTS), "count": sum(len(c["keys"]) for h in heads for c in h["columns"])}


# 功能 A-07｜共用程式
def public_rules():
    """唯讀公開頁用：每份技能檔現在用的是哪一版、負責什麼、給 AI 的指示原文。"""
    from datetime import datetime

    from app.services import upkeep_files
    rows = []
    for slug in agent_skills.slugs():
        skill, number = agent_skills.read(slug), upkeep_files.active("skill", slug)
        saved = next((row for row in upkeep_files.history("skill", slug) if row["no"] == number), None)
        try:
            changed_at = datetime.fromisoformat(saved["at"]) if saved else None
        except (KeyError, TypeError, ValueError):
            changed_at = None
        rows.append({"slug": slug, "title": skill["title"], "description": skill.get("description", ""),
                     "search": skill.get("search", ""), "definition": definition(slug), "version": number,
                     "changed_at": changed_at, "note": (saved or {}).get("note", ""),
                     "instructions": upkeep_files.skill_instructions(agent_skills.source(slug))})
    return rows
