"""備審工作台的導覽模型（純資料，不碰畫面）：

一條路四個階段：① 備齊資料 → ② 寫自傳 → ③ 預覽 A4 → ④ 送審與下載。
每個階段的狀態依實際資料決定：todo（還沒開始）、doing（進行中）、done（完成）、update（資料已更新，建議重新整理）。
"""

from flask import url_for

from app.services import autobiography_service, target_preferences
from app.services.gap_service import analyze_gap
from app.services.package_service import latest_review

STAGES = [("gap", "① 備齊資料"), ("bio", "② 寫自傳"), ("preview", "③ 預覽 A4"), ("send", "④ 送審與下載")]


# 讀寫的資料表：招生規則版本、學生升學目標
# 功能 S-57、S-63、S-64、S-65、S-66、S-67、S-68｜共用程式
def schools(student, current_id=None):
    """優先列二技正式志願，其他目標沿用加入順序。專五上以前只是目標校系，不寫「第幾志願」（11-26）。"""
    from app.services import student_rules
    show_rank = student_rules.can_rank_preferences(student)
    return [{"program_id": row.program.id,
             "name": (f"第 {rank} 志願 · " if rank and show_rank else "") + f"{row.program.school_name} {row.program.department_name}",
             "current": row.program.id == current_id,
             "url": url_for("student.target_gap", program_id=row.program.id)}
            for row, rank in target_preferences.display_rows(student)]


# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果
# 功能 S-57、S-63、S-64、S-65、S-66、S-67、S-68｜共用程式
def stages(student, program):
    """固定四個階段的連結與狀態。"""
    gap = analyze_gap(student, program)
    readiness = gap.get("readiness")
    draft = autobiography_service.latest_draft(student, program)
    review = latest_review(student, program)
    if draft is None:
        bio = "todo"
    elif autobiography_service.new_facts_since(draft, autobiography_service.build_facts(student, program)):
        bio = "update"
    else:
        bio = "doing"
    # 走查 P1-10（2026-11-25）：送出的就是目前這版自傳、正在等導師或已確認時，寫自傳與預覽算完成，
    # 「下一步」才不會在送出後還指向「② 寫自傳」
    sent = ((review.snapshot_json or {}).get("autobiography") or {}) if review else {}
    sent_current = bool(draft and review and review.status in ("pending", "confirmed")
                        and sent.get("output_id") == draft.id)
    if sent_current and bio == "doing":
        bio = "done"
    state = {
        "gap": "done" if readiness == 100 else ("doing" if readiness else "todo"),
        "bio": bio,
        "preview": "done" if sent_current else ("doing" if draft else "todo"),
        "send": ("done" if review and review.status == "confirmed"
                 else "doing" if review else "todo"),
    }
    urls = {
        "gap": url_for("student.target_gap", program_id=program.id),
        "bio": url_for("student.autobiography", program_id=program.id),
        "preview": url_for("student.portfolio_view", program_id=program.id),
        "send": url_for("student.target_gap", program_id=program.id, _anchor="review"),
    }
    return [{"key": key, "label": label, "url": urls[key], "state": state[key]} for key, label in STAGES]


# 功能 S-57、S-63、S-66、S-67、S-68｜共用程式
def next_stage(stage_list, current_key):
    """目前階段之後第一個還沒完成的階段；都完成或已是最後一個回傳 None。"""
    keys = [s["key"] for s in stage_list]
    if current_key not in keys:
        return None
    for stage in stage_list[keys.index(current_key) + 1:]:
        if stage["state"] != "done":
            return stage
    return None
