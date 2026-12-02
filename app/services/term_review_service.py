"""學期回顧草稿（2026-11-25）：導師看自己班、科主任看全科，由彙總數字產生「整體概況、與上學期比較、
需要關心的群體、改善建議」。

資料安全（專題規則第 8 條）：
- 送外部 AI 的只有一份白名單內的匿名整數（人數），沒有姓名、學號、帳號、電子郵件、自由文字，也沒有缺曠。
  缺曠偏高的人數只在本機算、只顯示在畫面，不進送出的內容。
- 範圍少於 5 人不送外部 AI（避免從人數反推個人），改用規則產生。
- 送出前掃一次內容、AI 回傳後再掃一次，發現任何學生姓名、學號、帳號、電子郵件就丟掉 AI 結果，改用規則。
- AI 沒啟用、失敗或回傳不合格時，用規則產生同格式草稿；每一步都記在執行紀錄。
- 草稿只是輔助：每條改善建議要選負責人與期限、按「確認成立」才生效，「不採用」也留紀錄；歷史不刪除。
"""
from datetime import date, datetime, timedelta, timezone

from app.extensions import db
from app.models import TermReview, TermReviewSuggestion, User
from app.services import audit_service, input_guard, graduation_check_service as check, staff_roles, target_preferences
from app.services.gemini_client import AIUnavailable
from app.services.teacher_scope import students_for_teacher

MIN_AI_GROUP = 5
MAX_SUGGESTIONS = 4
# 送去外部 AI 的欄位白名單；缺曠偏高（absence_high）刻意不在裡面
AI_FIELDS = ("students", "grad_met", "grad_gap", "cert_have", "review_base", "review_done", "returned", "no_target",
             "alerts")
LABELS = {
    "students": "在學學生人數", "grad_met": "畢業門檻已達成人數", "grad_gap": "畢業門檻有缺口人數",
    "cert_have": "已有證照人數", "review_base": "有目標校系人數", "review_done": "備審已通過導師確認人數",
    "returned": "備審被退回人數", "no_target": "還沒設定目標校系人數", "alerts": "預警人數",
}
# 與上學期比較時，數字變多算「好」還是「壞」
BETTER_WHEN_UP = {"grad_met": True, "cert_have": True, "review_done": True, "grad_gap": False, "returned": False,
                  "no_target": False, "alerts": False, "students": None, "review_base": None}
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "overview": {"type": "STRING"},
        "comparison": {"type": "STRING"},
        "suggestions": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "text": {"type": "STRING"}, "reason": {"type": "STRING"}}, "required": ["text", "reason"]}},
    },
    "required": ["overview", "comparison", "suggestions"],
}
DISCLAIMER = "草稿僅供參考，數字來自系統目前的資料；每條建議要由你選負責人與期限並按「確認成立」才生效。"


# 功能 F-28、T-23｜共用程式
class DecisionError(ValueError):
    """決定建議時資料不完整或已經決定過；訊息直接給使用者看。"""


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def tw_time(value):
    """資料庫存的是 UTC，畫面一律顯示台灣時間。"""
    return (value + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") if value else ""


def _pct(part, whole):
    return round(part * 100 / whole) if whole else 0


# 功能 F-28、T-23｜共用程式
def term_label(today):
    year, half = check.academic_term(today)
    return f"{year} 學年度{half}學期"


# ---------- 範圍與數字 ----------

# 讀寫的資料表：導師班級關係、學生基本資料、使用者帳號、使用者身分組
# 功能 F-28、T-23｜共用程式
def scope_for(viewer):
    """回傳 {key, label, students}；只有導師與科主任能產生回顧。"""
    if viewer.role == "teacher":
        students = students_for_teacher(viewer)
        classes = sorted({s.student_profile.class_name for s in students if s.student_profile and s.student_profile.class_name})
        return {"key": f"teacher:{viewer.id}", "label": "我帶的班級" + (f"（{'、'.join(classes)}）" if classes else ""),
                "students": students}
    if staff_roles.is_chief(viewer):
        from app.models import StudentProfile
        students = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                    .filter(User.role == "student", User.is_active.is_(True), StudentProfile.admission_year.isnot(None))
                    .order_by(StudentProfile.student_no).all())
        return {"key": "dept", "label": "全科", "students": students}
    raise PermissionError("只有導師與科主任可以產生學期回顧")


# 讀寫的資料表：招生規則版本、缺曠學期合計、證照成果、課程規劃版本、課程與成績紀錄、備審審查紀錄、原始文件、學生升學目標……
# 功能 F-28、T-23｜共用程式
def collect(scope, today):
    """彙總數字（整數）與各班人數；缺曠偏高只在本機計算。"""
    from app.services import meeting_stats
    active_ids = target_preferences.current_program_ids()
    stats = dict.fromkeys(AI_FIELDS, 0)
    stats["absence_high"] = 0
    for student in scope["students"]:
        item = meeting_stats._facts(student, active_ids)
        stats["students"] += 1
        stats["grad_met"] += item["grad"] == "met"
        stats["grad_gap"] += item["grad"] == "gap"
        stats["cert_have"] += item["certs"] > 0
        stats["review_base"] += bool(item["has_targets"])
        stats["review_done"] += bool(item["has_targets"] and item["review_done"])
        stats["returned"] += bool(item["returned"])
        stats["no_target"] += not item["has_targets"]
        stats["alerts"] += bool([r for r in item["reasons"] if r != meeting_stats.REASON_ABSENCE])
        stats["absence_high"] += meeting_stats.REASON_ABSENCE in item["reasons"]
    return {"stats": {k: int(v) for k, v in stats.items()}, "today": today}


# 讀寫的資料表：學期回顧
# 功能 F-28、T-23｜共用程式
def previous_review(scope_key, label):
    """同範圍、不同學期的最近一份回顧，拿來比較。"""
    return (TermReview.query.filter(TermReview.scope_key == scope_key, TermReview.term_label != label)
            .order_by(TermReview.created_at.desc(), TermReview.id.desc()).first())


# 功能 F-28、T-23｜共用程式
def comparison_rows(current, previous):
    rows = []
    for key in AI_FIELDS:
        now, before = current.get(key, 0), previous.get(key)
        if before is None:
            continue
        delta = now - before
        better = BETTER_WHEN_UP.get(key)
        trend = "same" if delta == 0 or better is None else ("better" if (delta > 0) == better else "worse")
        rows.append({"key": key, "label": LABELS[key], "previous": before, "current": now, "delta": delta, "trend": trend})
    return rows


# ---------- 規則產生 ----------

# 功能 F-28、T-23｜共用程式
def groups_of(stats):
    """需要關心的群體：只寫人數與依據，不列任何人。"""
    total = stats["students"]
    items = [
        ("畢業門檻有缺口", stats["grad_gap"], "依畢業檢核，至少一個項目還有缺口"),
        ("備審被退回", stats["returned"], "導師退回後還沒重新送審"),
        ("缺曠合計偏高", stats["absence_high"], "最近一學期缺曠合計達提醒門檻（只在本機計算，不送外部 AI）"),
        ("還沒有已確認證照", total - stats["cert_have"], "沒有任何一張已確認的證照"),
        ("還沒設定目標校系", stats["no_target"], "尚未選擇二技目標校系"),
    ]
    return [{"label": label, "count": int(count), "basis": basis} for label, count, basis in items if count > 0]


# 功能 F-28、T-23｜共用程式
def rule_overview(stats):
    total = stats["students"]
    if not total:
        return "這個範圍目前沒有在學學生，沒有資料可整理。"
    text = (f"共 {total} 位在學學生：畢業門檻已達成 {stats['grad_met']} 人（{_pct(stats['grad_met'], total)}%）、"
            f"有缺口 {stats['grad_gap']} 人；已有證照 {stats['cert_have']} 人（{_pct(stats['cert_have'], total)}%）。")
    if stats["review_base"]:
        text += f"有目標校系的 {stats['review_base']} 人中，備審已通過導師確認 {stats['review_done']} 人，被退回 {stats['returned']} 人。"
    else:
        text += "目前還沒有人設定目標校系。"
    text += f"預警人數 {stats['alerts']} 人（不含缺曠）。"
    return text


# 功能 F-28、T-23｜共用程式
def rule_comparison(rows, previous_term):
    if previous_term is None:
        return "還沒有上學期的回顧可以比較；下學期再產生一份，就會看到各項數字的增減。"
    moved = [r for r in rows if r["delta"]]
    if not moved:
        return f"與 {previous_term} 相比，各項人數沒有變動。"
    parts = [f"{r['label']}{'增加' if r['delta'] > 0 else '減少'} {abs(r['delta'])} 人" for r in moved]
    return f"與 {previous_term} 相比：" + "；".join(parts) + "。"


# 功能 F-28、T-23｜共用程式
def rule_suggestions(stats):
    total = stats["students"]
    out = []
    if stats["grad_gap"]:
        out.append({"text": f"約談畢業門檻有缺口的 {stats['grad_gap']} 位學生，確認補修或重修計畫",
                    "reason": f"全部 {total} 人中有 {stats['grad_gap']} 人（{_pct(stats['grad_gap'], total)}%）畢業門檻有缺口"})
    if stats["returned"]:
        out.append({"text": f"追蹤 {stats['returned']} 位備審被退回的學生，約定重新送審日期",
                    "reason": f"被退回 {stats['returned']} 人，尚未重新送審"})
    if stats["absence_high"]:
        out.append({"text": f"了解 {stats['absence_high']} 位缺曠合計偏高學生的狀況，必要時轉介輔導",
                    "reason": "缺曠合計達提醒門檻（只在本機計算）"})
    if total and stats["cert_have"] < total:
        out.append({"text": f"安排證照輔導或考照資訊說明，協助 {total - stats['cert_have']} 位尚無證照的學生",
                    "reason": f"證照取得率 {_pct(stats['cert_have'], total)}%"})
    if stats["no_target"]:
        out.append({"text": f"提醒 {stats['no_target']} 位還沒設定目標校系的學生到系統選擇",
                    "reason": f"{stats['no_target']} 人尚未設定目標校系"})
    if not out:
        out.append({"text": "維持目前的輔導節奏，下學期再回顧", "reason": "目前沒有需要特別處理的群體"})
    return out[:MAX_SUGGESTIONS]


# ---------- 送 AI 前後的檢查 ----------

# 功能 F-28、T-23｜共用程式
def ai_payload(stats, previous_stats):
    """唯一會送出去的資料：白名單欄位的整數。"""
    pick = lambda data: {k: int(data[k]) for k in AI_FIELDS if data and k in data}  # noqa: E731
    return {"current": pick(stats), "previous": pick(previous_stats) if previous_stats else None}


# 功能 F-28、T-23｜共用程式
def build_prompt(payload, label, term, previous_term):
    lines = [f"以下是{label}在{term}的匿名彙總人數，沒有任何個人資料。"]
    lines += [f"- {LABELS[k]}：{v}" for k, v in payload["current"].items()]
    if payload["previous"]:
        lines.append(f"上一次回顧（{previous_term}）的人數：")
        lines += [f"- {LABELS[k]}：{v}" for k, v in payload["previous"].items()]
    lines.append("請用正體中文寫：overview（整體概況，兩三句）、comparison（與上學期比較，兩三句；沒有上學期資料就說明還不能比較）、"
                 f"suggestions（最多 {MAX_SUGGESTIONS} 條改善建議，每條有 text 與 reason，reason 要引用上面的人數）。"
                 "不要推測個別學生，不要寫任何姓名或學號。")
    return "\n".join(lines)


def _secrets(students):
    values = set()
    for student in students:
        profile = student.student_profile
        for value in (student.display_name, student.username, student.email, profile.student_no if profile else None):
            if value and len(str(value).strip()) >= 2:
                values.add(str(value).strip())
    return values


# 功能 F-28、T-23｜共用程式
def leaks(text, students):
    return any(secret in text for secret in _secrets(students))


def _clean_ai(result, students):
    """檢查 AI 回傳：格式、長度、沒有學生個資；不合格回傳 None。"""
    try:
        overview = str(result["overview"]).strip()[:600]
        comparison = str(result["comparison"]).strip()[:600]
        items = []
        for item in list(result["suggestions"])[:MAX_SUGGESTIONS]:
            text, reason = str(item["text"]).strip()[:300], str(item.get("reason", "")).strip()[:300]
            if text:
                items.append({"text": text, "reason": reason})
    except (KeyError, TypeError, AttributeError):
        return None
    if not overview or not items:
        return None
    if leaks(" ".join([overview, comparison] + [i["text"] + i["reason"] for i in items]), students):
        return None
    return {"overview": overview, "comparison": comparison or "AI 沒有提供比較說明。", "suggestions": items}


# ---------- 產生草稿 ----------

# 讀寫的資料表：招生規則版本、缺曠學期合計、操作稽核紀錄、導師班級關係、證照成果、課程規劃版本、課程與成績紀錄、備審審查紀錄……
# 功能 F-28、T-23｜共用程式
def generate(viewer, today=None, ai_call=None, ai_ready=None):
    """產生並存下一份草稿。ai_call(prompt, schema) 回傳 (結果, 供應商)；測試傳假物件。"""
    today = check.check_today() if today is None else today
    scope = scope_for(viewer)
    students = scope["students"]
    term = term_label(today)
    log = []

    def step(name, status, detail):
        log.append({"time": datetime.now().strftime("%H:%M:%S"), "name": name, "status": status, "detail": detail})

    facts = collect(scope, today)
    stats = facts["stats"]
    step("讀取彙總數據", "ok", f"在本機彙總 {stats['students']} 位學生的人數（姓名、學號、缺曠明細都不進入草稿）。")
    previous = previous_review(scope["key"], term)
    prev_stats = previous.stats_json if previous else None
    rows = comparison_rows(stats, prev_stats) if prev_stats else []
    prev_term = previous.term_label if previous else None
    step("與上學期比較", "ok" if previous else "skipped",
         f"和 {prev_term} 的回顧比較，共 {len(rows)} 項。" if previous else "還沒有上學期的回顧，略過比較。")

    if ai_call is None:
        from app.services import ai_gateway
        ready = ai_gateway.ready("term_review") if ai_ready is None else ai_ready
        ai_call = ai_gateway.generate_json  # 關閉時 ready("term_review") 已是 False，不會呼叫
    else:
        ready = True if ai_ready is None else ai_ready

    ai_result, provider = None, None
    payload = ai_payload(stats, prev_stats)
    prompt = build_prompt(payload, scope["label"], term, prev_term)
    if not ready:
        step("呼叫外部 AI", "skipped", "管理員未啟用外部 AI，改用規則產生。")
    elif stats["students"] < MIN_AI_GROUP:
        step("呼叫外部 AI", "skipped", f"範圍內學生少於 {MIN_AI_GROUP} 人，不送外部 AI，改用規則產生。")
    elif leaks(prompt, students):
        step("去識別檢查", "failed", "送出內容檢查到疑似個資，已攔下，改用規則產生。")
    else:
        step("去識別檢查", "ok", f"送出內容只有 {len(payload['current'])} 項匿名人數，沒有姓名、學號、自由文字或缺曠。")
        try:
            raw, provider = ai_call(prompt, SCHEMA)
            ai_result = _clean_ai(raw, students)
            if ai_result is None:
                step("呼叫外部 AI", "failed", "AI 回傳的格式不合或含有個資，已丟棄，改用規則產生。")
                provider = None
            else:
                step("呼叫外部 AI", "ok", f"由 {provider} 產生文字；數字與群體仍由本機計算。")
        except AIUnavailable as error:
            step("呼叫外部 AI", "failed", f"AI 無法使用（{str(error)[:120]}），改用規則產生。")
            provider = None
        except Exception:  # noqa: BLE001  任何失敗都不能讓使用者拿不到草稿
            step("呼叫外部 AI", "failed", "AI 執行時發生錯誤，改用規則產生。")
            provider = None

    suggestions = ai_result["suggestions"] if ai_result else rule_suggestions(stats)
    content = {
        "overview": ai_result["overview"] if ai_result else rule_overview(stats),
        "comparison": ai_result["comparison"] if ai_result else rule_comparison(rows, prev_term),
        "comparison_rows": rows, "previous_term": prev_term,
        "groups": groups_of(stats),
        "suggestions_note": DISCLAIMER,
    }
    mode = "ai" if ai_result else "rule"
    if mode == "rule":
        step("規則產生草稿", "ok", "依固定規則與本機數字產生整體概況、比較與改善建議。")
    step("儲存草稿", "ok", f"產生 {len(suggestions)} 條改善建議，全部等待你選負責人與期限。")

    review = TermReview(scope_key=scope["key"], scope_label=scope["label"], term_label=term, created_by_id=viewer.id,
                        mode=mode, provider=provider, stats_json=stats, content_json=content, run_log_json=log)
    for index, item in enumerate(suggestions):
        review.suggestions.append(TermReviewSuggestion(position=index, text=item["text"], reason=item["reason"]))
    db.session.add(review)
    db.session.flush()
    audit_service.record(viewer, "term_review.generate", "term_review", review.id,
                         {"scope": scope["key"], "term": term, "mode": mode, "provider": provider,
                          "students": stats["students"]})
    db.session.commit()
    return review


# ---------- 決定建議 ----------

# 列出這位使用者可以看的學期回顧
# 讀寫的資料表：導師班級關係、學生基本資料、學期回顧、使用者帳號、使用者身分組
# 功能 F-28、T-23｜共用程式
def reviews_for(viewer, limit=10):
    scope = scope_for(viewer)
    return (TermReview.query.filter_by(scope_key=scope["key"])
            .order_by(TermReview.created_at.desc(), TermReview.id.desc()).limit(limit).all())


# 讀寫的資料表：使用者帳號
# 功能 F-28、T-23｜共用程式
def owner_choices(viewer):
    """可選的負責人：啟用中的導師與科辦（不含學生）；自己排第一個。
    11-26 走查：改善建議是約談學生、提醒補資料，系統管理員只管帳號與設定，不列進來（管理員自己看時仍列自己）。"""
    rows = (User.query.filter(User.role.in_(("teacher", "staff")), User.is_active.is_(True))
            .order_by(User.role, User.display_name).all())
    others = [u for u in rows if u.id != viewer.id]
    return [viewer, *others] if viewer.is_active else others


# 處理學期回顧裡的建議（採用、略過、指派負責人）
# 讀寫的資料表：操作稽核紀錄、導師班級關係、學生基本資料、系統設定、學期回顧建議、使用者帳號、使用者身分組
# 功能 F-28、T-23｜共用程式
def decide(viewer, suggestion_id, action, owner_id=None, due=None, today=None):
    row = db.session.get(TermReviewSuggestion, suggestion_id)
    if row is None:
        raise DecisionError("找不到這條建議。")
    if row.review.scope_key != scope_for(viewer)["key"]:
        raise PermissionError("這份回顧不是你的範圍")
    if row.status != "pending":
        raise DecisionError("這條建議已經決定過了，不能再改。")
    today = check.check_today() if today is None else today
    if action == "confirm":
        owner = db.session.get(User, owner_id) if owner_id else None
        if owner is None or owner.role == "student" or not owner.is_active:
            raise DecisionError("請先選負責人。")
        if due is None:
            raise DecisionError("請先選期限。")
        if due < today:
            raise DecisionError("期限不能早於今天。")
        row.status, row.owner_id, row.due_date = "confirmed", owner.id, due
        detail = {"owner_id": owner.id, "due": due.isoformat()}
    elif action == "reject":
        row.status = "rejected"
        detail = {}
    else:
        raise DecisionError("不認得這個動作。")
    row.decided_by_id, row.decided_at = viewer.id, _now()
    audit_service.record(viewer, f"term_review.{action}", "term_review_suggestion", row.id, detail)
    db.session.commit()
    return row


# 功能 F-28、T-23｜共用程式
def parse_date(text):
    """期限：空白就是不設。12-01 防呆：格式錯以前會默默變成「沒有期限」，現在改成提示；也不收 9999 年。"""
    try:
        return input_guard.parse_upcoming(text, "期限")  # 12-01 使用者：期限不能是已經過去的日子
    except ValueError as error:
        raise DecisionError(str(error)) from None
