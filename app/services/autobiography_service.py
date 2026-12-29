"""AI 自傳小幫手：學生先回答幾題，AI 再用「回答＋已確認的六類資料＋目標校系加權」寫草稿。

防止 AI 亂寫的做法：
1. 把學生資料整理成有編號的事實（F1、F2…），AI 只能引用這些事實和學生的回答。
2. 每一段都要列出用到的事實編號，不存在的編號會被濾掉。
3. 草稿一定要學生自己看過、修改、儲存，才會放進備審 Word。

草稿存在 learning_profile_outputs（output_type="autobiography_ai"），不需要新資料表。

版本紀錄（規格 10.3-4、10.3-5）：AI 產生、學生儲存、導師修改，每一次都**新增一筆**，舊版不動也不能刪。
content_json 記錄 version（第幾版）、editor_id、editor_role（ai／student／teacher）、based_on（從哪一版改的）。
"""

import difflib
import re
from datetime import datetime, timezone

from markupsafe import Markup, escape
from flask import current_app

from app.extensions import db
from app.models import AdmissionProgram, CredentialRecord, LearningCourseRecord, LearningProfileOutput, Portfolio, User
from app.services import autobiography_backup, autobiography_layouts, package_exclusion
from app.services.ai_privacy import known_identities, outbound_payload
from app.services.gap_service import ALL_LABELS
from app.services.gemini_client import AIUnavailable, ai_ready, generate_json
from app.services.journey_service import CATEGORY_LABELS

OUTPUT_TYPE = "autobiography_ai"

# 舊 submitted 可能由草稿直接送出，無法證明學生已確認；需重新確認。
CONFIRMED_PORTFOLIO_STATUSES = ("confirmed",)

# 問題（key, 題目, 提示）。要改題目只要改這裡。
# 2026-11-25 使用者決定改寫法：大哉問（「為什麼想讀資管」）只會換來空話，改成問「具體的一件事」，
# 時間、數字、卡在哪裡這些細節只有學生自己知道。key 不變，舊的回答照樣沿用。
QUESTIONS = [
    ("motivation", "為什麼是這個系？說出對方的一門課、一個實驗室或一個方向，和你為什麼想學它。",
     "這題 AI 不會替你寫，對方的課名也不會幫你編；可以看下面的簡章重點，或到對方系網查課程"),
    ("proud", "五年裡你最拿得出手的一件事：那時在做什麼？哪一塊是你自己做的？有沒有一個數字（人數、分數、次數、花了多久）？",
     "寫一件就好，越具體越好，例如「我寫的借用系統，一學期記了 312 筆」"),
    ("challenge", "哪一次卡關最久？卡在哪裡（哪一步、哪一個錯誤、跟誰意見不合）？最後怎麼解決，或到現在還沒解決？",
     "失敗也可以寫，審查老師最記得的常常是這一段"),
    ("future", "進二技後，第一個想學會的東西是什麼？想用它做出什麼？",
     "和對方的課程連起來會更好，但課名請你自己查、自己寫"),
]

# 依簡章比重引導（導師 2026-11-12）：比重高的項目一定要學生自己寫到，AI 只整理。
# 每個資料類別的提示；題目本身用簡章的項目名稱與比重，沒有比重資料的校系不加題目。
FOCUS_HINTS = {
    "grades": "哪一門課學得最好、你怎麼學的",
    "credential": "為什麼考這張證照、準備過程學到什麼",
    "competition": "哪一個比賽、你負責什麼、結果如何",
    "project": "專題題目、你負責的部分、做出什麼成果（實習與學習檔案也算在這裡）",
    "activity": "參加過的社團或活動、你做了什麼",
    "leadership": "擔任過的幹部、處理過的事情",
    "service": "服務的對象與內容、你的體會",
}
VALUED_LABEL = "這所校系很看重"
VALUED_WEIGHT = 30  # 比重最高的項目，以及比重達到這個百分比的項目，標示「這所校系很看重」
MIN_OWN_CHARS = 10  # 少於這個字數不算「用自己的話寫過」


# 功能 S-53、S-66、S-67、S-69｜共用程式
def guided_questions(program):
    """自傳引導題目：先列簡章評分項目（比重高到低），再列原本的共通題。

    回傳 [{key, text, hint, weight, item, important}]。校系沒有比重資料時只有原本的題目，不自己編比重。
    同一組資料類別只出一題（取比重最高的項目），key 用類別組成，換校系時回答可以沿用。
    """
    focus = {}
    for item in (program.items if program else []):
        keys = sorted(key for key in item.category_keys if key in FOCUS_HINTS)
        if not keys or not item.weight_percent:
            continue
        key = "focus_" + "_".join(keys)
        if key not in focus or item.weight_percent > focus[key]["weight"]:
            focus[key] = {
                "key": key,
                "text": f"簡章評分項目「{item.source_item_name}」占 {item.weight_percent}%："
                        "挑一件相關的事：什麼時候、你自己做了什麼、結果如何（有數字更好）？",
                "hint": "可以寫：" + "；".join(FOCUS_HINTS[k] for k in keys),
                "weight": item.weight_percent,
                "item": item.source_item_name,
                "important": False,
            }
    ordered = sorted(focus.values(), key=lambda question: -question["weight"])  # 穩定排序，同比重維持簡章順序
    for question in ordered:
        question["important"] = question["weight"] == ordered[0]["weight"] or question["weight"] >= VALUED_WEIGHT
    base = [{"key": key, "text": text, "hint": hint, "weight": None, "item": None, "important": False}
            for key, text, hint in QUESTIONS]
    return ordered + base


# 功能 S-53、S-66、S-69｜共用程式
def own_words_problem(program, answers):
    """學生還沒用自己的話寫夠就回傳提示文字（不能產生草稿）；可以產生時回傳 None。"""
    questions = guided_questions(program)

    def written(key):
        return len((answers.get(key) or "").strip()) >= MIN_OWN_CHARS

    missing = [question["item"] for question in questions if question["important"] and not written(question["key"])]
    if missing:
        return (f"{VALUED_LABEL}「{'、'.join(missing)}」，請先用自己的話寫幾句（每題至少 {MIN_OWN_CHARS} 個字；"
                "還沒有相關經驗，也可以寫你打算怎麼準備）。AI 只幫你整理文字，不會替你寫。")
    if not any(written(question["key"]) for question in questions):
        return f"請先用自己的話寫幾句（至少回答一題、{MIN_OWN_CHARS} 個字以上）。AI 只幫你整理文字，不會替你寫。"
    return None


PARAGRAPH_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "paragraphs": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING"},
                    "text": {"type": "STRING"},
                    "sources": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["title", "text", "sources"],
            },
        },
    },
    "required": ["paragraphs"],
}


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-19、S-53、S-57、S-59、S-60、S-63、S-64、S-65、S-66、S-67、S-68、S-69｜共用程式
# 功能 T-19｜共用程式
def build_facts(student, program):
    """把學生已確認的資料整理成編號事實，並附上目標校系的評分項目與加權。

    只收學生確認過的資料：成績與證照要 confirmation_status 是 confirmed，經歷要學生按過「確認」。
    學生標成「不放進備審」的資料不收；這個校系簡章規定必備的類別除外。
    """
    required = package_exclusion.required_keys(program)
    lines = []
    for course in package_exclusion.keep_courses(
            LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed")
            .order_by(LearningCourseRecord.id), required):
        # 12-24 回報：不及格的課被寫進自傳 → 低於 60 分、或註記不及格的課不給 AI，也不當自傳材料
        if course.acquisition_status == "not_passed":
            continue
        score = f"{course.score} 分" if course.score is not None else (course.status_mark or "")
        lines.append({
            "text": f"成績：{course.course_name}（{course.year_for_placement or '?'} 年級，{score}）",
            "evidence_id": f"course:{course.id}",
            "evidence_type": "course",
        })
    for credential in package_exclusion.keep_credentials(
            CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed")
            .order_by(CredentialRecord.id), required):
        lines.append({
            "text": f"證照：{credential.credential_name}" + (f"（{credential.level}）" if credential.level else "")
                    + "".join(f"；{name}：{value}" for name, value in (
                        ("準備時最難的地方", credential.challenge), ("學到", credential.learned)) if value),
            "evidence_id": f"credential:{credential.id}",
            "evidence_type": "credential",
        })
    for record in package_exclusion.keep_portfolios(
            Portfolio.active().filter_by(student_id=student.id)
            .filter(Portfolio.status.in_(CONFIRMED_PORTFOLIO_STATUSES)).order_by(Portfolio.id), required):
        label = CATEGORY_LABELS.get(record.category)
        if label:
            source = "" if record.source == "student" else f"（來源：{record.source_label}）"
            details = "；".join(f"{name}：{value}" for name, value in (
                ("我負責", record.role), ("成果", record.achievement), ("學到", record.learned), ("領域", record.domain_tags))
                if value)
            lines.append({
                "text": f"{label}：{record.title}" + (f"—{record.description}" if record.description else "")
                        + (f"（{details}）" if details else "") + source,
                "evidence_id": f"portfolio:{record.id}",
                "evidence_type": "portfolio",
            })
    items = [{"id": f"F{index}", **item} for index, item in enumerate(lines, start=1)]
    weights = [{
        "name": item.source_item_name,
        "weight": item.weight_percent,
        "categories": "、".join(ALL_LABELS.get(key, key) for key in item.category_keys),
    } for item in sorted(program.items, key=lambda i: -i.weight_percent)]
    return {"items": items, "weights": weights}


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-66、S-67｜共用程式
def strength_inventory(student, program=None):
    """按現有類別盤點已確認資料；數量並非能力評分。有指定校系時，不列學生選擇不放進備審的資料。"""
    required = package_exclusion.required_keys(program) if program else None
    groups = {}
    def add(label, name, evidence_id):
        groups.setdefault(label, []).append({"name": name, "evidence_id": evidence_id})
    courses = LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    credentials = CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    records = Portfolio.active().filter_by(student_id=student.id, status="confirmed").all()
    if required is not None:
        courses = package_exclusion.keep_courses(courses, required)
        credentials = package_exclusion.keep_credentials(credentials, required)
        records = package_exclusion.keep_portfolios(records, required)
    for item in courses:
        add("已確認課程", item.course_name, f"course:{item.id}")
    for item in credentials:
        add("證照：" + (item.category or "未分類"), credential_label(item), f"credential:{item.id}")
    for item in records:
        if item.category in CATEGORY_LABELS:
            add(CATEGORY_LABELS[item.category], item.title, f"portfolio:{item.id}")
    return [{"label": label, "count": len(items), "evidence": items} for label, items in groups.items()]

# 備審目錄不列的共同課程（不是專業能力的證明）：勞作教育、體育、班會等
GENERAL_COURSE_WORDS = ("勞作", "體育", "班會", "週會", "周會", "團體活動", "全民國防", "軍訓", "健康與護理", "生涯規劃")
TOP_COURSES = 5


# 功能 S-57、S-61、S-66、S-67｜共用程式
def credential_label(credential):
    """證照名稱加上級別（同名證照才分得出來），名稱已含級別就不重複。"""
    name = credential.credential_name
    level = (credential.level or "").strip()
    return f"{name}（{level}）" if level and level not in name else name


def _course_summary(courses):
    """成績不逐門列出（11-04 實測：85 門課全列，連勞作教育、體育都在）：
    一行總覽＋分數最高的幾門專業科目。"""
    if not courses:
        return []
    scored = [c for c in courses if c.score is not None]
    summary = f"歷年成績單：已確認 {len(courses)} 門課"
    if scored:
        summary += f"，平均 {round(sum(c.score for c in scored) / len(scored), 1)} 分"
    items = [{"name": summary, "evidence_id": "course:all"}]
    professional = [c for c in scored if not any(word in c.course_name for word in GENERAL_COURSE_WORDS)]
    seen = set()
    for course in sorted(professional, key=lambda c: c.score, reverse=True):
        if course.course_name in seen:
            continue
        seen.add(course.course_name)
        items.append({"name": f"表現較好的科目：{course.course_name} {course.score:g} 分", "evidence_id": f"course:{course.id}"})
        if len(seen) >= TOP_COURSES:
            break
    return items


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-57｜共用程式
def custom_contents(student, program):
    """依加權列出已確認的具體佐證；保留資料來源供學生核對。"""
    from app.services.gap_service import chapter_order

    courses = LearningCourseRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    credentials = CredentialRecord.query.filter_by(student_id=student.id, confirmation_status="confirmed").all()
    records = Portfolio.active().filter_by(student_id=student.id, status="confirmed").all()
    required = package_exclusion.required_keys(program)
    courses = package_exclusion.keep_courses(courses, required)
    credentials = package_exclusion.keep_credentials(credentials, required)
    records = package_exclusion.keep_portfolios(records, required)
    chapters = chapter_order(program)
    for chapter in chapters:
        evidence = []
        if "grades" in chapter["keys"]:
            evidence.extend(_course_summary(courses))
        if "credential" in chapter["keys"]:
            evidence.extend({"name": credential_label(c), "evidence_id": f"credential:{c.id}"} for c in credentials)
        for record in records:
            if set(chapter["keys"]) & package_exclusion.chapter_keys(record):
                evidence.append({"name": record.title, "evidence_id": f"portfolio:{record.id}"})
        chapter["evidence"] = evidence
    return chapters

# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-57、S-59｜共用程式
def build_evidence_package(student, program):
    """為指定校系整理學生已確認、可追溯來源的最小證據包。"""
    facts = build_facts(student, program)
    return {"version": 1, "program_id": program.id, "items": facts["items"]}


def _prompt(student, program, facts, answers, questions=None):
    """2026-11-25 改寫法（使用者決定）：
    - 具體細節（時間、數字、卡在哪）只能來自學生回答；材料不夠就留【請補：…】空格，不准用空話補滿。
    - 不規定開頭公式：從學生回答裡最具體的一件事開始；段落長短跟著材料走；學生原句盡量保留。
    - 「為什麼是這個系」只能用學生自己寫的；不准編對方的課名、實驗室、老師或特色。
    - 套話詞表（autobiography_style.CLICHES）也寫進規則，生成後自傳頁另外用同一份詞表標黃底。"""
    from app.services.autobiography_style import CLICHES

    known = known_identities()
    questions = questions or guided_questions(program)
    fact_lines = "\n".join(f"{fact['id']}. {outbound_payload(fact['text'], known)}"
                           for fact in facts["items"]) or "（沒有資料）"
    weight_lines = "\n".join(f"- {w['name']}：{w['weight']}%（{w['categories']}）" for w in facts["weights"])
    requirements = "\n".join(
        f"- {item.source_item_name}：{item.requirement.strip()}"
        for item in program.items if (getattr(item, "requirement", None) or "").strip()
    ) or "（此校系尚未收錄具體繳交要求，沿用一般草稿格式。）"
    budgets = paragraph_budgets(program, questions)
    outline = "→".join(f"{title}（約{budgets.get(title, 200)}字內）" for title in outline_titles(program, questions))
    answer_lines = "\n".join(f"- {question['text']}\n  回答：{outbound_payload(answers.get(question['key']) or '（未回答）', known)}"
                             for question in questions)
    cliches = "、".join(CLICHES)
    return f"""你是五專資管科學生的自傳編輯。請把學生自己的回答，整理成申請「{program.school_name} {program.department_name}」的自傳草稿。
你的工作是「整理」，不是「代寫」：讀的人要看得出這是這位學生本人，而不是範本。

規則：
1. 繁體中文、第一人稱。學生回答裡寫得好的句子直接用原句（只修錯字、標點和前後順序），保留他自己的說法和口氣。
2. 只能使用下面的「學生資料」和「學生回答」，不得編造任何獎項、分數、證照、職位、經歷、感受或心得。
3. 具體細節（什麼時候、多少人、幾分、花了多久、卡在哪一步、跟誰）只能來自學生回答。學生沒寫的細節，不要用空泛的話帶過，
   直接在那個位置留一個空格：【請補：針對這裡缺的細節問一個具體問題】，例如【請補：是哪一次比賽？你負責哪一部分？】。
   學生完全沒回答的題目，那一段的 text 只寫一個空格【請補：題目內容】，sources 給空陣列。
4. 第一段從學生回答裡「最具體的一件事」開始寫，不要從自我介紹、「我從小就…」或大道理開始。
5. 段落長短跟著材料走：材料多就寫長、材料少就寫短。不要每段都一樣的句數，也不要每段最後都用一句心得或總結收尾。
6. 「為什麼是這個系」只能用學生自己寫的內容。學生沒寫到的對方課名、實驗室、老師或科系特色，一律不准寫出來；
   需要的話留【請補：你想修對方的哪一門課？為什麼？】。
7. 不要用這些套話：{cliches}；也不要用「不僅…更…」句型。
8. 依校系加權，把加權高的項目相關經驗寫得比較完整（前提是學生有寫；沒寫就留空格，不要擴寫）。
9. 段落（目錄）照這個大綱的順序，段落數量與順序不要增減：{outline}。括號裡的名稱只是這段的主題。
   每段的 title 用這段裡的一個具體名詞或學生原句的片段（8 到 16 字），不要寫成口號，也不要用「從某某，走進某某」這種句型。
   長度依簡章規定；沒有規定時以約 1500～2500 字為上限，資料不足時寧可很短、多留空格，不得為湊字數編造。
10. 每段的 sources 列出這段用到的學生資料編號（例如 F2）；只用到學生回答就給空陣列。
11. 依下列目標校系的繳交要求取捨自傳與讀書計畫內容。涉及專題、競賽或共同成果時，若校系要求交代個人分工而學生沒填，請用【請補：你負責哪一部分？】提醒。指定表單、成績單與簽名須另附，不要把它們當成自傳段落生成。不要把任何未知的格式或限制寫成校方規定。

學生資料（只能引用這些）：
{fact_lines}

目標校系的評分項目與加權：
{weight_lines}

目標校系已收錄的繳交要求：
{requirements}

學生回答：
{answer_lines}
"""


# 12-24 回報 F-462：AI 把「66 分，未列入成績亮點」寫進初稿。低分的課乾脆不給它看，它就不會去解釋為什麼沒寫
MENTION_SCORE = 75
_COURSE_SCORE = re.compile(r"^成績：.*，(\d+(?:\.\d+)?) 分）$")


# 功能 S-66、S-67｜共用程式
def _worth_mentioning(fact):
    """一鍵初稿的提示詞要不要列這筆資料；學生自己的素材清單不受影響。"""
    score = _COURSE_SCORE.match(fact["text"])
    return not score or float(score.group(1)) >= MENTION_SCORE


def _auto_prompt(student, program, facts, answers, questions=None):
    """AI 一鍵寫初稿（使用者 2026-12-02 決定）：學生不用先回答題目，AI 用已確認的資料寫成完整段落。

    和 _prompt 的差別：可以把資料寫成通順的句子；但資料裡沒有的數字、分工、過程、心得、對方課名一樣不准編，
    缺的地方留【請補：…】讓學生自己補。學生以前寫過的回答有就一起用。
    """
    from app.services.autobiography_style import CLICHES

    known = known_identities()
    questions = questions or guided_questions(program)
    fact_lines = "\n".join(f"{fact['id']}. {outbound_payload(fact['text'], known)}"
                           for fact in facts["items"] if _worth_mentioning(fact)) or "（沒有資料）"
    weight_lines = "\n".join(f"- {w['name']}：{w['weight']}%（{w['categories']}）" for w in facts["weights"])
    requirements = "\n".join(
        f"- {item.source_item_name}：{item.requirement.strip()}"
        for item in program.items if (getattr(item, "requirement", None) or "").strip()
    ) or "（此校系尚未收錄具體繳交要求，沿用一般草稿格式。）"
    budgets = paragraph_budgets(program, questions)
    outline = "→".join(f"{title}（約{budgets.get(title, 200)}字內）" for title in outline_titles(program, questions))
    answered = [question for question in questions if (answers.get(question["key"]) or "").strip()]
    answer_lines = "\n".join(f"- {question['text']}\n  回答：{outbound_payload(answers[question['key']], known)}"
                             for question in answered) or "（學生還沒寫過任何回答）"
    cliches = "、".join(CLICHES)
    return f"""你是五專資管科學生的自傳編輯。學生還沒動筆，請用下面「學生已確認的資料」替他寫一份申請「{program.school_name} {program.department_name}」的自傳初稿，讓他有東西可以改。

規則：
1. 繁體中文（臺灣用語）、第一人稱，口氣像五專生自己寫的，樸實、不誇大。
2. 只能使用下面的「學生資料」和「學生回答」。不得編造任何獎項、分數、名次、證照、職位、經歷。
3. 可以把資料寫成完整通順的句子（做過什麼、拿到什麼、資料上寫的名稱與成績）。
   但資料裡沒有的細節（多少人、花多久、你負責哪一部分、卡在哪一步、當時的感受與心得）一律不准自己補，
   在那個位置留一個空格：【請補：針對這裡缺的細節問一個具體問題】。每段最多留 2 個空格。
4. 某一段完全沒有相關資料時，那一段的 text 只寫一個空格【請補：這段要寫什麼】，sources 給空陣列，不要用空話湊字。
5. 「學習動機」：學生沒寫過就只寫一句想就讀這個校系，再留【請補：為什麼是這個系？說出對方的一門課或一個方向】。
   對方的課名、實驗室、老師或科系特色一律不准編。
6. 「未來規劃」：學生沒寫過就留【請補：進二技後第一個想學會的東西是什麼？】，不要替他訂計畫。
7. 不要用這些套話：{cliches}；也不要用「不僅…更…」句型，不要每段最後都用一句心得收尾。
8. 依校系加權，把加權高的項目相關資料寫得比較完整。
   成績不要一科一科列分數：最多挑 3 門分數最高、和資管最相關的課寫出課名與分數，其他課不要列。
   不要說明哪些資料沒有寫進來、為什麼沒寫（例如「未列入成績亮點」），這是編輯的判斷，不是自傳內容。
   不要寫「學會快速判斷問題」「沒有放棄」「重新檢視自己」這類資料裡看不到的心情與體會，這種地方留【請補】。
   【請補】裡的問題用「你」稱呼學生，不要用「您」。
9. 段落照這個大綱的順序，數量與順序不要增減：{outline}。每段的 title 直接用大綱裡的名稱（不含括號）。
10. 每段的 sources 列出這段用到的學生資料編號（例如 F2）；沒用到資料就給空陣列。
11. 指定表單、成績單與簽名須另附，不要把它們當成自傳段落；不要把任何未知的格式或限制寫成校方規定。

學生資料（只能引用這些）：
{fact_lines}

目標校系的評分項目與加權：
{weight_lines}

目標校系已收錄的繳交要求：
{requirements}

學生以前寫過的回答（有就優先用他的原句）：
{answer_lines}
"""


MAX_FOCUS_SECTIONS = 4  # 自傳大綱最多放幾個「依簡章項目」的段落


# 功能 S-53、S-66、S-69｜共用程式
def outline_titles(program, questions=None):
    """自傳大綱（目錄）：學習動機 → 依簡章比重由高到低的項目 → 困難與成長 → 未來規劃。

    沒有比重資料的校系沒有項目段落，改用「學習歷程與具體經驗」。標題用簡章的項目名稱，所以換校系目錄就會跟著變。
    """
    questions = questions if questions is not None else guided_questions(program)
    focus = [q["item"][:30] for q in questions if q.get("weight")][:MAX_FOCUS_SECTIONS]
    middle = [*focus, "學習歷程與具體經驗"]
    return ["學習動機", *middle, "困難與成長", "未來規劃"]


TOTAL_CHAR_BUDGET = 2200  # 一所校系自傳加讀書計畫的總字數目標（評審不會有耐心看萬字）
_FIXED_BUDGET = {"學習動機": 250, "學習歷程與具體經驗": 250, "困難與成長": 200, "未來規劃": 300}


# 功能 S-53、S-66、S-67、S-69｜共用程式
def paragraph_budgets(program, questions=None):
    """每一段的字數上限：固定段落給固定字數，剩下的依簡章比重分給各項目（每項 150～450 字），總量約 2200 字。"""
    questions = questions if questions is not None else guided_questions(program)
    focus = [q for q in questions if q.get("weight")][:MAX_FOCUS_SECTIONS]
    left = max(TOTAL_CHAR_BUDGET - sum(_FIXED_BUDGET.values()), 150 * len(focus))
    total_weight = sum(q["weight"] for q in focus) or 1
    budgets = dict(_FIXED_BUDGET)
    for q in focus:
        budgets[q["item"][:30]] = max(150, min(450, round(left * q["weight"] / total_weight / 10) * 10))
    return budgets


def _demo_paragraphs(facts, answers, questions=()):
    """沒有接上 AI 時的示範草稿：只把學生的回答和資料排好，明白標示不是 AI 寫的。

    段落順序跟著校系的簡章比重（outline_titles）：比重高的項目排在前面，各自放學生對那一題的回答。
    """
    experience = [f for f in facts["items"] if f["text"].split("：", 1)[0] in ("競賽", "活動", "幹部經歷")][:3]
    titles = "、".join(f["text"].split("：", 1)[1].split("—")[0] for f in experience)
    proud = answers.get("proud") or "【請補：五年裡你最拿得出手的一件事？哪一塊是你自己做的？】"
    focus = [q for q in questions if q.get("weight")][:MAX_FOCUS_SECTIONS]
    middle = [{"title": q["item"][:30], "text": answers.get(q["key"]) or f"【請補：你在「{q['item']}」有哪一件相關的事？】",
               "sources": []} for q in focus]
    if not focus or answers.get("proud"):  # 學生回答了「最有成就感的事」就保留成一段，不因為有簡章項目而消失
        middle.append({"title": "學習歷程與具體經驗", "text": proud + (f"另外，我也參與了{titles}。" if titles else ""),
                       "sources": [f["id"] for f in experience]})
    return [
        {"title": "學習動機", "text": answers.get("motivation") or "【請補：為什麼是這個系？說出對方的一門課或一個方向】", "sources": []},
        *middle,
        {"title": "困難與成長", "text": answers.get("challenge") or "【請補：哪一次卡關最久？卡在哪裡？怎麼解決？】", "sources": []},
        {"title": "未來規劃", "text": answers.get("future") or "【請補：進二技後第一個想學會的東西是什麼？】", "sources": []},
    ]


# ---------- 第一次進自傳頁的三種開始方式（融合 5 第 0 項，使用者 2026-11-26 決定）----------
# 不再先填五題申論題：一進來就是完整 A4。三種方式最後都是同一份草稿、同一個 A4 編輯器、同樣存版本。

START_MODES = ("sample", "blank", "paste")
START_HINTS = {
    "學習動機": "寫一件讓你選資管的事",
    "學習歷程與具體經驗": "寫一件你做過、拿得出手的事：你負責哪一塊、結果如何",
    "困難與成長": "寫一次卡關：卡在哪裡、你怎麼解決",
    "未來規劃": "寫進二技後第一個想學會的東西，和你打算怎麼學",
}
PASTE_LIMIT = 8000  # 貼上的字數上限（一份自傳加讀書計畫約 2200 字，留足空間）
# 貼上的文字裡常見的小標題寫法 → 對應到自傳的章名
_HEADING_ALIASES = (
    (("動機", "為什麼"), "學習動機"),
    (("困難", "成長", "挫折", "挑戰"), "困難與成長"),
    (("未來", "規劃", "讀書計畫", "入學後", "計畫"), "未來規劃"),
    (("歷程", "經驗", "經歷", "成果", "專題", "實作"), "學習歷程與具體經驗"),
)


def _start_hint(title):
    if title in START_HINTS:
        return START_HINTS[title]
    return f"寫一件和「{title}」有關、你自己做過的事"


# 提示詞裡的說明文字：AI 有時整句照抄進初稿（12-24 回報：【請補：針對這裡缺的細節問一個具體問題】）
_PROMPT_LEAK = re.compile(r"【請補[:：]\s*(?:針對[^】]*問一個具體問題|題目內容|這段要寫什麼|…|\.{3})[^】]*】")


# AI 把挑資料的判斷寫成句子，例如「經濟學 66 分，未列入成績亮點。」整句拿掉
_EDITOR_NOTE = re.compile(r"[^。！？\n【】]*(?:未|不|沒有|沒)(?:列入|納入|列為)[^。！？\n【】]*(?:亮點|重點|自傳|初稿)[^。！？\n【】]*[。！？]?")


# 功能 S-66、S-67｜共用程式
def _without_editor_notes(text, title):
    """拿掉 AI 的編輯說明；整段只剩那一句時，留這一章的問題給學生補。"""
    return _EDITOR_NOTE.sub("", text).strip() or f"【請補：{_start_hint(title)}】"


# 功能 S-66、S-67｜共用程式
def _real_questions(text, title):
    """把照抄的說明文字換成這一章真正的問題；同一段只留一個，不重複問。"""
    question = f"【請補：{_start_hint(title)}】"
    found = []

    def swap(_match):
        found.append(1)
        return question if len(found) == 1 else ""
    return _PROMPT_LEAK.sub(swap, text)


# 功能 S-66｜共用程式
def blank_paragraphs(program):
    """自己寫：只有章名和每章一行淡灰提示，紙上是空的。"""
    return [{"title": title, "text": "", "hint": _start_hint(title), "sources": []} for title in outline_titles(program)]


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果
# 功能 S-66、S-67｜共用程式
def sample_paragraphs(student, program):
    """看範例直接改：用學生自己已確認的資料排出每章都有內容的草稿，沒有資料的地方留【請補：…】。

    只用 build_facts 的已確認資料和學生以前寫過的回答（carried_answers），不呼叫 AI，不會編造經歷。
    """
    facts = build_facts(student, program)
    answers = carried_answers(student)
    questions = guided_questions(program)
    label_keys = {label: key for key, label in CATEGORY_LABELS.items()}
    label_keys.update({"成績": "grades", "證照": "credential"})

    def kind(fact):
        return label_keys.get(fact["text"].split("：", 1)[0])

    def short(fact):
        return fact["text"].split("：", 1)[-1].split("—")[0].split("（")[0].strip()

    def listing(found):
        return "、".join(short(fact) for fact in found)

    paragraphs = _demo_paragraphs(facts, answers, questions)
    focus = {q["item"][:30]: q["key"].removeprefix("focus_").split("_") for q in questions if q.get("weight")}
    used = set()
    for paragraph in paragraphs:
        title = paragraph["title"]
        paragraph["hint"] = _start_hint(title)
        if not paragraph["text"].startswith("【請補"):
            continue   # 學生以前自己寫過的回答，原樣放上去
        if title in focus:
            found = [f for f in facts["items"] if kind(f) in focus[title]][:3]
            if found:
                used.update(f["id"] for f in found)
                paragraph["text"] = (f"和「{title}」有關，我已確認的資料有：{listing(found)}。"
                                     f"【請補：挑其中一件，寫你負責什麼、結果如何】")
                paragraph["sources"] = [f["id"] for f in found]
        elif title == "學習動機":
            paragraph["text"] = (f"我想就讀{program.school_name}{program.department_name}。"
                                 "【請補：為什麼是這個系？說出對方的一門課或一個方向】")
    if not any(p["title"] == "學習歷程與具體經驗" for p in paragraphs):
        rest = [f for f in facts["items"] if f["id"] not in used and kind(f) != "grades"][:3]
        if rest:
            paragraphs.insert(len(paragraphs) - 2, {
                "title": "學習歷程與具體經驗", "hint": _start_hint("學習歷程與具體經驗"), "sources": [f["id"] for f in rest],
                "text": f"五年裡我參與過{listing(rest)}。【請補：挑一件最拿得出手的，寫哪一塊是你自己做的】"})
    return paragraphs


def _clean_heading(line):
    text = line.strip().strip("#*【】[]「」 ").strip()
    for prefix in ("一、", "二、", "三、", "四、", "五、", "六、", "七、", "八、"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.lstrip("0123456789０１２３４５６７８９.．、)） ").rstrip("：:").strip()
    return text


def _heading_title(line, titles):
    """判斷這一行是不是小標題；是的話回傳對應的章名（對不到既有章名就用它自己的字），不是回傳 None。"""
    text = _clean_heading(line)
    if not text or len(text) > 20 or text[-1] in "。！？.!?，,；;":
        return None
    for title in titles:
        if title in text or text in title:
            return title
    for words, title in _HEADING_ALIASES:
        if any(word in text for word in words):
            return title
    return None


# 功能 S-66｜共用程式
def split_pasted(text, program):
    """貼上別處寫好的：依小標題把段落分到各章；分不出來就全部放「自傳」一章（讀書計畫章留空給學生補）。"""
    text = (text or "").replace("\r\n", "\n").strip()[:PASTE_LIMIT]
    titles = outline_titles(program)
    sections, current = [], None
    for line in text.split("\n"):
        heading = _heading_title(line, titles) if line.strip() else None
        if heading:
            current = {"title": heading, "lines": []}
            sections.append(current)
            continue
        if current is None:
            current = {"title": None, "lines": []}
            sections.append(current)
        current["lines"].append(line.strip())
    merged = {}
    for section in sections:
        body = "\n".join(part for part in section["lines"] if part).strip()
        if not body:
            continue
        title = section["title"] or "自傳"
        merged[title] = (merged[title] + "\n" + body) if title in merged else body
    if not merged:
        return []
    if list(merged) == ["自傳"]:
        return [{"title": "自傳", "text": merged["自傳"], "sources": [], "hint": ""},
                {"title": "未來規劃", "text": "", "sources": [], "hint": _start_hint("未來規劃")}]
    return [{"title": title, "text": body, "sources": [], "hint": ""} for title, body in merged.items()]


# 讀寫的資料表：招生規則版本、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、使用者帳號
# 功能 S-66｜共用程式
def start_draft(student, program, mode, pasted="", layout=None):
    """依開始方式建立新的一版草稿並回傳；舊版不動（換方式＝另存新版）。貼上的內容是空的時丟 EmptyDraft。"""
    if mode not in START_MODES:
        raise ValueError(mode)
    facts = build_facts(student, program)
    if mode == "sample":
        paragraphs = sample_paragraphs(student, program)
    elif mode == "blank":
        paragraphs = blank_paragraphs(program)
    else:
        paragraphs = split_pasted(pasted, program)
        if not paragraphs:
            raise ValueError("請先貼上你寫好的自傳。")
    previous = latest_draft(student, program)
    content = {
        "program_id": program.id,
        "autobiography_layout": layout or autobiography_layouts.selected(previous),
        "answers": carried_answers(student) if mode == "sample" else {},
        "kept_paragraphs": _kept_paragraphs(previous),
        "paragraphs": paragraphs,
        "facts": facts["items"],
        "provider": {"sample": "sample", "blank": "manual", "paste": "pasted"}[mode],
        "start_mode": mode,
        "edited": mode != "sample",
        "version": _next_version(student.id, program.id),
        "editor_id": student.id,
        "editor_role": "student",
        "based_on": previous.id if previous else None,
    }
    autobiography_backup.mark_pending(content)
    output = LearningProfileOutput(
        student_id=student.id, output_type=OUTPUT_TYPE, content_json=content,
        source_snapshot_json={"program_id": program.id, "fact_count": len(facts["items"]),
                              "evidence_package": {"version": 1, "program_id": program.id, "items": facts["items"]},
                              "generated_at": datetime.now(timezone.utc).isoformat(), "start_mode": mode},
    )
    db.session.add(output)
    db.session.commit()
    autobiography_backup.schedule_after_save(current_app._get_current_object(), output)
    return output


# 讀寫的資料表：招生規則版本、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、使用者帳號
# 功能 S-66｜共用程式
def copy_to_program(student, source, program):
    """把一份自傳複製成另一所校系的第一版（融合 5 第 10 項）。證據清單用那所的已確認資料重算，舊版不動。"""
    facts = build_facts(student, program)
    paragraphs = [{key: value for key, value in p.items() if key in ("title", "text", "images", "format", "image_positions")}
                  for p in (source.content_json or {}).get("paragraphs", [])]
    for paragraph in paragraphs:
        paragraph["sources"] = []
        link_sources(paragraph, facts["items"])
    content = {
        "program_id": program.id, "answers": dict((source.content_json or {}).get("answers", {})),
        "kept_paragraphs": [], "paragraphs": paragraphs, "facts": facts["items"],
        "provider": "copied", "start_mode": "copy", "edited": True,
        "copied_from": {"output_id": source.id, "program_id": (source.content_json or {}).get("program_id")},
        "version": _next_version(student.id, program.id),
        "editor_id": student.id, "editor_role": "student", "based_on": None,
    }
    autobiography_backup.mark_pending(content)
    output = LearningProfileOutput(
        student_id=student.id, output_type=OUTPUT_TYPE, content_json=content,
        source_snapshot_json={"program_id": program.id, "fact_count": len(facts["items"]),
                              "evidence_package": {"version": 1, "program_id": program.id, "items": facts["items"]},
                              "generated_at": datetime.now(timezone.utc).isoformat(), "copied_from": source.id},
    )
    db.session.add(output)
    db.session.commit()
    autobiography_backup.schedule_after_save(current_app._get_current_object(), output)
    return output


# 功能 S-57、S-63、S-64、S-65、S-66、S-67、S-68｜共用程式
def new_facts_since(draft, current_facts):
    """草稿產生後新增的已確認資料（比對草稿存的資料清單）；用來提示「資料已更新，可重新產生」。"""
    old = {(f.get("text") or "") for f in ((draft.content_json or {}).get("facts") or [])}
    return [fact_label(f["text"]) for f in current_facts.get("items", []) if f.get("text") and f["text"] not in old]


# 讀寫的資料表：招生規則版本、證照成果、課程與成績紀錄、學習歷程產出、學習歷程成果、學生基本資料、系統設定、使用者帳號
# 功能 S-53、S-66、S-69｜共用程式
def generate_draft(student, program, answers, generate=None, api_key=None, auto=False):
    """產生並儲存草稿。generate 是呼叫 AI 的函式（測試時可以換成假的）。

    auto=True 是「AI 一鍵寫初稿」（12-02）：學生不用先回答，AI 用已確認的資料寫；沒接上 AI 時改用已確認資料直接排好。

    api_key：學生自己的 Gemini 金鑰，只在這次呼叫用，**不會**寫進資料庫或任何紀錄。
    """
    # 12-22：每做到一步就記一筆，畫面照這些紀錄顯示進度（沒有人在看進度時這幾行什麼都不做）
    from app.services import generation_progress as progress
    progress.stage("facts")
    facts = build_facts(student, program)
    evidence_package = {"version": 1, "program_id": program.id, "items": facts["items"]}
    previous = latest_draft(student, program)
    known = {fact["id"] for fact in facts["items"]}
    questions = guided_questions(program)
    progress.detail("facts", f"{len(facts['items'])} 筆")
    progress.outline(outline_titles(program, questions))
    answers = {question["key"]: (answers.get(question["key"]) or "").strip()[:1000] for question in questions}
    from app.services import ai_catalog
    ai_off = generate is None and not ai_catalog.enabled("autobiography_draft")
    if ai_off:
        # G9：管理員關閉這項 AI：一律用範本段落（學生自己改寫），不管有沒有自己的金鑰
        api_key = None
    use_ollama = not api_key and not ai_off and ollama_ready()
    # 11-27 走查：沒有 Gemini、也沒設自傳專用的 Ollama 時，改照「AI 設定」（OpenAI 相容、Anthropic、本機 Ollama 等）
    # 11-30 整合：組員 1c8de20e 改這個檔時把這段蓋回舊版，補回來（公開站自傳草稿靠這段才會用 AI）
    from app.services import ai_gateway
    use_gateway = generate is None and not ai_off and not api_key and not ai_ready() and not use_ollama and ai_gateway.ready()
    gateway_provider = None
    if generate is None and (ai_off or (not api_key and not ai_ready() and not use_ollama and not use_gateway)):
        if auto:  # 一鍵初稿沒有 AI 可用：不出錯，改用已確認資料直接排一份（和「看範例直接改」相同）
            paragraphs, provider = sample_paragraphs(student, program), "sample"
        else:
            paragraphs, provider = _demo_paragraphs(facts, answers, questions), "demo"
    else:
        from app.services import assistant_guard
        progress.stage("prompt")
        if not assistant_guard.writing_is_safe(*answers.values(), *(fact["text"] for fact in facts["items"])):
            raise AIUnavailable(assistant_guard.WRITING_MESSAGE)
        prompt = (_auto_prompt if auto else _prompt)(student, program, facts, answers, questions)
        progress.detail("prompt", f"題目 {len(prompt)} 字")
        progress.stage("writing", streaming=use_ollama and generate is None)
        if generate:
            result = generate(prompt, PARAGRAPH_SCHEMA)
        elif use_ollama:
            from app.services import ollama_client
            if progress.active():  # 有人在看進度：請本機 AI 邊寫邊送，每寫完一段就記一筆
                result = ollama_client.generate_json_stream(prompt, PARAGRAPH_SCHEMA,
                                                            on_paragraph=progress.paragraph, on_chars=progress.chars)
            else:
                result = ollama_client.generate_json(prompt, PARAGRAPH_SCHEMA)
        elif use_gateway:
            from app.services.ai_privacy import known_identities
            result, gateway_provider = ai_gateway.generate_json(prompt, PARAGRAPH_SCHEMA, known=known_identities())
        else:
            result = generate_json(prompt, PARAGRAPH_SCHEMA, api_key=api_key)
        paragraphs = [{
            "title": str(p.get("title", "")).strip()[:30],
            "text": str(p.get("text", "")).strip(),
            "sources": [s for s in p.get("sources", []) if s in known],
        } for p in result.get("paragraphs", []) if str(p.get("text", "")).strip()]
        for item in paragraphs:
            item["text"] = _without_editor_notes(_real_questions(item["text"], item["title"]), item["title"])
        if not paragraphs:
            raise AIUnavailable("AI 沒有產生內容，請再試一次。")
        if not progress.paragraph_count():  # 不是邊寫邊送的 AI：整份一起到，這時才一次記下每一段
            for item in paragraphs:
                progress.paragraph(item["title"], len(item["text"]))
        provider = gateway_provider or ("ollama" if use_ollama and generate is None else "gemini")
    progress.stage("saving")
    progress.detail("saving", f"{len(paragraphs)} 段")
    content = {
        "program_id": program.id,
        "autobiography_layout": autobiography_layouts.selected(previous),
        "answers": answers,
        # 重新產生草稿時，上一版學生（或導師）自己改過的段落不能被 AI 蓋掉不見：留在這裡，頁面上可拖回去用
        "kept_paragraphs": _kept_paragraphs(previous),
        "paragraphs": paragraphs,
        "facts": facts["items"],
        "provider": provider,
        "edited": False,
        "version": _next_version(student.id, program.id),
        "editor_id": student.id,
        "editor_role": "ai",
        **({"start_mode": "auto"} if auto else {}),  # 自傳頁與導師頁靠這個標示「AI 一鍵初稿」
        "based_on": previous.id if previous else None,
    }
    autobiography_backup.mark_pending(content)
    output = LearningProfileOutput(
        student_id=student.id,
        output_type=OUTPUT_TYPE,
        content_json=content,
        source_snapshot_json={"program_id": program.id, "fact_count": len(facts["items"]),
                              "evidence_package": evidence_package,
                              "generated_at": datetime.now(timezone.utc).isoformat()},
    )
    db.session.add(output)
    db.session.commit()
    autobiography_backup.schedule_after_save(current_app._get_current_object(), output)
    return output


def _kept_paragraphs(previous):
    """上一版若是人改過的，把有內容的段落留下（AI 重寫後學生自己打的字還在）；上一版是 AI 原稿就沿用它留下的。"""
    if not previous:
        return []
    content = previous.content_json
    if not content.get("edited"):
        return content.get("kept_paragraphs", [])
    return [{"title": p.get("title", ""), "text": p["text"]} for p in content.get("paragraphs", [])
            if p.get("text", "").strip() and not p["text"].startswith(("（請補上", "【請補"))]


# 功能 S-66、S-67｜共用程式
def own_words(content, questions):
    """自傳頁「你自己寫的文字」：學生的回答原文＋上一版自己改過的段落。回傳 [{label, text}]，AI 不會動這些字。"""
    answers = content.get("answers", {})
    items = [{"label": q["text"], "text": answers[q["key"]]} for q in questions if answers.get(q["key"], "").strip()]
    items += [{"label": f"上一版你改過的：{p['title']}", "text": p["text"]} for p in content.get("kept_paragraphs", [])]
    return items


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-66、S-67｜共用程式
def bio_pieces(student, program, draft=None):
    """自傳頁可拖放的素材（B1）。facts：已確認資料，插入「內容（F 編號）」讓依據檢查對得到；own：學生自己寫的原文。
    有草稿時用草稿存的資料（和段落引用的編號一致），沒有就用目前已確認的資料。"""
    items = draft.content_json.get("facts", []) if draft else build_facts(student, program)["items"]
    facts = [{"tag": f["id"], "text": fact_brief(f["text"]), "full": f["text"],
              "insert": f"{fact_brief(f['text']).split('：', 1)[-1]}（{f['id']}）"} for f in items]
    own = ([{"tag": "", "text": f"{w['label']}：{w['text']}", "insert": w["text"]}
            for w in own_words(draft.content_json, guided_questions(program))] if draft else [])
    return {"facts": facts, "own": own}


# 本機 AI（Ollama）是否已啟用可用
# 功能 S-53、S-66、S-67、S-69｜共用程式
def ollama_ready():
    return bool(current_app.config.get("AI_ENABLED") and
                current_app.config.get("AUTOBIOGRAPHY_AI_PROVIDER", "gemini") == "ollama")


# 讀寫的資料表：學習歷程產出
# 功能 S-66、S-67｜共用程式
def carried_answers(student):
    """新校系還沒有草稿時，帶入學生最近一份草稿存的回答；沒有就回傳空字典。

    回答只打一次：第二所學校不用重打，學生再依該校系修改。依簡章項目寫的回答（focus_ 開頭）也一起帶。
    """
    outputs = (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
               .order_by(LearningProfileOutput.id.desc()).all())
    for output in outputs:
        answers = output.content_json.get("answers") or {}
        if any(answers.values()):
            return {**{key: value for key, value in answers.items() if key.startswith("focus_") and value},
                    **{key: answers.get(key, "") for key, _, _ in QUESTIONS}}
    return {}


# 讀寫的資料表：學習歷程產出
# 功能 F-20、S-66、S-67、S-71、T-21｜共用程式
def versions(student, program):
    """同一位學生、同一個校系的所有自傳版本（舊到新）。"""
    outputs = (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
               .order_by(LearningProfileOutput.id).all())
    return [o for o in outputs if o.content_json.get("program_id") == program.id]


# 讀寫的資料表：自傳段落意見、備審審查紀錄
# 功能 S-66、S-71｜共用程式
def never_submitted(student, program):
    """這份自傳從沒送過導師（沒有任何送審紀錄、也沒有導師留言）才能整份刪除（2026-11-19 使用者決定）。"""
    from app.models import AutobiographyComment, PackageReview
    if PackageReview.query.filter_by(student_id=student.id, rule_version_id=program.id).first():
        return False
    return AutobiographyComment.query.filter_by(student_id=student.id, program_id=program.id).first() is None


# 讀寫的資料表：自傳段落意見、自傳雲端文件連結、學習歷程產出、備審審查紀錄
# 功能 S-66｜共用程式
def delete_unsubmitted(student, program):
    """整份刪除從沒送審過的自傳草稿（所有版本與本系統記的 Google 文件連結）；送審過的回傳 None、不刪。

    學生雲端硬碟裡的 Google 文件本身不動（那是學生自己的檔案）。呼叫端 commit。"""
    from app.models import AutobiographyGoogleDoc
    if not never_submitted(student, program):
        return None
    drafts = versions(student, program)
    AutobiographyGoogleDoc.query.filter_by(student_id=student.id, program_id=program.id).delete()
    for draft in drafts:
        db.session.delete(draft)
    return len(drafts)


# 讀寫的資料表：學習歷程產出
# 很多功能都會用到（共 40 個功能），改這裡會影響全站，改之前先跑完整測試
def version_of(output):
    """這一版是第幾版。新資料存在 content_json["version"]；舊資料依建立順序推算。"""
    if output.content_json.get("version"):
        return output.content_json["version"]
    earlier = (LearningProfileOutput.query.filter(
        LearningProfileOutput.student_id == output.student_id,
        LearningProfileOutput.output_type == OUTPUT_TYPE,
        LearningProfileOutput.id <= output.id,
    ).all())
    return sum(1 for o in earlier if o.content_json.get("program_id") == output.content_json.get("program_id"))


# 找出學生對某個校系最新的一份自傳草稿
# 讀寫的資料表：學習歷程產出
# 很多功能都會用到（共 41 個功能），改這裡會影響全站，改之前先跑完整測試
def latest_draft(student, program):
    outputs = (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
               .order_by(LearningProfileOutput.id.desc()).all())
    return next((o for o in outputs if o.content_json.get("program_id") == program.id), None)


# 還沒有自傳草稿時用的空白草稿（讓畫面照常顯示）
# 功能 S-66、S-67、T-18｜共用程式
class EmptyDraft(ValueError):
    def __init__(self):
        super().__init__("所有段落都是空的，這次沒有儲存。要重寫請先輸入內容。")


# 功能 S-66、T-18｜共用程式
class StaleVersion(RuntimeError):
    """要存的不是最新版（這段期間別人存了新版）。訊息是給使用者看的中文。"""


def _latest_for(student_id, program_id):
    outputs = (LearningProfileOutput.query.filter_by(student_id=student_id, output_type=OUTPUT_TYPE)
               .order_by(LearningProfileOutput.id.desc()).all())
    return next((o for o in outputs if o.content_json.get("program_id") == program_id), None)


def _next_version(student_id, program_id):
    outputs = LearningProfileOutput.query.filter_by(student_id=student_id, output_type=OUTPUT_TYPE).all()
    return 1 + max((version_of(o) for o in outputs if o.content_json.get("program_id") == program_id), default=0)


def _backup_existing(student_id, content):
    """存修改／取回的新版本也要備份到學校端：先標成待備份，commit 後交給背景佇列。"""
    autobiography_backup.mark_pending(content)


PAPER_NOTE_KEYS = ("cover", "toc", "resume", "02", "03", "04", "05", "06", "07", "08", "09", "10")
PAPER_NOTE_MAX_LENGTH = 1200
PAPER_PHOTO_CAPTION_MAX_LENGTH = 120
PAPER_IDENTITY_LIMITS = {"name": 80, "class_name": 80, "contact": 120, "current_school": 100}
PAPER_TEXT_ONLY_PAGES = ("cover", "toc")


# 讀出自傳紙本頁上的筆記內容
# 功能 S-59、S-60、S-63、S-66、S-67、T-18、T-19｜共用程式
def paper_notes_for(draft):
    stored = draft.content_json.get("paper_notes", {}) if draft else {}
    return {key: {**note, "images": []} if key in PAPER_TEXT_ONLY_PAGES else note
            for key, note in stored.items()}


# 功能 S-59、S-60、S-63、S-66、S-67、T-18、T-19｜共用程式
def paper_credential_images_for(draft):
    return draft.content_json.get("paper_credential_images", {}) if draft else {}


PAPER_MATERIAL_CHAPTERS = ("resume", "03", "04", "05", "06", "07", "08", "09", "10")
PAPER_IMAGE_CHAPTERS = ("06", "07")


# 找出自傳紙本頁引用的圖片
# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def paper_image_keys(student_id, keys):
    from app.services import autobiography_images

    ids = [key.removeprefix("image:") for key in keys if key.startswith("image:")]
    return {"image:" + image_id for image_id in autobiography_images.clean_ids(student_id, ids)}


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果
# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def paper_materials_for(student, program, draft):
    """用已確認且仍允許放入此校的資料還原章節選擇。"""
    stored = draft.content_json.get("paper_materials", {}) if draft else {}
    if not stored:
        return {}
    facts = {item["evidence_id"]: item for item in build_facts(student, program)["items"]}
    materials = {}
    for chapter in PAPER_MATERIAL_CHAPTERS:
        if chapter not in stored:
            continue
        keys = dict.fromkeys(stored[chapter])
        images = paper_image_keys(student.id, keys) if chapter in PAPER_IMAGE_CHAPTERS else set()
        materials[chapter] = [
            facts[key] if key in facts else {"evidence_id": key, "image_id": key.removeprefix("image:")}
            for key in keys if key in facts or key in images
        ]
    return materials


# 功能 S-57、S-63、S-64、S-65、S-66、S-67、S-68｜共用程式
def fact_label(text):
    """「專題與作品集：CR3相同照片檢查—很長的說明（我負責…）」→「專題與作品集：CR3相同照片檢查」：提示與清單用（11-26）。"""
    kind, _, body = (text or "").partition("：")
    return f"{kind}：{fact_short(text)}" if body else fact_short(text)


# 功能 S-66、S-67｜共用程式
def fact_brief(text, limit=40):
    """素材卡片與放進段落用的短版：名稱＋說明第一句（最多 limit 字）。完整內容仍照樣給 AI（11-26：專題說明整段塞進來太長）。"""
    if len(text or "") <= 60:  # 成績、證照這類短資料原樣（保留分數、級別）
        return text
    label = fact_label(text)
    _, _, rest = (text or "").partition("—")
    first = re.split(r"[\n。]", rest.split("（")[0].strip())[0].strip() if rest else ""
    if not first:
        return label
    return f"{label}—{first[:limit]}{'…' if len(first) > limit else ''}"


# 功能 S-19、S-57、S-63、S-64、S-65、S-66、S-67、S-68、T-18｜共用程式
def fact_short(text):
    """「證照：電腦軟體應用乙級（乙級）」→「電腦軟體應用乙級」：寫進句子裡用的短名稱。"""
    body = text.split("：", 1)[-1]
    for mark in ("—", "（"):
        body = body.split(mark)[0]
    return body.strip()


# 功能 S-66、T-18｜共用程式
def link_sources(paragraph, facts):
    """融合 5 第 5 項：段落文字裡出現某筆已確認資料的名稱（例如用 @ 插入的），就把它記成這段的證據；只加不減。"""
    text = paragraph.get("text") or ""
    sources = list(paragraph.get("sources") or [])
    for fact in facts:
        name = fact_short(fact.get("text", ""))
        if len(name) >= 3 and name in text and fact.get("id") and fact["id"] not in sources:
            sources.append(fact["id"])
    paragraph["sources"] = sources


# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def clean_paragraph_format(value):
    """只儲存編輯器支援的格式值。"""
    if not isinstance(value, dict):
        return {}
    result = {key: True for key in ("bold", "italic", "underline") if value.get(key) is True}
    if value.get("align") in ("left", "center", "right", "justify"):
        result["align"] = value["align"]
    size = value.get("size")
    if type(size) in (int, float) and 8 <= size <= 72 and size * 2 % 1 == 0:
        result["size"] = size
    return result


# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def photo_parts(paragraph):
    """切開有定位的圖片前後的文字，舊版圖片仍留在段尾。"""
    text = paragraph["text"]
    positions = paragraph.get("image_positions", {})
    ids = paragraph.get("images", ())
    placed = sorted(((positions[image_id], image_id) for image_id in ids if image_id in positions),
                    key=lambda entry: entry[0])
    parts = []
    start = 0
    for offset, image_id in placed:
        parts.append({"text": text[start:offset], "image_id": image_id})
        start = offset
    parts.append({"text": text[start:]})
    return parts, [image_id for image_id in ids if image_id not in positions]


# 功能 S-66、T-18｜共用程式
def rebase_photo_positions(before, after, positions):
    if not positions or before == after:
        return positions
    start = 0
    while start < min(len(before), len(after)) and before[start] == after[start]:
        start += 1
    old_end, new_end = len(before), len(after)
    while old_end > start and new_end > start and before[old_end - 1] == after[new_end - 1]:
        old_end -= 1
        new_end -= 1
    return {key: offset if offset < start else new_end + max(0, offset - old_end)
            for key, offset in positions.items()}


# 讀寫的資料表：招生規則版本、學習歷程產出、使用者帳號
# 功能 S-66、T-18｜共用程式
def save_edits(output, texts, editor, comments=None, images=None, titles=None, paper_identity=None, paper_materials=None,
               layout=None, paragraph_formats=None, paper_notes=None, credential_images=None, image_positions=None):
    """逐段修改後儲存成**新的一版**，回傳新版本；舊版不動。

    texts：每一段的新文字（順序和原本一樣）。
    editor：按儲存的人（學生本人或導師）。
    comments：導師的段落意見；None 表示沿用上一版的意見（學生儲存時）。
    titles：各段標題（選填，若有新增段落或修改標題時使用）。
    要存的不是最新版時丟 StaleVersion，避免舊頁面蓋掉別人剛存的版本。
    """
    latest = _latest_for(output.student_id, output.content_json.get("program_id"))
    if latest and latest.id != output.id:
        role = {"teacher": "導師", "student": "學生", "ai": "AI"}.get(latest.content_json.get("editor_role"), "其他人")
        raise StaleVersion(f"你的修改還沒存：這段期間{role}已經存了第 {version_of(latest)} 版。"
                           "下面是最新版，你剛才打的字列在最上方，請對照後再存一次。")
    content = dict(output.content_json)
    layout_changed = layout is not None and layout != autobiography_layouts.selected(output)
    if layout is not None:
        content["autobiography_layout"] = layout
    if paper_identity is not None:
        content["paper_identity"] = {**content.get("paper_identity", {}), **paper_identity}
    if paper_materials is not None:
        content["paper_materials"] = paper_materials
    if paper_notes is not None:
        notes = {**paper_notes_for(output), **paper_notes}
        content["paper_notes"] = {key: note for key, note in notes.items() if note["text"] or note["images"]}
    if credential_images is not None:
        selections = {**paper_credential_images_for(output), **credential_images}
        content["paper_credential_images"] = {key: ids for key, ids in selections.items() if ids}
    paragraphs = [dict(p) for p in content["paragraphs"]]
    for i, (paragraph, text) in enumerate(zip(paragraphs, texts)):
        paragraph["text"] = text.strip()
        if titles and i < len(titles) and titles[i]:
            paragraph["title"] = str(titles[i]).strip()
    if len(texts) > len(paragraphs):
        for i in range(len(paragraphs), len(texts)):
            t = (str(titles[i]).strip() if titles and i < len(titles) and titles[i] else f"第 {i + 1} 段")
            paragraphs.append({"title": t, "text": texts[i].strip(), "sources": []})
    for paragraph in paragraphs:
        link_sources(paragraph, content.get("facts", []))
    if images is not None:  # 只有學生儲存時傳入；導師修改文字不動學生貼的圖
        for paragraph, ids in zip(paragraphs, images):
            if ids:
                paragraph["images"] = list(ids)
            else:
                paragraph.pop("images", None)
    original = output.content_json["paragraphs"]
    for index, paragraph in enumerate(paragraphs):
        supplied = image_positions.get(index) if image_positions else None
        text = paragraph["text"]
        if supplied is not None:
            raw = texts[index]
            leading = len(raw) - len(raw.lstrip())
            positions = {key: offset - leading for key, offset in supplied.items() if type(offset) is int}
        elif index < len(original):
            old = original[index]
            positions = rebase_photo_positions(old["text"], text, old.get("image_positions", {}))
        else:
            positions = {}
        positions = {key: max(0, min(offset, len(text))) for key, offset in positions.items()
                     if key in paragraph.get("images", ())}
        if positions:
            paragraph["image_positions"] = positions
        else:
            paragraph.pop("image_positions", None)
    if editor.role == "student" and not any(p["text"].strip() or p.get("images") for p in paragraphs):
        has_notes = bool(content.get("paper_notes") or content.get("paper_credential_images"))
        if not has_notes and not (layout_changed and not any(
            p["text"].strip() or p.get("images") for p in output.content_json["paragraphs"]
        )):
            raise EmptyDraft()
    if paragraph_formats is not None:
        for paragraph, style in zip(paragraphs, paragraph_formats):
            if style is None:
                continue
            if style:
                paragraph["format"] = style
            else:
                paragraph.pop("format", None)
    if comments is not None:
        for paragraph, comment in zip(paragraphs, comments):
            comment = comment.strip()[:500]
            if comment:
                paragraph["teacher_comment"] = comment
            else:
                paragraph.pop("teacher_comment", None)
    content.update({
        "paragraphs": paragraphs,
        "edited": True,
        "version": _next_version(output.student_id, content["program_id"]),
        "editor_id": editor.id,
        "editor_role": editor.role,
        "based_on": output.id,
    })
    _backup_existing(output.student_id, content)
    new_version = LearningProfileOutput(
        student_id=output.student_id,
        output_type=OUTPUT_TYPE,
        content_json=content,
        source_snapshot_json={**(output.source_snapshot_json or {}),
                              "saved_at": datetime.now(timezone.utc).isoformat()},
    )
    db.session.add(new_version)
    db.session.commit()
    autobiography_backup.schedule_after_save(current_app._get_current_object(), new_version)
    return new_version


# 讀寫的資料表：招生規則版本、學習歷程產出、使用者帳號
# 功能 S-09、S-66｜共用程式
def save_imported(output, paragraphs, editor, origin):
    """從外部編輯工具（例如 Google 文件）取回的段落存成**新的一版**，回傳新版本；舊版不動。

    paragraphs：已檢查過來源的段落（title、text、sources，可能有 unknown_sources）。
    導師意見依段落順序沿用上一版。
    """
    content = dict(output.content_json)
    old = content.get("paragraphs", [])
    new_paragraphs = []
    for index, paragraph in enumerate(paragraphs):
        item = dict(paragraph)
        if index < len(old):
            for key in ("teacher_comment", "format", "images"):
                if old[index].get(key):
                    item[key] = old[index][key]
        new_paragraphs.append(item)
    content.update({
        "paragraphs": new_paragraphs,
        "edited": True,
        "version": _next_version(output.student_id, content["program_id"]),
        "editor_id": editor.id,
        "editor_role": editor.role,
        "based_on": output.id,
        "origin": origin,
    })
    _backup_existing(output.student_id, content)
    new_version = LearningProfileOutput(
        student_id=output.student_id,
        output_type=OUTPUT_TYPE,
        content_json=content,
        source_snapshot_json={**(output.source_snapshot_json or {}),
                              "saved_at": datetime.now(timezone.utc).isoformat(), "origin": origin},
    )
    db.session.add(new_version)
    db.session.commit()
    autobiography_backup.schedule_after_save(current_app._get_current_object(), new_version)
    return new_version


def _diff_html(old, new):
    """逐字比較，刪掉的用 <del>、新增的用 <ins>。"""
    parts = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            parts.append(escape(new[j1:j2]))
            continue
        if i2 > i1:
            parts.append(Markup("<del>%s</del>") % old[i1:i2])
        if j2 > j1:
            parts.append(Markup("<ins>%s</ins>") % new[j1:j2])
    return Markup("").join(parts)


# 功能 S-66、S-67、S-71｜共用程式
def version_diff(output, previous):
    """這一版和上一版逐段比較。沒有上一版時，每段都當作沒變動。"""
    old_paragraphs = previous.content_json.get("paragraphs", []) if previous else []
    result = []
    for index, paragraph in enumerate(output.content_json.get("paragraphs", [])):
        old_text = old_paragraphs[index]["text"] if index < len(old_paragraphs) else ""
        changed = previous is not None and old_text != paragraph["text"]
        result.append({
            "title": paragraph.get("title", ""),
            "changed": changed,
            "html": _diff_html(old_text, paragraph["text"]) if changed else escape(paragraph["text"]),
            "comment": paragraph.get("teacher_comment"),
        })
    return result
