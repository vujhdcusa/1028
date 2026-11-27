"""自傳小助手「幫我改」服務（A4 規格）。

功能與安全規範：
1. 學生或導師選取一段自傳文字，由小助手提供改寫建議。
2. 送往 AI 前進行個資去識別化（學生姓名、學號等換為通用代號），回傳後再行還原。
3. AI 改寫結果以「建議修改」（AutobiographySuggestion，狀態為 pending）呈現，絕不直接覆蓋原文。
4. 防造假檢查（Anti-Fabrication Check）：嚴禁新增原文未出現的新數字或未經確認的經歷。
5. 支援離線規則／模擬降級，確保在無外部 AI 金鑰環境下穩定運作。
"""

import re
from datetime import datetime, timezone

from flask import current_app

from app.extensions import db
from app.models import AutobiographySuggestion, Notification
from app.services import audit_service
from app.services.ai_privacy import known_identities, outbound_payload
from app.services.autobiography_suggestion_service import MAX_REPLACEMENT, MAX_SELECTION, SuggestionError

CN_DIGITS = {
    "零": "0", "〇": "0",
    "一": "1", "壹": "1",
    "二": "2", "貳": "2", "兩": "2",
    "三": "3", "參": "3",
    "四": "4", "肆": "4",
    "五": "5", "伍": "5",
    "六": "6", "陸": "6",
    "七": "7", "柒": "7",
    "八": "8", "捌": "8",
    "九": "9", "玖": "9",
    "十": "10", "拾": "10",
    "百": "100", "佰": "100",
    "千": "1000", "仟": "1000",
    "萬": "10000",
}


class FabricationError(SuggestionError):
    """防造假檢查未通過：新增了未經確認的數字或經歷。"""


def extract_numbers(text: str) -> set[str]:
    """擷取文字中的所有數字（包含阿拉伯數字與中文字數字），轉換為可比對字串集合。"""
    if not text:
        return set()
    nums = set(re.findall(r"\d+", text))
    for cn_char, val in CN_DIGITS.items():
        if cn_char in text:
            nums.add(val)
            nums.add(cn_char)
    return nums


def check_fabrication(original_text: str, revised_text: str) -> None:
    """防造假比對：新句子嚴禁出現原文沒有的新數字。"""
    orig_nums = extract_numbers(original_text)
    rev_nums = extract_numbers(revised_text)
    new_nums = rev_nums - orig_nums
    if new_nums:
        # 濾出可讀的新增數字清單
        display_diff = sorted(new_nums)
        raise FabricationError(
            f"小助手偵測到修改文字新增了原文未提及的數字「{', '.join(display_diff)}」，為維護自傳真實性，禁止新增未經確認的數字。"
        )


def redact_personal_info(text: str, student) -> str:
    """送 AI 前遮蔽個資：姓名、學號等。"""
    if not text:
        return ""
    known = []
    if student.display_name and len(student.display_name.strip()) >= 2:
        known.append((student.display_name.strip(), "[學生姓名]"))
    profile = getattr(student, "student_profile", None)
    student_no = getattr(profile, "student_no", None) if profile else None
    if student_no and len(str(student_no).strip()) >= 2:
        known.append((str(student_no).strip(), "[學號]"))
    elif student.username and len(student.username.strip()) >= 2:
        known.append((student.username.strip(), "[學號]"))

    return outbound_payload(text, (*known, *known_identities()))


def unredact_personal_info(text: str, student) -> str:
    """回傳後將代號換回學生真實個資。"""
    if not text:
        return ""
    res = text
    if student.display_name:
        res = res.replace("[學生姓名]", student.display_name)
        res = res.replace("[姓名]", student.display_name)
    profile = getattr(student, "student_profile", None)
    student_no = getattr(profile, "student_no", None) if profile else None
    target_no = str(student_no) if student_no else student.username
    if target_no:
        res = res.replace("[學號]", target_no)
        res = res.replace("[帳號]", target_no)
    return res


def _generate_rule_based_rewrite(redacted_text: str) -> str:
    """無 AI 服務可用時的精簡順暢改寫降級方案。"""
    cleaned = redacted_text.strip()
    replacements = [
        ("我覺得", ""),
        ("我認為", ""),
        ("非常非常", "十分"),
        ("很大的一個", "重大"),
        ("很多很多", "許多"),
        ("有參加過", "曾參與"),
    ]
    for old, new in replacements:
        cleaned = cleaned.replace(old, new)
    return cleaned.strip() or redacted_text


def generate_rewrite(redacted_text: str, style_hint: str = "concise", callers=None) -> str:
    """呼叫 AI 進行語句改寫與潤飾。"""
    from app.services import ai_gateway

    prompt = (
        "你是升學自傳寫作小助手。請將下列這段由學生自傳中選取的文字進行語句精修與潤飾，使其語氣更加真誠、具體、精煉且專業。\n"
        "【嚴格規定】\n"
        "1. 絕對不可新增原文中沒有出現過的任何數字、經歷、獎項、名次、證照或專案。\n"
        "2. 保留第一人稱視角與原始事件核心脈絡。\n"
        "3. 若文字包含 [學生姓名] 或 [學號] 代號，必須原樣保留。\n"
        "4. 僅回傳 JSON 格式：{\"rewritten\": \"修改後的文字\"}。\n\n"
        f"待修改文字：\n{redacted_text}"
    )
    schema = {
        "type": "object",
        "properties": {
            "rewritten": {"type": "string", "description": "改寫後的句子"}
        },
        "required": ["rewritten"]
    }

    try:
        ai_gateway.require("autobiography_assistant")  # G9：管理員在 AI 總覽關閉這項功能就丟 AIUnavailable，呼叫端走替代做法
        result, _used = ai_gateway.generate_json(prompt, schema, callers=callers)
        rewritten = result.get("rewritten", "").strip()
        if rewritten:
            return rewritten
    except Exception:
        pass
    return _generate_rule_based_rewrite(redacted_text)


def rewrite_selection(
    actor,
    student,
    output,
    paragraph: int,
    start: int,
    end: int,
    replacement_override: str | None = None,
    callers=None
) -> AutobiographySuggestion:
    """選取文字後呼叫小助手幫我改，建立一筆 AutobiographySuggestion（pending）。"""
    paragraphs = (output.content_json or {}).get("paragraphs", [])
    if paragraph is None or not (0 <= paragraph < len(paragraphs)):
        raise SuggestionError("找不到這一段，請重新整理頁面。")
    text = paragraphs[paragraph].get("text", "")
    if start is None or end is None or not (0 <= start < end <= len(text)):
        raise SuggestionError("請先選取要請小助手修改的文字範圍。")
    if end - start > MAX_SELECTION:
        raise SuggestionError(f"一次最多選取 {MAX_SELECTION} 字。")

    original_selection = text[start:end]

    if replacement_override is not None:
        raw_revised = replacement_override
    else:
        # 1. 遮蔽個資
        redacted = redact_personal_info(original_selection, student)
        # 2. 送 AI 改寫
        raw_revised = generate_rewrite(redacted, callers=callers)

    # 3. 還原個資
    unredacted = unredact_personal_info(raw_revised, student).strip()
    if not unredacted:
        raise SuggestionError("小助手未回傳有效的修改建議。")
    if len(unredacted) > MAX_REPLACEMENT:
        unredacted = unredacted[:MAX_REPLACEMENT]

    # 4. 防造假檢查
    check_fabrication(original_selection, unredacted)

    # 5. 建立建議修改（以建議修改呈現，不覆蓋原文）
    program_id = output.content_json.get("program_id")
    suggestion = AutobiographySuggestion(
        student_id=student.id,
        program_id=program_id,
        output_id=output.id,
        paragraph=paragraph,
        start=start,
        end=end,
        original=original_selection,
        replacement=unredacted,
        author_id=actor.id,
        status="pending"
    )
    db.session.add(suggestion)
    db.session.flush()

    # 記錄審計日誌
    audit_service.record(
        actor,
        "autobiography.assistant_rewrite",
        "autobiography_suggestion",
        suggestion.id,
        detail={
            "student_id": student.id,
            "program_id": program_id,
            "paragraph": paragraph,
            "chars": end - start,
            "replacement_len": len(unredacted)
        }
    )
    db.session.commit()
    return suggestion
