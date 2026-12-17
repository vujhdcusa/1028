# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號就能找到畫面、程式、資料表三層。
#   A-43 年度資料檢查（/admin/year-data）
# 掛在 admin_bp 上，網址在 /admin 底下。
from flask import abort, flash, redirect, render_template, url_for

from app.extensions import db
from app.routes.admin import admin_bp
from app.routes.main import get_current_user, role_required
from app.services import year_data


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
    return render_template("admin_year_data.html", user=get_current_user(), groups=groups)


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
