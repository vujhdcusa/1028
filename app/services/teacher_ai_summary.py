"""導師班級資料摘要：只送固定欄位的匿名總數，不傳自由文字或缺曠。"""
from app.models import LearningCourseRecord, CredentialRecord, Portfolio
from app.services import gemini_client


# 整理班上學生的資料完成情況給導師看
# 讀寫的資料表：證照成果、課程與成績紀錄、學習歷程成果、系統設定
# 功能 T-02、T-12｜共用程式
def summarize(students, stats=None):
    """stats：直接給人數就不查資料庫（組織圖試做用）。"""
    ids = {s.id for s in students}
    def count(model, extra):
        return len({row[0] for row in model.query.with_entities(model.student_id).filter(model.student_id.in_(ids), *extra).distinct().all()})
    stats = stats or {
        "人數": len(ids),
        "有已確認成績的人數": count(LearningCourseRecord, [LearningCourseRecord.confirmation_status == "confirmed"]),
        "有已確認證照的人數": count(CredentialRecord, [CredentialRecord.confirmation_status == "confirmed"]),
        "有已確認經歷的人數": count(Portfolio, [Portfolio.status == "confirmed", Portfolio.deleted_at.is_(None)]),
    }
    local = "；".join(f"{k}：{v}" for k, v in stats.items()) + "。請老師依實際資料核對。"
    if stats["人數"] < 5:
        return {"mode": "local", "text": local + " 人數較少，僅顯示本機統計。"}
    prompt = "請依下列匿名班級總數提供簡短資料整理建議，不推測個人身分或作出正式判斷：" + local
    try:
        # 11-27：改走 ai_gateway，照管理員「AI 設定」的順序（本機 Ollama 也能用），不再只認 Gemini
        from app.services import ai_gateway
        ai_gateway.require("teacher_summary")  # G9：管理員在 AI 總覽關閉這項功能就丟 AIUnavailable，呼叫端走替代做法
        result, _provider = ai_gateway.generate_json(
            "以繁體中文提出簡短建議，不做正式決定。" + prompt,
            {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})
        text = str(result.get("text", "")).strip() if isinstance(result, dict) else ""
        if text:
            return {"mode": "ai", "text": local + "\nAI 建議（僅供參考）：" + text}
    except gemini_client.AIUnavailable:
        pass
    return {"mode": "local", "text": local + " AI 目前無法使用，顯示本機統計。"}
