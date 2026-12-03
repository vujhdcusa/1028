"""系統管理員「系統維護」（2026-12-01 使用者決定先做三塊；第四塊自訂選單與頁面不做）。

1. 維護中開關：見 app/services/maintenance.py。
2. 貼網址找程式：貼上任何一頁的網址（公開網址或本機網址都可，只看路徑），列出後端函式、畫面模板、樣式與程式檔、功能編號。
   只讀程式，不能在網頁上改程式。
3. 功能總覽：全部功能的編號、名稱、誰能用、類型、後端位置；可依身分篩選、關鍵字搜尋。
"""

# 【這個檔案有哪些功能】報告時在 Antigravity 按 Ctrl+Shift+F 搜尋編號（例如 S-06）就能找到畫面、程式、資料表三層。
#   A-25 系統維護（/admin/maintenance）
# 每個函式上方都有「┌ … 現場要改的話」說明：先看那段，再照著改。
import inspect
import os
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from werkzeug.exceptions import MethodNotAllowed, NotFound
from werkzeug.routing import RequestRedirect

from app.extensions import db
from app.routes.main import get_current_user, role_required
from app.services import code_map, feature_catalog, maintenance, staff_accounts

admin_maintenance_bp = Blueprint("admin_maintenance", __name__)
SHELL_PARTIALS = ("partials/nav.html", "partials/staff_shell.html")  # 每頁共用的頂端列與側欄


def _catalog():
    """功能目錄要讀全部程式檔，每個程式程序只算一次。"""
    app = current_app._get_current_object()
    cached = app.extensions.get("feature_catalog")
    if cached is None:
        cached = feature_catalog.build(app)
        app.extensions["feature_catalog"] = cached
    return cached


def _path_of(pasted):
    """貼上的東西可能是完整網址、只有路徑、或多了空白；只取路徑。"""
    text = (pasted or "").strip()
    if not text:
        return ""
    if "://" not in text and not text.startswith("/"):
        text = "/" + text
    return urlsplit(text).path or "/"


def locate(pasted):
    """網址 → {path, endpoint, code, title, view, templates, partials, css, js}；找不到回傳 None。"""
    path = _path_of(pasted)
    if not path:
        return None
    # 12-01 深度實測第 6 項：貼別的網站的網址（例如 google.com）不要當成本系統的首頁
    host = (urlsplit(pasted.strip()).hostname or "") if "://" in pasted else ""
    own_hosts = {"localhost", "127.0.0.1", "::1", (request.host or "").rsplit(":", 1)[0]}
    if host and host not in own_hosts and path == "/":  # 公開網址（ngrok）和本機網址不同，只有路徑的才比對得出來
        return None
    app = current_app._get_current_object()
    adapter = app.url_map.bind("localhost")
    endpoint = None
    if "<" in path:  # 12-02 深度測試：功能總覽的「後端程式」連結帶規則本身（例如 /admin/schools/<int:school_id>）
        endpoint = next((r.endpoint for r in app.url_map.iter_rules() if r.rule == path), None)
    for method in (() if endpoint else ("GET", "POST")):
        try:
            endpoint, _ = adapter.match(path, method=method)
            break
        except RequestRedirect as redirect_to:  # 少了結尾斜線之類，跟著轉一次
            try:
                endpoint, _ = adapter.match(urlsplit(redirect_to.new_url).path, method=method)
                break
            except (NotFound, MethodNotAllowed, RequestRedirect):
                continue
        except (NotFound, MethodNotAllowed):
            continue
    if not endpoint or endpoint == "static":
        return None
    root = os.path.dirname(app.root_path)
    template_dir = os.path.join(app.root_path, "templates")
    func = inspect.unwrap(app.view_functions[endpoint])
    result = {"path": path, "endpoint": endpoint, "view": None, "templates": [], "partials": [], "css": [], "js": []}
    try:
        source_file = inspect.getsourcefile(func)
        line = inspect.getsourcelines(func)[1]
        rel = os.path.relpath(source_file, root).replace("\\", "/")
        result["view"] = {"rel": rel, "abs": os.path.normpath(source_file), "name": func.__name__, "line": line}
        source = inspect.getsource(func)
    except (OSError, TypeError):
        source = ""
    partials, assets = set(), set()
    # 12-01 深度實測第 6 項：自傳頁、成績單確認頁的畫面是輔助函式產生的，原本只列得出後端程式
    for name in code_map.view_templates(func):
        result["templates"].append(_file(root, f"app/templates/{name}"))
        _, found_assets, found_partials = code_map._template_info(template_dir, name)
        partials |= found_partials
        assets |= found_assets
    # 每頁都有的選單外框（頂端列、側欄）另外收起來，先列這一頁自己的檔案，現場才找得快
    shared_partials, shared_assets = set(), set()
    for name in SHELL_PARTIALS:
        _, found_assets, found_partials = code_map._template_info(template_dir, name)
        shared_partials |= found_partials | {name}
        shared_assets |= found_assets
    own_assets = assets - shared_assets
    result["partials"] = [_file(root, f"app/templates/{name}") for name in sorted(partials - shared_partials)]
    result["css"] = [_file(root, f"app/static/{name}") for name in sorted(own_assets) if name.startswith("css/")]
    result["js"] = [_file(root, f"app/static/{name}") for name in sorted(own_assets) if name.startswith("js/")]
    result["shared"] = ([_file(root, f"app/templates/{name}") for name in sorted(partials & shared_partials)]
                        + [_file(root, f"app/static/{name}") for name in sorted(assets & shared_assets)])
    page = next((p for p in _catalog()["pages"] if p["endpoint"] == endpoint), None)
    if page is None:  # 只收送出的網址：找它掛在哪一個功能底下
        rule = next((r.rule for r in app.url_map.iter_rules() if r.endpoint == endpoint), "")
        page = next((p for p in _catalog()["pages"] if rule in p["actions"]), None)
    result["code"] = page["code"] if page else ""
    result["title"] = page["title"] if page else ""
    return result


def _file(root, rel):
    return {"rel": rel, "abs": os.path.normpath(os.path.join(root, rel))}


# 12-03 使用者：系統維護（切換維護中、貼網址找程式、功能總覽）只給最高管理員，一般管理員沒有這個功能
def _top_admin_only():
    if not staff_accounts.is_primary_admin(get_current_user()):
        # 沒有權限，顯示錯誤（403）；引號裡是錯誤頁上的說明文字
        abort(403, description="系統維護只有最高管理員可以使用。")


# ┌ 系統維護
# │ 這是什麼：使用者打開就會看到的頁面
# │ 網址：GET /admin/maintenance
# │ 誰能用：最高管理員（@role_required 之外，函式第一行 _top_admin_only() 再擋一般管理員）
# │ 畫面檔：app/templates/admin_maintenance.html
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/code_map.py 的 _template_info()、app/services/code_map.py 的 view_templates()、app/services/feature_catalog.py 的 build()、app/services/filter_guard.py 的 reconcile()、app/services/maintenance.py 的 is_on()
# │ 現場要改的話：
# │   ・改畫面上的字、按鈕、排版 → 打開 app/templates/admin_maintenance.html，直接改中文字（{{ }}、{% %} 裡的英文不要動）
# │   ・要多顯示或少顯示一項資料 → 改本函式最後 render_template(...) 括號裡傳給畫面的變數
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-25 系統維護｜程式
@admin_maintenance_bp.get("/admin/maintenance")
@role_required("admin")
def page():
    _top_admin_only()
    catalog = _catalog()
    role = request.args.get("role", "").strip().upper()
    keyword = request.args.get("q", "").strip()
    pasted = request.args.get("url", "").strip()
    # 12-02 篩選連動：分類是上層、搜尋是下層。分類旁的數字改成「符合目前搜尋的頁面數」（原本只算功能頁、也不管搜尋，
    # 數字和點進去的筆數對不起來），0 個的分類不列；網址帶了不存在的分類就改回全部並說明。
    # 搜尋改成不分大小寫、比對編號／名稱／網址的一部分，和瀏覽器端即時篩選同一套規則。
    from app.services import filter_guard
    word = keyword.lower()

    def _hit(p):
        return not word or word in f"{p['code']} {p['title']} {p['rule']}".lower()

    role, note = filter_guard.reconcile(role, {prefix for prefix, _name, _items in catalog["groups"]}, label="分類")
    if note:
        # 畫面上方跳出的提示訊息：要改字就改引號裡的中文
        flash(note, "warning")
    counts = [(prefix, name, sum(1 for p in items if _hit(p))) for prefix, name, items in catalog["groups"]]
    rows = [p for p in catalog["pages"] if (not role or p["code"].startswith(role + "-")) and _hit(p)]
    role_name = next((name.split("（")[0] for prefix, name, _n in counts if prefix == role), "")
    elsewhere = sum(n for _prefix, _name, n in counts)
    # 12-02 使用者：審核用電腦展示，第一屏只放狀態、切換與最近的維護紀錄
    from app.models import AuditLog
    recent = (AuditLog.query.filter_by(action=maintenance.ACTION)
              .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(5).all())
    # 顯示畫面：app/templates/admin_maintenance.html
    return render_template("admin_maintenance.html", user=get_current_user(), on=maintenance.is_on(), recent=recent,
                           rows=rows, counts=counts, role=role, keyword=keyword, pasted=pasted,
                           role_name=role_name, elsewhere=elsewhere,
                           found=locate(pasted) if pasted else None, total=len(catalog["pages"]),
                           saved=request.args.get("saved"))


# ┌ 送出動作：處理頁面送出的資料（屬於「系統維護」頁面上的按鈕或表單；函式名 switch）
# │ 這是什麼：使用者在頁面上按下按鈕、送出表單後，由這個函式處理，處理完通常會跳回頁面
# │ 網址：POST /admin/maintenance/switch
# │ 誰能用：最高管理員（@role_required 之外，函式第一行 _top_admin_only() 再擋一般管理員）
# │ 讀寫的資料表：操作稽核紀錄（AuditLog）、系統設定（SystemSetting）
# │ 主要規則在：app/services/maintenance.py 的 save()
# │ 現場要改的話：
# │   ・改判斷規則、計算方式 → 改上面「主要規則在」那個服務函式（app/services/）
# │   ・改按下後的檢查或存檔方式 → 改本函式內容；flash(...) 引號裡是畫面上方跳出的提示文字
# │   ・改處理完跳到哪一頁 → 改 redirect(url_for("…")) 括號裡的頁面名稱
# │   ・改誰能用 → 改 @role_required(...) 括號裡的身分（student 學生、teacher 導師、staff 科辦、admin 管理員）
# │   ・改完存檔，重新整理網頁就能看到（畫面檔立即生效；.py 程式檔要重新啟動系統）
# 功能 A-25 系統維護｜程式（送出動作）
@admin_maintenance_bp.post("/admin/maintenance/switch")
@role_required("admin")
def switch():
    _top_admin_only()
    on = request.form.get("on")
    if on not in ("0", "1"):
        # 送來的資料格式不對，顯示錯誤（400）
        abort(400)
    maintenance.save(on == "1", get_current_user())
    # 到這一行才真的存進資料庫（前面都只是準備）
    db.session.commit()
    # 處理完跳到「系統維護」（A-25）
    return redirect(url_for("admin_maintenance.page", saved="on" if on == "1" else "off"))
