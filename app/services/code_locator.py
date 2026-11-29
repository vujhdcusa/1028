"""顯示程式位置（2026-11-29 使用者確認；指導老師 11-26、11-27 建議：口試可能被要求現場改小地方）。

只有系統管理員登入時，每一頁右下角多一個「程式位置」開關；打開後列出這一頁實際用到的
畫面模板、路由函式（檔案與行號）、主要樣式檔，點一下複製完整路徑。不提供網頁上直接改程式。
學生、導師、科辦完全看不到，HTML 也不輸出（base.html 只在 code_locator_info() 有值時才引入）。

資料來源都在執行當下取得：
- 畫面模板：Flask 的 before_render_template 訊號（主模板），加上 code_map 解析出的部分模板。
- 路由函式：request.endpoint → app.view_functions → 原始檔與行號。
- 樣式檔：code_map 從模板與部分模板裡的 url_for('static', ...) 找出來的 css／js。
"""
import inspect
import os

from flask import current_app, g, request, session
from flask.signals import before_render_template

from app.services import code_map

_G_KEY = "_code_locator_templates"


def _remember_template(sender, template, context, **extra):
    """每次 render_template 前記下主模板名稱（部分模板不會觸發這個訊號，另外從 code_map 找）。"""
    try:
        names = g.setdefault(_G_KEY, [])
    except RuntimeError:  # 沒有應用程式環境（例如離線產生文件）時不記
        return
    if template.name and template.name not in names:
        names.append(template.name)


def _is_admin():
    """以登入者本人判斷，不看模板變數 user（有些頁面沒傳 user，或傳的是別人）。"""
    user_id = session.get("user_id")
    if not user_id:
        return False
    if g.get("_code_locator_admin") is None:
        from app.routes.main import get_current_user
        user = get_current_user()
        g._code_locator_admin = bool(user and user.role == "admin")
    return g._code_locator_admin


def _paths(relative, root):
    return {"rel": relative, "abs": os.path.normpath(os.path.join(root, relative))}


def info():
    """管理員才回傳這一頁的程式位置；其他人回傳 None。"""
    if not _is_admin():
        return None
    app = current_app._get_current_object()
    root = os.path.dirname(app.root_path)
    template_dir = os.path.join(app.root_path, "templates")
    result = {"endpoint": request.endpoint or "", "url": request.path, "views": [], "templates": [],
              "partials": [], "css": [], "js": []}

    func = app.view_functions.get(request.endpoint) if request.endpoint else None
    if func is not None:
        func = inspect.unwrap(func)
        try:
            source = inspect.getsourcefile(func)
            _, line = inspect.getsourcelines(func)
            rel = os.path.relpath(source, root).replace("\\", "/")
            result["views"].append({**_paths(rel, root), "name": func.__name__, "line": line})
        except (OSError, TypeError):
            pass

    partials, css, js = set(), set(), set()
    for name in g.get(_G_KEY, []):
        result["templates"].append(_paths(f"app/templates/{name}", root))
        _, assets, t_partials = code_map._template_info(template_dir, name)
        partials |= t_partials
        css |= {a for a in assets if a.startswith("css/")}
        js |= {a for a in assets if a.startswith("js/")}
    partials.discard("partials/code_locator.html")
    result["partials"] = [_paths(f"app/templates/{name}", root) for name in sorted(partials)]
    result["css"] = [_paths(f"app/static/{name}", root) for name in sorted(css)]
    result["js"] = [_paths(f"app/static/{name}", root) for name in sorted(js)
                    if name != "js/code-locator.js"]
    # 每頁都有的外框（base.html 引入）：管理員頁用教職員外框，顏色、側欄、表格大多在這幾個檔改
    result["shell"] = [_paths(rel, root) for rel in SHELL_FILES]
    return result


SHELL_FILES = ("app/templates/base.html", "app/static/css/design-system.css",
               "app/static/css/student-v2/staff.css", "app/static/css/staff-shell.css")


def init_app(app):
    before_render_template.connect(_remember_template, app)
    app.context_processor(lambda: {"code_locator_info": info})
