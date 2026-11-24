"""學生端「送審狀態」彙整：每個目標校系只看最新一筆送審，頁首顯示各狀態件數。

只讀取 PackageReview，不改資料，導師端不受影響。
"""
from app.models import PackageReview

# 顯示順序與文字；unsent 代表還沒送過導師
LABELS = {"unsent": "尚未送出", "pending": "等待導師", "confirmed": "導師已確認", "needs_revision": "需要修改"}
NEW_VERSION_NOTE = "之後修改會另存新版；要讓導師看到新內容，請到該校系頁重新送出。"


def summarize(student, programs):
    """回傳 {"counts": {狀態: 件數}, "rows": {校系編號: {"status", "label", "comment", "teacher"}}}。"""
    latest = {}
    for review in (PackageReview.query.filter_by(student_id=student.id)
                   .order_by(PackageReview.requested_at.asc(), PackageReview.id.asc())):
        latest[review.rule_version_id] = review  # 後面的覆蓋前面，留下最新一筆
    counts = {key: 0 for key in LABELS}
    rows = {}
    for program in programs:
        review = latest.get(program.id)
        status = review.status if review and review.status in LABELS else "unsent"
        counts[status] += 1
        rows[program.id] = {
            "status": status,
            "label": LABELS[status],
            "comment": (review.comment or "").strip() if review and status == "needs_revision" else "",
            "teacher": review.teacher.display_name if review and review.teacher else "導師",
        }
    return {"counts": counts, "rows": rows, "labels": LABELS}
