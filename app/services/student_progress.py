"""學生主線的四個步驟，以及「下一步該做什麼」。

① 選目標校系：選了至少一個（2026-11-26 指導老師：先有目標才知道要準備什麼，所以排第一）
② 收集資料：至少有一筆已確認的成績（成績單是備審的基礎）
③ 補齊缺件：第一個目標校系的準備度達到 100%
④ 導師確認與下載：第一個目標校系的導師確認狀態為「已確認」

每一步是否完成是各自判斷的；「目前」是第一個還沒完成的步驟。
「下一步」只給一個最該先做的動作，避免學生不知道從哪裡開始。
"""

from flask import url_for

from app.models import SourceDocument
from app.services.gap_service import ALL_LABELS, analyze_gap
from app.services.journey_service import build_journey
from app.services.package_service import latest_review
from app.services import student_review_status, target_preferences

STEP_TITLES = ["選目標校系", "收集資料", "補齊缺件", "導師確認與下載"]


def _add_link(category):
    if category in ("grades", "credential"):
        return url_for("student.learning_profile_upload_page",
                       type="transcript" if category == "grades" else "credential")
    return url_for("student.portfolio_new", category=category)


# 學生的整體進度（待確認文件、歷程完成度）
# 讀寫的資料表：招生規則版本、證照成果、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果、原始文件、學生升學目標
# 功能 S-12｜共用程式
def student_progress(user):
    journey = build_journey(user)
    pending_docs = SourceDocument.query.filter(
        SourceDocument.owner_id == user.id, SourceDocument.status != "confirmed").count()
    # 12-02 夜：主線的目標是第 1 志願（和志願序頁同一個順序），原本是最早加入的那一所；收藏不算
    shown = target_preferences.display_rows(user)
    target = shown[0][0] if shown else None
    program = target.program if target else None
    gap = analyze_gap(user, program, journey) if program else None
    review = latest_review(user, program) if program else None

    done = [
        program is not None,
        journey["totals"]["grades"] > 0,
        bool(gap) and gap["readiness"] == 100,
        bool(review) and review.status == "confirmed",
    ]
    gap_url = url_for("student.target_gap", program_id=program.id) if program else url_for("student.target_list")
    hrefs = [url_for("student.target_list"), url_for("main.student_dashboard"), gap_url, gap_url + "#review"]

    current = next((index for index, finished in enumerate(done) if not finished), None)
    steps = [{
        "no": index + 1,
        "title": title,
        "href": hrefs[index],
        "state": "done" if done[index] else ("current" if index == current else "todo"),
    } for index, title in enumerate(STEP_TITLES)]

    returned = student_review_status.returned_programs(user)
    if returned:
        first = returned[0]
        action = {"text": f"導師退回了{first.school_name}的備審，看原因並修改",
                  "href": url_for("student.target_gap", program_id=first.id, _anchor="review")}
    elif pending_docs:
        action = {"text": f"確認你上傳的 {pending_docs} 份文件", "href": url_for("student.learning_profile")}
    elif not done[0]:
        action = {"text": "先選一個想去的目標校系，才知道要準備什麼", "href": url_for("student.target_list")}
    elif not done[1]:
        action = {"text": "上傳成績單，開始整理", "href": url_for("student.learning_profile_upload_page")}
    elif not done[2] and gap["priority_id"]:
        item = next(item for item in gap["items"] if item["id"] == gap["priority_id"])
        category = item["next_key"]
        href = (url_for("student.autobiography", program_id=program.id) if category == "autobiography"
                else _add_link(category))
        action = {"text": f"補上{ALL_LABELS[category]}（{item['name']} 佔 {item['weight']}%）", "href": href}
    elif not review or review.status == "needs_revision":
        action = {"text": "請導師確認備審內容" if not review else "依導師建議修改後再送出", "href": gap_url + "#review"}
    elif review.status == "pending":
        action = {"text": "等待導師確認中，可以先下載草稿", "href": gap_url + "#review"}
    else:
        action = {"text": "下載完整備審資料", "href": gap_url + "#review"}

    return {"steps": steps, "next": action, "program": program}
