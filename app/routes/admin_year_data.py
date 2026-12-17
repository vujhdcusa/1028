# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   A-43 年度資料檢查（/admin/year-data）
# 掛在 admin_bp 上，網址在 /admin 底下。
from flask import abort, flash, redirect, render_template, request, url_for

from app.extensions import db
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import admission_year, year_data


# ┌ 年度資料檢查
# │ 這是什麼：每年可能要換的資料現在是哪一年、誰處理、去哪裡改；過期的排最前面
# │ 網址：GET /admin/year-data
# │ 誰能用：系統管理員（看上面的 @role_required）
# │ 畫面檔：app/templates/admin_year_data.html
# │ 主要規則在：app/services/year_data.py 的 items()
# │ 現場要改的話：
# │   ・改畫面上的字 → 打開 app/templates/admin_year_data.html
# │   ・多列一項資料、改幾月算過期 → 改 app/services/year_data.py
# 功能 A-43 年度資料檢查｜程式
@admin_bp.get("/admin/year-data")
@role_required("admin")
def year_data_page():
    rows = year_data.items()
    groups = [(code, label, [row for row in rows if row["state"] == code]) for code, label in year_data.STATES]
    # 顯示畫面：app/templates/admin_year_data.html
    return render_template("admin_year_data.html", user=get_current_user(), groups=groups,
                           years=admission_year.overview(), active_year=admission_year.active(),
                           entry_year=admission_year.entry_year())


# ┌ 送出動作：按「一鍵更新」，五個招生管道和各校指定表件自動一個接一個查完（屬於「年度資料檢查」頁）
# │ 網址：POST /admin/year-data/school-year/update；誰能用：系統管理員
# │ 讀寫的資料表：AI 代理工作、操作稽核紀錄；查到的都是待核准，學生還看不到
# │ 主要規則在：app/services/agent_dispatch.py 的 start()
# 功能 A-43 年度資料檢查｜程式（送出動作）
@admin_bp.post("/admin/year-data/school-year/update")
@role_required("admin")
def school_year_update():
    from app.services import agent_dispatch
    from app.services.ai_gateway import ready
    back = redirect(url_for("admin.year_data_page", _anchor="school-year"))
    try:
        year = admission_year.parse(request.form.get("year"))
    except admission_year.YearProblem as problem:
        flash(str(problem), "error")
        return back
    if not any(row["year"] == year for row in admission_year.overview()):
        flash(f"清單裡沒有 {year} 學年度，請先加入清單。", "error")
        return back
    if not ready("admission_agent"):
        flash("AI 沒有開啟，請先到「AI 設定」啟用。", "error")
        return back
    if agent_dispatch.start(get_current_user(), agent_dispatch.YEAR_KEYS, year, use_conditions=False) is None:
        flash("上一批還在查，等它做完再按。", "error")
        return back
    return redirect(url_for("admin.agent_org_page", _anchor="org-progress"))


# ┌ 送出動作：按「全站改用這一年」或「加入清單」（屬於「年度資料檢查」頁最上面的「現在用哪一個學年度」）
# │ 網址：POST /admin/year-data/school-year/switch、POST /admin/year-data/school-year/add
# │ 誰能用：系統管理員；讀寫的資料表：系統設定、招生規則版本、學生升學目標與跟著校系走的資料、操作稽核紀錄
# │ 主要規則在：app/services/admission_year.py 的 switch()、add()
# 功能 A-43 年度資料檢查｜程式（送出動作）
@admin_bp.post("/admin/year-data/school-year/<any(switch, add):action>")
@role_required("admin")
def school_year_save(action):
    try:
        year = admission_year.parse(request.form.get("year"))
        if action == "add":
            new = admission_year.add(year, get_current_user())
            message = (f"已加入 {year} 學年度。先到「升學管道與簡章 Agent」更新這一年的資料，準備好再切換。"
                       if new else f"清單裡已經有 {year} 學年度。")
        else:
            done = admission_year.switch(year, get_current_user())
            message = f"全站已改用 {year} 學年度的簡章。"
            if done["imported"]:
                message += f"補進 {done['imported']} 個校系。"
            if done["moved"]:
                message += f"學生選的 {done['moved']} 筆校系已換成這一年的同一個系。"
            if done["kept"]:
                message += f"有 {done['kept']} 筆在這一年找不到同一個系，先保留並標成舊學年度。"
    except admission_year.YearProblem as problem:
        db.session.rollback()
        flash(str(problem), "error")
    else:
        db.session.commit()
        flash(message)
    return redirect(url_for("admin.year_data_page", _anchor="school-year"))


# ┌ 送出動作：按「核對過了」或「取消核對」（屬於「年度資料檢查」頁）
# │ 網址：POST /admin/year-data/<key>/confirm、POST /admin/year-data/<key>/undo
# │ 誰能用：系統管理員；讀寫的資料表：系統設定（SystemSetting）、操作稽核紀錄（AuditLog）
# 功能 A-43 年度資料檢查｜程式（送出動作）
@admin_bp.post("/admin/year-data/<key>/<any(confirm, undo):action>")
@role_required("admin")
def year_data_confirm(key, action):
    try:
        item = year_data.set_confirmed(key, get_current_user(), action == "confirm")
    except LookupError:
        abort(404)
    except ValueError as exc:
        abort(400, description=str(exc))
    db.session.commit()
    flash(f"「{item['name']}」{'已記下今年核對過了' if action == 'confirm' else '改回還沒核對'}。")
    return redirect(url_for("admin.year_data_page"))
