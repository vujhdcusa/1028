"""管理員「AI 執行紀錄」的統計（2026-11-24 建立，11-25 擴充區間、趨勢、估計費用、匯出與詳情）。

不新增資料表，從既有紀錄整理成「一次執行」的清單，再統計：
- 成績單辨識：`document_extractions`。失敗＝辨識沒成功、學生改手動輸入（轉人工）；確認＝學生已核對並確認。
  學生自己手動輸入（provider = manual）不算 AI 執行，只算在「轉人工」。
- 自傳輔助：操作紀錄 `autobiography.generate`（AI 草稿）、`autobiography.assistant_rewrite`（AI 改寫建議，
  接受與否看 `autobiography_suggestions`）、`autobiography.manual`（學生改手寫＝轉人工）。
  AI 呼叫失敗目前沒有寫進紀錄，所以失敗次數與成功率顯示「未記錄」，不是零。
- 二技簡章擷取：`agent_tasks`（task_type = admission_extract）。失敗要管理員手動建立校系；
  確認＝擷取出的候選校系已被核准為正式。
- 學校金鑰額度：`ai_daily_usage`（學生每天用學校金鑰被扣的次數）。額度扣次數不等於成功次數：
  扣了次數但 AI 失敗時，次數會退回；而且用自己金鑰的學生不扣額度。

估計費用只是估算：系統沒有記錄 token，所以用「每次平均 token 假設值 × 單價」推算，
單價可由設定 `AI_PRICE_IN_PER_M`、`AI_PRICE_OUT_PER_M`（美元／百萬 token）改，預設值是假設，不是實際帳單。
畫面與匯出都不出現學生姓名、學號、檔名；只用「學生 #編號」，錯誤訊息裡的姓名與數字也會遮掉。
"""

import re
from datetime import date, datetime, timedelta, timezone

from flask import current_app, url_for

from app.extensions import db
from app.models import (
    AdmissionProgram, AgentTask, AiDailyUsage, AuditLog, AutobiographySuggestion, DocumentExtraction, SourceDocument,
    User,
)

LOCAL_OFFSET = timedelta(hours=8)          # 資料庫存 UTC，畫面與分日用台灣時間
MAX_SPAN_DAYS = 366
PAGE_SIZE = 20
FEATURES = (("transcript", "成績單辨識"), ("autobiography", "自傳輔助"), ("brochure", "二技簡章擷取"))
FEATURE_LABEL = dict(FEATURES)
# 每次執行的平均 token 假設值（輸入, 輸出）。系統沒有記錄實際 token，只能用假設推算；有實際數字後請改這裡。
TOKEN_ASSUMPTION = {"transcript": (2500, 800), "autobiography": (4000, 1500), "brochure": (30000, 3000)}
DEFAULT_PRICE_IN = 0.3                     # 美元／百萬輸入 token（假設，約 Gemini Flash 等級；請依實際方案調整）
DEFAULT_PRICE_OUT = 1.2                    # 美元／百萬輸出 token（同上）
# 不是 AI 模型的辨識方式（本機 OCR、貼上、手動），不出現在「依模型」的表格
OCR_ONLY = {"rapidocr", "tesseract", "fake", "paste", "manual", "未記錄"}
LOCAL_PROVIDERS = OCR_ONLY | {"ollama", "chatgpt", "local"}
# 各模型的單價假設（輸入, 輸出；美元／百萬 token）。都是假設值、不是實際帳單；gemini 用 AI_PRICE_IN_PER_M／OUT 的預設。
# 要改成實際方案：在設定檔給 AI_PRICE_TABLE = {"anthropic": (輸入, 輸出), ...}。本機模型與桌面版橋接不計費。
BUILTIN_PRICES = {"openai": (0.15, 0.6), "anthropic": (1.0, 5.0), "ollama": (0.0, 0.0), "chatgpt": (0.0, 0.0)}
WHAT_IF_MODELS = ("gemini", "openai", "anthropic", "ollama")
RESULT_LABEL = {"ok": "成功", "failed": "失敗，轉人工", "pending": "處理中或等待"}


# ---------- 日期 ----------

# 功能 A-16、A-22、A-23｜共用程式
def local_now():
    return datetime.now(timezone.utc).replace(tzinfo=None) + LOCAL_OFFSET


# 今天的日期（臺灣時間）
# 功能 A-16、A-22、A-23｜共用程式
def today():
    return local_now().date()


def _local(value):
    if value is None:
        return None
    if value.tzinfo:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value + LOCAL_OFFSET


def _parse_day(text):
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


# 功能 A-22、A-23｜共用程式
def parse_range(args):
    """回傳 (起, 迄, 代號, 提示)。代號是 "7"／"30"／"90"／"custom"；壞值回到近 30 天，起訖顛倒自動對調。"""
    end_today = today()
    start, end = _parse_day(args.get("start")), _parse_day(args.get("end"))
    if start and end:
        if start > end:
            start, end = end, start
        if (end - start).days + 1 > MAX_SPAN_DAYS:
            return end_today - timedelta(days=29), end_today, "30", f"自訂區間最多 {MAX_SPAN_DAYS} 天，已改回近 30 天。"
        return start, end, "custom", None
    key = args.get("range", "30")
    key = key if key in ("7", "30", "90") else "30"
    return end_today - timedelta(days=int(key) - 1), end_today, key, None


# ---------- 遮蔽 ----------

# 功能 A-16、A-22｜共用程式
def mask_user(user_id):
    return f"學生 #{user_id}" if user_id else "系統"


def clean_text(text, *names):
    """去掉錯誤訊息裡的姓名、學號與 5 位以上的數字，最多 200 字。"""
    text = text or ""
    for name in names:
        if name:
            text = text.replace(name, "○○")
    return re.sub(r"\d{5,}", "＊", text)[:200]


# 功能 A-23｜共用程式
def csv_safe(value):
    value = str(value if value is not None else "")
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


# ---------- 把既有紀錄整理成「一次執行」 ----------

def _owner_names(user_ids):
    names = {}
    for user in User.query.filter(User.id.in_(set(i for i in user_ids if i))).all():
        profile = user.student_profile
        names[user.id] = [user.display_name, user.username, profile.student_no if profile else None]
    return names


def _transcript_runs():
    rows = (db.session.query(DocumentExtraction, SourceDocument)
            .join(SourceDocument, DocumentExtraction.source_document_id == SourceDocument.id)
            .filter(SourceDocument.document_type == "transcript").all())
    names = _owner_names(doc.owner_id for _e, doc in rows)
    runs, manual_entries = [], []
    for extraction, doc in rows:
        when = _local(extraction.created_at)
        if extraction.provider == "manual":          # 學生自己手動輸入：不是 AI 執行
            manual_entries.append(when)
            continue
        if extraction.status == "failed":
            result = "failed"
        elif extraction.status in ("extracted", "confirmed"):
            result = "ok"
        else:
            result = "pending"
        runs.append({"kind": "transcript", "id": extraction.id, "when": when, "user_id": doc.owner_id,
                     "who": mask_user(doc.owner_id), "provider": extraction.provider, "result": result,
                     "confirmed": bool(extraction.confirmed_at) or extraction.status == "confirmed",
                     "error": clean_text(extraction.error_message, *names.get(doc.owner_id, ())) or None})
    return runs, manual_entries


def _autobiography_runs():
    suggestions = {s.id: s.status for s in AutobiographySuggestion.query.all()}
    logs = AuditLog.query.filter(AuditLog.action.in_(
        ("autobiography.generate", "autobiography.assistant_rewrite", "autobiography.manual"))).all()
    runs, manual_entries = [], []
    for log in logs:
        when = _local(log.created_at)
        if log.action == "autobiography.manual":
            manual_entries.append(when)
            continue
        rewrite = log.action == "autobiography.assistant_rewrite"
        status = suggestions.get(log.target_id) if rewrite else None
        runs.append({"kind": "autobiography", "id": log.id, "when": when, "user_id": log.user_id,
                     "who": mask_user(log.user_id), "sub": "rewrite" if rewrite else "draft",
                     "provider": (log.detail_json or {}).get("provider") or "未記錄", "result": "ok",
                     "confirmed": status == "accepted", "suggestion_pending": status == "pending", "error": None})
    return runs, manual_entries


def _brochure_runs():
    tasks = AgentTask.query.filter_by(task_type="admission_extract").all()
    codes = {c for t in tasks if t.status == "succeeded" for c in ((t.result_json or {}).get("created") or [])}
    published = set()
    if codes:
        published = {c for (c,) in db.session.query(AdmissionProgram.program_code)
                     .filter(AdmissionProgram.program_code.in_(codes), AdmissionProgram.status == "published")}
    runs = []
    for task in tasks:
        created = set((task.result_json or {}).get("created") or [])
        result = "ok" if task.status == "succeeded" else "failed" if task.status == "failed" else "pending"
        runs.append({"kind": "brochure", "id": task.id, "when": _local(task.created_at), "user_id": None,
                     "who": "管理員", "provider": (task.result_json or {}).get("provider") or "未記錄",
                     "result": result, "confirmed": bool(published & created), "error": clean_text(task.error_message) or None,
                     "created": len(created)})
    return runs, []


# 功能 A-16、A-22、A-23、A-24｜共用程式
def all_runs():
    """全部 AI 執行（不分日期）＋各功能的轉人工時間點，新的在前。"""
    out, manual = {}, {}
    for key, loader in (("transcript", _transcript_runs), ("autobiography", _autobiography_runs), ("brochure", _brochure_runs)):
        runs, manual_entries = loader()
        out[key], manual[key] = runs, manual_entries
    return out, manual


def _in_range(when, start, end):
    return when is not None and start <= when.date() <= end


# 依種類與編號找出一筆 AI 執行紀錄
# 功能 A-24｜共用程式
def find_run(kind, run_id):
    runs, _manual = all_runs()
    return next((r for r in runs.get(kind, []) if r["id"] == run_id), None)


# ---------- 統計 ----------

def _price():
    cfg = current_app.config
    return float(cfg.get("AI_PRICE_IN_PER_M", DEFAULT_PRICE_IN)), float(cfg.get("AI_PRICE_OUT_PER_M", DEFAULT_PRICE_OUT))


# 功能 A-16、A-22、A-23｜共用程式
def price_for(provider):
    """某個模型（provider）的單價（輸入, 輸出）：設定檔 AI_PRICE_TABLE → 內建假設 → 本機不計費 → 預設單價。"""
    table = current_app.config.get("AI_PRICE_TABLE") or {}
    if provider in table:
        return tuple(float(x) for x in table[provider])
    if provider in BUILTIN_PRICES:
        return BUILTIN_PRICES[provider]
    if provider in LOCAL_PROVIDERS:
        return (0.0, 0.0)
    return _price()


def _eligible(run):
    """這次執行算不算「用了 AI 模型」（本機 OCR 不算；簡章只算成功的，失敗多半沒真的呼叫 AI）。"""
    if run["provider"] in OCR_ONLY:
        return False
    return run["result"] == "ok" if run["kind"] == "brochure" else run["result"] != "pending"


def _run_cost(run):
    tin, tout = TOKEN_ASSUMPTION[run["kind"]]
    price_in, price_out = price_for(run["provider"])
    return (tin * price_in + tout * price_out) / 1_000_000


def _model_info(provider):
    from app.services import ai_gateway
    info = ai_gateway.PROVIDERS.get(provider) or {}
    return info.get("label", provider), info.get("default_model", "")


# 功能 A-22｜共用程式
def cost_by_model(sections):
    """依實際使用的模型估算：每個模型幾次、估計費用（只算有用到 AI 的執行）。"""
    rows = {}
    for section in sections:
        for run in section["runs"]:
            if not _eligible(run):
                continue
            row = rows.setdefault(run["provider"], {"provider": run["provider"], "runs": 0, "cost_usd": 0.0})
            row["runs"] += 1
            row["cost_usd"] += _run_cost(run)
    out = []
    for provider, row in rows.items():
        label, model = _model_info(provider)
        price_in, price_out = price_for(provider)
        out.append({**row, "label": label, "model": model, "price_in": price_in, "price_out": price_out,
                    "local": (price_in, price_out) == (0.0, 0.0)})
    return sorted(out, key=lambda r: -r["cost_usd"])


# 功能 A-22｜共用程式
def what_if(sections):
    """假設區間內所有用到 AI 的執行都改用某個模型，大約各要多少錢；只比價格，不比品質。"""
    eligible = [run for section in sections for run in section["runs"] if _eligible(run)]
    rows = []
    for provider in WHAT_IF_MODELS:
        price_in, price_out = price_for(provider)
        cost = 0.0
        for run in eligible:
            tin, tout = TOKEN_ASSUMPTION[run["kind"]]
            cost += (tin * price_in + tout * price_out) / 1_000_000
        label, model = _model_info(provider)
        rows.append({"provider": provider, "label": label, "model": model, "cost_usd": cost, "runs": len(eligible),
                     "price_in": price_in, "price_out": price_out})
    low = min((r["cost_usd"] for r in rows), default=0)
    peak = max([r["cost_usd"] for r in rows] + [1e-9])
    tie = low >= max(r["cost_usd"] for r in rows) if rows else True
    for row in rows:
        # 全部一樣（例如都是 0）時不標「最省」，否則四個都寫最省，看起來像壞掉（設計評審 R4）
        row["cheapest"] = row["cost_usd"] == low and not tie
        row["share"] = round(100 * row["cost_usd"] / peak, 1)
    return rows


# 公開展示站沒有 AI 紀錄時，費用區全是 0、看起來像沒有這個功能（設計評審 R4）。
# 改顯示「示範試算」：用一學年的假設用量，讓管理員調人數就看得到各模型大約多少錢。數字都是假設值、不是帳單。
DEMO_SCENARIO = {
    "students": 200,                 # 全科五個年級約 200 人（可在頁面上改）
    "bio_per_student": 9,            # 每人 3 所志願 × （1 份草稿＋2 次改寫建議）
    "brochures": 80,                 # 每年要擷取的二技、插大簡章份數
}


# 功能 A-22｜共用程式
def demo_what_if():
    """示範試算：每個模型「每位學生」與「每年固定（簡章擷取）」各要多少錢，頁面上的人數欄位用這兩個數字即時算總額。"""
    bio_in, bio_out = TOKEN_ASSUMPTION["autobiography"]
    bro_in, bro_out = TOKEN_ASSUMPTION["brochure"]
    rows = []
    for provider in WHAT_IF_MODELS:
        price_in, price_out = price_for(provider)
        per_student = DEMO_SCENARIO["bio_per_student"] * (bio_in * price_in + bio_out * price_out) / 1_000_000
        fixed = DEMO_SCENARIO["brochures"] * (bro_in * price_in + bro_out * price_out) / 1_000_000
        label, model = _model_info(provider)
        rows.append({"provider": provider, "label": label, "model": model, "per_student": per_student,
                     "fixed": fixed, "total": per_student * DEMO_SCENARIO["students"] + fixed,
                     "local": (price_in, price_out) == (0.0, 0.0)})
    return rows


def _costed(run):
    """這次執行會不會花到 AI 錢：用了 AI 模型、而且該模型單價不是 0。"""
    return _eligible(run) and price_for(run["provider"]) != (0.0, 0.0)


def _segments(*items):
    return [{"css": css, "label": label, "count": count} for css, label, count in items]


def _section(key, runs, manual_count, days):
    total = len(runs)
    failed = sum(1 for r in runs if r["result"] == "failed")
    confirmed = sum(1 for r in runs if r["confirmed"])
    ok = sum(1 for r in runs if r["result"] == "ok")
    providers = {}
    for r in runs:
        providers[r["provider"]] = providers.get(r["provider"], 0) + 1
    costed = sum(1 for r in runs if _costed(r))
    section = {"key": key, "title": FEATURE_LABEL[key], "total": total, "ok": ok, "providers": providers,
               "confirmed": confirmed, "costed": costed,
               "cost_usd": sum(_run_cost(r) for r in runs if _costed(r)),
               "daily": {d: 0 for d in days}}
    for r in runs:
        section["daily"][r["when"].date()] = section["daily"].get(r["when"].date(), 0) + 1
    if key == "transcript":
        manual = failed + manual_count
        pending = sum(1 for r in runs if r["result"] == "ok" and not r["confirmed"])
        waiting = sum(1 for r in runs if r["result"] == "pending")
        section.update(
            note="辨識失敗時學生改用手動輸入；辨識結果要學生核對並確認才會生效。",
            failed=failed, manual=manual, pending=pending, success_rate=_rate(ok, total - waiting),
            segments=_segments(("done", "學生已確認", confirmed), ("wait", "等學生確認", pending),
                               ("fail", "失敗轉人工", failed), ("none", "辨識中", waiting)))
    elif key == "autobiography":
        drafts = sum(1 for r in runs if r["sub"] == "draft")
        rewrites = total - drafts
        section.update(
            note="AI 只擬草稿或給改寫建議；學生自己讀過、接受、存檔才算數。失敗次數目前沒有紀錄，所以算不出成功率。",
            failed=None, manual=manual_count, generated=drafts, rewrites=rewrites, success_rate=None,
            pending=sum(1 for r in runs if r.get("suggestion_pending")),
            segments=_segments(("use", "AI 草稿", drafts), ("alt", "AI 改寫建議", rewrites),
                               ("fail", "學生改手寫", manual_count)))
    else:
        pending = sum(1 for r in runs if r["result"] == "ok") - confirmed
        waiting = sum(1 for r in runs if r["result"] == "pending")
        section.update(
            note="擷取出來的只是「候選」校系；失敗要管理員手動建立，成功的要管理員核准才會給學生看。",
            failed=failed, manual=failed, pending=pending, success_rate=_rate(ok, total - waiting),
            segments=_segments(("done", "已核准", confirmed), ("wait", "等管理員核准", pending),
                               ("fail", "失敗轉人工", failed), ("none", "其他", waiting)))
    section["bar_total"] = sum(seg["count"] for seg in section["segments"])
    return section


def _rate(ok, done):
    return round(100 * ok / done) if done > 0 else None


# 功能 A-16、A-22、A-23｜共用程式
def summary(start=None, end=None):
    """回傳三個功能的統計（區間內）。預設近 30 天。每個功能多一個 `runs`（區間內的執行，新的在前）。"""
    end = end or today()
    start = start or end - timedelta(days=29)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    runs, manual = all_runs()
    sections = []
    for key, _label in FEATURES:
        in_range = sorted((r for r in runs[key] if _in_range(r["when"], start, end)), key=lambda r: (r["when"], r["id"]), reverse=True)
        manual_count = sum(1 for when in manual[key] if _in_range(when, start, end))
        section = _section(key, in_range, manual_count, days)
        section["runs"] = in_range
        section["recent"] = [{"when": r["when"], "who": r["who"], "provider": r["provider"],
                              "status": r["result"], "error": r["error"]} for r in in_range[:15]]
        sections.append(section)
    return sections


# 加總 AI 執行次數與估計費用
# 功能 A-22｜共用程式
def totals(sections):
    return {"count": sum(s["total"] for s in sections), "cost_usd": sum(s["cost_usd"] for s in sections),
            "costed": sum(s["costed"] for s in sections)}


# 算出每天的 AI 執行次數，畫趨勢圖用
# 功能 A-22｜共用程式
def daily_series(sections, start, end):
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    series = []
    for day in days:
        counts = {s["key"]: s["daily"].get(day, 0) for s in sections}
        series.append({"date": day, "counts": counts, "total": sum(counts.values())})
    return series


# 估算 AI 費用時用的單價與字數假設
# 功能 A-22｜共用程式
def cost_assumptions():
    price_in, price_out = _price()
    return {"price_in": price_in, "price_out": price_out,
            "tokens": {key: TOKEN_ASSUMPTION[key] for key, _label in FEATURES}}


# ---------- 篩選、清單 ----------

# 依功能、結果篩選 AI 執行紀錄
# 功能 A-22、A-23｜共用程式
def filter_runs(sections, feature=None, result=None):
    rows = []
    for s in sections:
        if feature and s["key"] != feature:
            continue
        rows.extend(s["runs"])
    if result:
        rows = [r for r in rows if r["result"] == result]
    return sorted(rows, key=lambda r: (r["when"], r["id"]), reverse=True)


# 算出每個篩選條件各有幾筆，顯示在篩選按鈕上
def filter_counts(sections):
    by_feature = {s["key"]: s["total"] for s in sections}
    all_rows = [r for s in sections for r in s["runs"]]
    by_result = {key: sum(1 for r in all_rows if r["result"] == key) for key in RESULT_LABEL}
    return by_feature, by_result, len(all_rows)


# ---------- 學校金鑰額度 ----------

# 今天學校 AI 次數用了多少、還剩多少
# 讀寫的資料表：AI 每日用量
# 功能 A-16、A-22｜共用程式
def quota_summary():
    limit = int(current_app.config.get("SCHOOL_AI_DAILY_LIMIT", 0) or 0)
    now = today()
    first = now - timedelta(days=6)
    rows = AiDailyUsage.query.filter(AiDailyUsage.key_kind == "school", AiDailyUsage.usage_date >= first).all()
    week = []
    for i in range(7):
        day = first + timedelta(days=i)
        day_rows = [r for r in rows if r.usage_date == day]
        week.append({"date": day, "total": sum(r.count for r in day_rows), "students": len([r for r in day_rows if r.count])})
    today_rows = sorted((r for r in rows if r.usage_date == now), key=lambda r: -r.count)
    return {
        "limit": limit, "unlimited": limit <= 0,
        "today_used": sum(r.count for r in today_rows), "today_students": len([r for r in today_rows if r.count]),
        "at_limit": len([r for r in today_rows if limit > 0 and r.count >= limit]),
        "week": week, "week_max": max([d["total"] for d in week] + [1]),
        "top": [{"who": mask_user(r.user_id), "count": r.count, "full": limit > 0 and r.count >= limit}
                for r in today_rows[:5] if r.count],
    }


# ---------- 匯出 ----------

CSV_HEADER = ["時間", "功能", "對象", "方式", "結果", "是否轉人工", "是否經人確認"]


# 把 AI 執行紀錄整理成 CSV 下載用的列
# 功能 A-23｜共用程式
def csv_rows(sections):
    rows = []
    for run in filter_runs(sections):
        confirmed = "是" if run["confirmed"] else ("等確認" if run["kind"] != "autobiography" or run.get("suggestion_pending") else "—")
        rows.append([run["when"].strftime("%Y-%m-%d %H:%M"), FEATURE_LABEL[run["kind"]], run["who"], run["provider"],
                     RESULT_LABEL[run["result"]], "是" if run["result"] == "failed" else "否", confirmed])
    return [[csv_safe(cell) for cell in row] for row in rows]


# ---------- 判讀 ----------

def _percent(part, whole):
    return round(100 * part / whole) if whole else 0


# 讀寫的資料表：AI 每日用量
# 功能 A-22｜共用程式
def insights(sections):
    """依數字產生判讀：看到什麼、建議去哪裡處理。level：danger／warn／info／ok。"""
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
                    "href": url_for("admin.agent_home"), "action": "升學管道與簡章 Agent"})
    if b["pending"]:
        out.append({"level": "warn", "title": f"{b['pending']} 批擷取出的候選校系等你核准",
                    "hint": "核准前學生看不到；請對照簡章原文確認加權與報名資格。",
                    "href": url_for("admin.programs"), "action": "二技升學校系"})
    quota = quota_summary()
    if quota["at_limit"]:
        out.append({"level": "warn", "title": f"今天有 {quota['at_limit']} 位學生用完學校 AI 額度（每人 {quota['limit']} 次）",
                    "hint": "額度用完的學生可貼自己的金鑰繼續用；若常用完，考慮調高 SCHOOL_AI_DAILY_LIMIT。", "href": None, "action": None})
    if not out:
        out.append({"level": "ok", "title": "目前沒有需要處理的異常", "hint": "三個 AI 功能都沒有失敗或等待確認的項目。",
                    "href": None, "action": None})
    return out
