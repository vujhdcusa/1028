# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   A-44 規則與年度資料（/admin/upkeep）
# 掛在 admin_bp 上，網址在 /admin 底下。
import io
import json
from datetime import datetime

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for

from app.extensions import db
from app.models import User
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import audit_service, upkeep_files, upkeep_trial, upkeep_values
from app.services.gemini_client import AIUnavailable


def _known(kind, name):
    if kind not in upkeep_files.KINDS:
        abort(404)
    try:
        return upkeep_files.original(kind, name)
    except LookupError:
        abort(404)


# ┌ 規則與年度資料
# │ 這是什麼：每年會變的日期、門檻、網址、規則檔和資料檔，管理員自己改，不用改程式
# │ 網址：GET /admin/upkeep
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_upkeep.html
# │ 主要規則在：app/services/upkeep_values.py（日期、門檻、網址）、app/services/upkeep_files.py（規則檔、資料檔）
# 功能 A-44 規則與年度資料｜程式
@admin_bp.get("/admin/upkeep")
@role_required("admin")
def upkeep_page():
    # 顯示畫面：app/templates/admin_upkeep.html
    return render_template("admin_upkeep.html", user=get_current_user(), files=upkeep_files.entries(),
                           dates=[(kind, label, upkeep_values.exam_dates(kind)) for kind, label in upkeep_values.DATE_LABELS.items()],
                           rules=upkeep_values.certificate_rules(), default_rule=upkeep_values.CERTIFICATE_DEFAULT,
                           urls=upkeep_values.urls())


# ┌ 送出動作：存日期、證照門檻或網址（屬於「規則與年度資料」頁）
# │ 網址：POST /admin/upkeep/value/<what>/<key>；誰能用：系統管理員
# │ 讀寫的資料表：系統設定（SystemSetting）、操作稽核紀錄（AuditLog）
# 功能 A-44 規則與年度資料｜程式（送出動作）
@admin_bp.post("/admin/upkeep/value/<any(dates, certificate, url):what>/<key>")
@role_required("admin")
def upkeep_value(what, key):
    actor = get_current_user()
    try:
        if what == "dates":
            done = f"已改成 {upkeep_values.save_dates(key, request.form, actor)} 學年度的日期，學生首頁和行事曆跟著換。"
        elif what == "url":
            upkeep_values.save_url(key, request.form.get("url"), actor)
            done = f"「{upkeep_values.URLS[key][0]}」的網址已更新。"
        elif key == "save":
            rule = upkeep_values.save_certificate_rule(request.form, actor)
            done = f"{rule['from']} 學年度起入學的學生改用新門檻，之前入學的不變。"
        elif key.isdigit():
            upkeep_values.remove_certificate_rule(int(key), actor)
            done = f"已拿掉 {key} 學年度起的規定，那些學生改用前一條。"
        else:
            abort(404)
    except LookupError:
        abort(404)
    except upkeep_values.ValueProblem as exc:
        db.session.rollback()
        flash(f"沒有存：{exc}。", "error")
    else:
        db.session.commit()
        flash(done)
    # 12-28 R-04：存完回到頁首，不跳到下面的區塊——成功或失敗的訊息在頁首，跳下去就看不到有沒有存成功
    return redirect(url_for("admin.upkeep_page"))


def _history(kind, name):
    """版本紀錄加上「誰改的」和可以換成臺灣時間的時間。"""
    rows = upkeep_files.history(kind, name)
    names = {user.id: user.display_name or user.username
             for user in User.query.filter(User.id.in_({row.get("by") for row in rows if row.get("by")}))} if rows else {}
    out = []
    for row in rows:
        try:
            when = datetime.fromisoformat(row["at"])
        except (KeyError, TypeError, ValueError):
            when = None
        out.append({**row, "when": when, "by_name": names.get(row.get("by"), "（帳號已不在）" if row.get("by") else "")})
    return out


def _editor(kind, name, content, **extra):
    current = upkeep_files.text(kind, name)
    # 顯示畫面：app/templates/admin_upkeep_file.html
    history = _history(kind, name)
    numbers = sorted(row["no"] for row in history)
    previous_of = {number: ([0] + numbers)[index] for index, number in enumerate(numbers)}      # 每一版的前一版；第一個的前一版是原版
    return render_template("admin_upkeep_file.html", user=get_current_user(), kind=kind, name=name, content=content,
                           previous_of=previous_of,
                           group=upkeep_files.KINDS[kind][0], title=upkeep_files.title_of(kind, name, current),
                           active=upkeep_files.active(kind, name), history=history,
                           trial_mode=upkeep_trial.mode(kind, name), max_text=upkeep_files.MAX_TEXT,
                           max_sample=upkeep_trial.MAX_SAMPLE, **extra)


# ┌ 改一份規則或文件
# │ 網址：GET /admin/upkeep/file/<kind>/<name>；誰能用：系統管理員
# │ 畫面檔：app/templates/admin_upkeep_file.html
# │ 主要規則在：app/services/upkeep_files.py 的 check()、save()、restore()；試跑在 app/services/upkeep_trial.py
# 功能 A-44 規則與年度資料｜程式（改一份規則或文件）
@admin_bp.get("/admin/upkeep/file/<kind>/<name>")
@role_required("admin")
def upkeep_file(kind, name):
    _known(kind, name)
    extra = {}
    older, newer = request.args.get("a", type=int), request.args.get("b", type=int)
    if older is not None and newer is not None and kind != "data":      # 版本紀錄的「和上一版比」「和現在用的比」
        try:
            extra = {"compared": (older, newer), "comparison": upkeep_files.compare(kind, name, older, newer)}
        except (LookupError, OSError):
            abort(404)
    return _editor(kind, name, "" if kind == "data" else upkeep_files.text(kind, name), **extra)


def _uploaded_data():
    """年度資料檔：只收 .json，空檔、不是文字的檔都擋。"""
    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        raise upkeep_files.UpkeepError("請選一個檔案")
    if not uploaded.filename.lower().endswith(".json"):
        raise upkeep_files.UpkeepError("只收 .json 檔，請先按「下載現在用的檔」，照同樣格式改好再上傳")
    raw = uploaded.read(upkeep_files.MAX_DATA + 1)
    if not raw:
        raise upkeep_files.UpkeepError("這個檔案是空的")
    if len(raw) > upkeep_files.MAX_DATA:
        raise upkeep_files.UpkeepError("檔案太大，上限 3 MB")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise upkeep_files.UpkeepError("檔案不是 UTF-8 文字檔，請另存成 UTF-8 再上傳") from None


# ┌ 送出動作：看差異、試跑、存成新版本（屬於「改一份規則或文件」頁）
# │ 網址：POST /admin/upkeep/file/<kind>/<name>；誰能用：系統管理員
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）；內容存在 instance/upkeep/，不覆蓋程式附的原版
# 功能 A-44 規則與年度資料｜程式（送出動作）
@admin_bp.post("/admin/upkeep/file/<kind>/<name>")
@role_required("admin")
def upkeep_file_save(kind, name):
    _known(kind, name)
    action, content, extra = request.form.get("action"), request.form.get("content", ""), {}
    try:
        if kind == "data":
            content = _uploaded_data()
        if action == "save":
            number = upkeep_files.save(kind, name, content, get_current_user(), request.form.get("note"),
                                       request.form.get("based_on", type=int))
            audit_service.record(get_current_user(), "upkeep.file.save", "upkeep_file", None,
                                 detail={"kind": kind, "name": name, "version": number})
            db.session.commit()
            flash(f"已存成第 {number} 版，現在開始用這一版。")
            return redirect(url_for("admin.upkeep_file", kind=kind, name=name))
        problems = upkeep_files.check(kind, name, upkeep_files.clean(content))
        extra = {"checked": True, "problems": problems, "difference": upkeep_files.difference(kind, name, content)}
        if action == "trial" and not problems:
            sample = request.form.get("sample", "")
            extra["sample"] = sample
            if upkeep_trial.mode(kind, name) == "ai":
                answer, provider = upkeep_trial.run_ai(name, content, sample, current_app.config.get("UPKEEP_TRIAL_AI"))
                extra.update(answer=json.dumps(answer, ensure_ascii=False, indent=2), provider=provider)
            elif upkeep_trial.mode(kind, name) == "ask":
                extra["found"] = upkeep_trial.ask(name, content, sample)
            elif upkeep_trial.mode(kind, name) == "toc":
                extra["toc_program"], extra["toc_rows"] = upkeep_trial.toc(name, content, sample)
    except upkeep_files.UpkeepError as exc:
        extra["error"] = str(exc)
        extra.setdefault("sample", request.form.get("sample", ""))
    except AIUnavailable as exc:
        extra["error"] = f"AI 現在不能用，沒有試跑：{str(exc)[:150]}"
    return _editor(kind, name, "" if kind == "data" else content, **extra), 400 if extra.get("error") else 200


# ┌ 送出動作：改回某一版，0 是程式附的原版（屬於「改一份規則或文件」頁）
# │ 網址：POST /admin/upkeep/file/<kind>/<name>/restore/<number>；誰能用：系統管理員
# 功能 A-44 規則與年度資料｜程式（送出動作）
@admin_bp.post("/admin/upkeep/file/<kind>/<name>/restore/<int:number>")
@role_required("admin")
def upkeep_file_restore(kind, name, number):
    _known(kind, name)
    try:
        upkeep_files.restore(kind, name, number)
    except (LookupError, OSError):
        abort(404)
    audit_service.record(get_current_user(), "upkeep.file.restore", "upkeep_file", None,
                         detail={"kind": kind, "name": name, "version": number})
    db.session.commit()
    flash("已改回程式附的原版。" if number == 0 else f"已改回第 {number} 版。")
    return redirect(url_for("admin.upkeep_file", kind=kind, name=name))


# ┌ 下載某一版的內容（屬於「改一份規則或文件」頁）
# │ 網址：GET /admin/upkeep/file/<kind>/<name>/download/<number>；誰能用：系統管理員
# 功能 A-44 規則與年度資料｜程式（下載）
@admin_bp.get("/admin/upkeep/file/<kind>/<name>/download/<int:number>")
@role_required("admin")
def upkeep_file_download(kind, name, number):
    _known(kind, name)
    try:
        content = upkeep_files.version_text(kind, name, number)
    except (LookupError, OSError):
        abort(404)
    suffix = {"data": "json", "links": "txt"}.get(kind, "md")
    return send_file(io.BytesIO(content.encode("utf-8")), as_attachment=True, mimetype="application/octet-stream",
                     download_name=f"{name}_v{number}.{suffix}")
