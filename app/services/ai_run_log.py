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


def _segments(*items):
    """比例條的每一段：(css 色名, 文字, 數量)；0 的段落畫面上不顯示。"""
    return [{"css": css, "label": label, "count": count} for css, label, count in items]


def _add_segments(section):
    key, total = section["key"], section["total"]
    if key == "transcript":
        used = section["confirmed"] + section["pending"] + section["failed"]
        section["segments"] = _segments(("done", "學生已確認", section["confirmed"]),
                                        ("wait", "等學生確認", section["pending"]),
                                        ("fail", "失敗轉人工", section["failed"]),
                                        ("none", "辨識中", max(total - used, 0)))
    elif key == "autobiography":
        section["segments"] = _segments(("use", "AI 草稿", section["generated"]),
                                        ("alt", "AI 改寫建議", section["rewrites"]),
                                        ("fail", "學生改手寫", section["manual"]))
        section["bar_total"] = sum(seg["count"] for seg in section["segments"])
    else:
        used = section["confirmed"] + section["pending"] + section["failed"]
        section["segments"] = _segments(("done", "已核准", section["confirmed"]),
                                        ("wait", "等管理員核准", section["pending"]),
                                        ("fail", "失敗轉人工", section["failed"]),
                                        ("none", "其他", max(total - used, 0)))
    section.setdefault("bar_total", sum(seg["count"] for seg in section["segments"]))
    return section


def _percent(part, whole):
    return round(100 * part / whole) if whole else 0


def insights(sections):
    """依數字產生判讀：看到什麼、建議去哪裡處理。level：danger／warn／info／ok。"""
    from flask import url_for
    by_key = {s["key"]: s for s in sections}
    out = []
    t, a, b = by_key["transcript"], by_key["autobiography"], by_key["brochure"]
    if t["total"] >= 3 and _percent(t["failed"], t["total"]) >= 30:
        out.append({"level": "danger", "title": f"成績單辨識失敗率 {_percent(t['failed'], t['total'])}%（{t['failed']} / {t['total']} 份）",
                    "hint": "失敗的學生要改手動輸入。先檢查辨識引擎或改用顯卡辨識，再請學生重傳。",
                    "href": url_for("admin.ocr_settings_page"), "action": "OCR 辨識設定"})
    elif t["failed"]:
        out.append({"level": "warn", "title": f"成績單辨識有 {t['failed']} 份失敗，已轉成學生手動輸入",
                    "hint": "次數不多，先觀察；若持續增加再檢查辨識設定。",
                    "href": url_for("admin.ocr_settings_page"), "action": "OCR 辨識設定"})
    if t["pending"]:
        out.append({"level": "info", "title": f"{t['pending']} 份成績單辨識結果還沒被學生確認",
                    "hint": "AI 辨識的結果要學生核對確認才生效，沒確認前不會進畢業門檻與備審。", "href": None, "action": None})
    if a["manual"] > a["generated"] and a["manual"] >= 3:
        out.append({"level": "info", "title": f"學生手寫自傳（{a['manual']} 次）比用 AI 草稿（{a['generated']} 次）多",
                    "hint": "符合「學生先用自己的話寫、AI 只整理」的設計，不需要處理。", "href": None, "action": None})
    if a["pending"]:
        out.append({"level": "info", "title": f"{a['pending']} 則導師改寫建議等學生決定",
                    "hint": "學生接受才會另存新版，不接受原文不變。", "href": None, "action": None})
    if b["failed"]:
        out.append({"level": "warn", "title": f"簡章擷取失敗 {b['failed']} 次",
                    "hint": "失敗的簡章要重新檢查來源，或直接手動建立候選校系。",
                    "href": url_for("admin.agent_home"), "action": "招生資料 Agent"})
    if b["pending"]:
        out.append({"level": "warn", "title": f"{b['pending']} 批擷取出的候選校系等你核准",
                    "hint": "核准前學生看不到；請對照簡章原文確認加權與報名資格。",
                    "href": url_for("admin.programs"), "action": "校系資料"})
    if not out:
        out.append({"level": "ok", "title": "目前沒有需要處理的異常", "hint": "三個 AI 功能都沒有失敗或等待確認的項目。",
                    "href": None, "action": None})
    return out


def summary():
    return [_add_segments(s) for s in (_transcript(), _autobiography(), _brochure())]
