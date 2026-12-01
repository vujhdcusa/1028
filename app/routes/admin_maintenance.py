"""系統管理員「系統維護」（2026-12-01 使用者決定先做三塊；第四塊自訂選單與頁面不做）。

1. 維護中開關：見 app/services/maintenance.py。
2. 貼網址找程式：貼上任何一頁的網址（公開網址或本機網址都可，只看路徑），列出後端函式、畫面模板、樣式與程式檔、功能編號。
   只讀程式，不能在網頁上改程式。
3. 功能總覽：全部功能的編號、名稱、誰能用、類型、後端位置；可依身分篩選、關鍵字搜尋。
"""
import inspect
import os
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from werkzeug.exceptions import MethodNotAllowed, NotFound
from werkzeug.routing import RequestRedirect

from app.extensions import db
from app.routes.main import get_current_user, role_required
from app.services import code_map, feature_catalog, maintenance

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
    for method in ("GET", "POST"):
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


@admin_maintenance_bp.get("/admin/maintenance")
@role_required("admin")
def page():
    catalog = _catalog()
    role = request.args.get("role", "").strip().upper()
    keyword = request.args.get("q", "").strip()
    pasted = request.args.get("url", "").strip()
    rows = [p for p in catalog["pages"]
            if (not role or p["code"].startswith(role + "-"))
            and (not keyword or keyword in p["title"] or keyword in p["rule"] or keyword.upper() == p["code"])]
    counts = [(prefix, name, sum(1 for p in items if p["kind"] == "功能")) for prefix, name, items in catalog["groups"]]
    # 12-02 使用者：審核用電腦展示，第一屏只放狀態、切換與最近的維護紀錄
    from app.models import AuditLog
    recent = (AuditLog.query.filter_by(action=maintenance.ACTION)
              .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(5).all())
    return render_template("admin_maintenance.html", user=get_current_user(), on=maintenance.is_on(), recent=recent,
                           rows=rows, counts=counts, role=role, keyword=keyword, pasted=pasted,
                           found=locate(pasted) if pasted else None, total=len(catalog["pages"]),
                           saved=request.args.get("saved"))


@admin_maintenance_bp.post("/admin/maintenance/switch")
@role_required("admin")
def switch():
    on = request.form.get("on")
    if on not in ("0", "1"):
        abort(400)
    maintenance.save(on == "1", get_current_user())
    db.session.commit()
    return redirect(url_for("admin_maintenance.page", saved="on" if on == "1" else "off"))
