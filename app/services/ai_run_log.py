"""管理員「AI 執行紀錄」的統計（2026-11-24）：不新增資料表，從既有紀錄整理。

三個用到 AI 的功能：
- 成績單辨識：`document_extractions`。失敗＝辨識沒成功、學生要改手動輸入（轉人工）；確認＝學生已核對並確認。
- 自傳輔助：操作紀錄 `autobiography.generate`（AI 草稿）、`autobiography.assistant_rewrite`（AI 改寫建議）、
  `autobiography.manual`（學生改手寫＝轉人工）；建議的接受與否看 `autobiography_suggestions`。
  AI 呼叫失敗目前沒有寫進紀錄，所以失敗次數顯示「未記錄」，不是零。
- 二技簡章擷取：`agent_tasks`（task_type = admission_extract）。失敗要由管理員手動建立校系；
  確認＝擷取出的候選校系已被核准為正式。

畫面上不出現學生姓名、學號、檔名；只用「學生 #編號」。
"""

from app.extensions import db
from app.models import (
    AdmissionProgram, AgentTask, AuditLog, AutobiographySuggestion, DocumentExtraction, SourceDocument,
)

RECENT_LIMIT = 15


def _mask(user_id):
    return f"學生 #{user_id}" if user_id else "系統"


def _transcript():
    query = DocumentExtraction.query.join(SourceDocument, DocumentExtraction.source_document_id == SourceDocument.id) \
        .filter(SourceDocument.document_type == "transcript")
    rows = query.order_by(DocumentExtraction.created_at.desc(), DocumentExtraction.id.desc()).all()
    providers = {}
    for row in rows:
        providers[row.provider] = providers.get(row.provider, 0) + 1
    failed = sum(1 for r in rows if r.status == "failed")
    return {
        "key": "transcript", "title": "成績單辨識",
        "note": "辨識失敗時學生改用手動輸入；辨識結果要學生核對並確認才會生效。",
        "total": len(rows), "failed": failed, "manual": failed,
        "confirmed": sum(1 for r in rows if r.confirmed_at),
        "pending": sum(1 for r in rows if r.status == "extracted" and not r.confirmed_at),
        "providers": providers,
        "recent": [{"when": r.created_at, "who": _mask(r.source_document.owner_id),
                    "provider": r.provider, "status": r.status} for r in rows[:RECENT_LIMIT]],
    }


def _autobiography():
    generated = AuditLog.query.filter_by(action="autobiography.generate").order_by(AuditLog.created_at.desc()).all()
    rewrites = AuditLog.query.filter_by(action="autobiography.assistant_rewrite").count()
    manual = AuditLog.query.filter_by(action="autobiography.manual").count()
    suggestions = AutobiographySuggestion.query.all()
    accepted = sum(1 for s in suggestions if s.status == "accepted")
    providers = {}
    for log in generated:
        name = (log.detail_json or {}).get("provider") or "未記錄"
        providers[name] = providers.get(name, 0) + 1
    total = len(generated) + rewrites
    return {
        "key": "autobiography", "title": "自傳輔助",
        "note": "AI 只擬草稿或給改寫建議；學生自己讀過、接受、存檔才算數。失敗次數目前沒有紀錄。",
        "total": total, "generated": len(generated), "rewrites": rewrites,
        "failed": None, "manual": manual,
        "confirmed": accepted, "pending": sum(1 for s in suggestions if s.status == "pending"),
        "providers": providers,
        "recent": [{"when": log.created_at, "who": _mask(log.user_id),
                    "provider": (log.detail_json or {}).get("provider") or "未記錄", "status": "generated"}
                   for log in generated[:RECENT_LIMIT]],
    }


def _brochure():
    tasks = AgentTask.query.filter_by(task_type="admission_extract") \
        .order_by(AgentTask.created_at.desc(), AgentTask.id.desc()).all()
    codes = {code for t in tasks if t.status == "succeeded" for code in ((t.result_json or {}).get("created") or [])}
    published = set()
    if codes:
        published = {c for (c,) in db.session.query(AdmissionProgram.program_code)
                     .filter(AdmissionProgram.program_code.in_(codes), AdmissionProgram.status == "published")}
    confirmed = sum(1 for t in tasks if t.status == "succeeded"
                    and published & set((t.result_json or {}).get("created") or []))
    failed = sum(1 for t in tasks if t.status == "failed")
    providers = {}
    for t in tasks:
        name = (t.result_json or {}).get("provider") or "未記錄"
        providers[name] = providers.get(name, 0) + 1
    return {
        "key": "brochure", "title": "二技簡章擷取",
        "note": "擷取出來的只是「候選」校系；失敗要管理員手動建立，成功的要管理員核准才會給學生看。",
        "total": len(tasks), "failed": failed, "manual": failed,
        "confirmed": confirmed, "pending": sum(1 for t in tasks if t.status == "succeeded") - confirmed,
        "providers": providers,
        "recent": [{"when": t.created_at, "who": "管理員", "provider": (t.result_json or {}).get("provider") or "未記錄",
                    "status": t.status, "error": t.error_message} for t in tasks[:RECENT_LIMIT]],
    }


def summary():
    return [_transcript(), _autobiography(), _brochure()]
