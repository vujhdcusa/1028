"""頁面 ↔ 程式檔對照（2026-11-26 指導老師：口試可能要求現場改程式，要知道每一頁在哪個檔案改）。

從 Flask 的網址表自動整理：每個網址 → 路由函式（檔案與行號）→ 畫面模板 → 模板用到的樣式檔與程式檔。
只讀程式碼，不碰資料庫；由 scripts/build_page_map.py 匯出成文件（管理員頁面版使用者 11-26 決定先不做）。
"""
import inspect
import os
import re

RENDER = re.compile(r'render_template\(\s*"([^"]+\.html)"')
TITLE = re.compile(r"{%\s*block title\s*%}(.*?){%\s*endblock", re.S)
STATIC = re.compile(r"filename=['\"]((?:css|js)/[^'\"]+)['\"]")
HELPER_CALL = re.compile(r"\b(_[a-z]\w*)\(")
EXTENDS_OR_INCLUDE =re.compile(r"{%\s*(?:extends|include|from|import)\s+['\"]([^'\"]+\.html)['\"]")

AREAS = (("/admin", "系統管理員"), ("/teacher", "班導師"), ("/staff", "科辦（科主任、科助）"), ("/student", "學生"))


def _area(rule):
    for prefix, label in AREAS:
        if rule.startswith(prefix):
            return label
    return "共用"


def _relative(path, root):
    return os.path.relpath(path, root).replace("\\", "/")


def _template_info(template_dir, name, seen=None):
    """模板的標題、它（含引入的部分模板）用到的樣式檔與程式檔、引入的部分模板。"""
    seen = seen if seen is not None else set()
    path = os.path.join(template_dir, name)
    if name in seen or not os.path.isfile(path):
        return None, set(), set()
    seen.add(name)
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    match = TITLE.search(text)
    title = re.sub(r"{[{%].*?[}%]}", "", match.group(1)).split("｜")[0].strip() if match else ""
    assets = set(STATIC.findall(text))
    partials = set()
    for child in EXTENDS_OR_INCLUDE.findall(text):
        if child == "base.html":
            continue  # 每頁都有的外框，不列
        partials.add(child)
        _, child_assets, child_partials = _template_info(template_dir, child, seen)
        assets |= child_assets
        partials |= child_partials
    return title, assets, partials


# 功能 A-25｜共用程式
def view_templates(func):
    """一個路由函式會用到的畫面模板。函式本身沒有直接寫 render_template 時，往同一個檔案的輔助函式找一層
    （例如自傳頁的 _render_autobiography、成績單確認頁的 _render_learning_profile_review）。"""
    func = inspect.unwrap(func)
    try:
        body = inspect.getsource(func)
    except (OSError, TypeError):
        return []
    templates = RENDER.findall(body)
    if not templates:
        module = inspect.getmodule(func)
        for helper in dict.fromkeys(HELPER_CALL.findall(body)):
            target = getattr(module, helper, None)
            if callable(target):
                try:
                    templates += RENDER.findall(inspect.getsource(inspect.unwrap(target)))
                except (OSError, TypeError):
                    pass
    return list(dict.fromkeys(templates))


def build(app):
    """回傳 [{area, url, methods, endpoint, view, templates, title, partials, css, js}]，依區域與網址排序。"""
    root = os.path.dirname(app.root_path)
    template_dir = os.path.join(app.root_path, "templates")
    rows = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static" or rule.endpoint.startswith("debugtoolbar"):
            continue
        func = app.view_functions.get(rule.endpoint)
        if func is None:
            continue
        func = inspect.unwrap(func)
        try:
            source_file = inspect.getsourcefile(func)
            lines, start = inspect.getsourcelines(func)
        except (OSError, TypeError):
            continue
        body = "".join(lines)
        templates = list(dict.fromkeys(RENDER.findall(body)))
        if not templates:  # 透過同一個檔案裡的輔助函式產生畫面（例如 _render_record_form），往下找一層
            module = inspect.getmodule(func)
            for helper in dict.fromkeys(HELPER_CALL.findall(body)):
                target = getattr(module, helper, None)
                if callable(target):
                    try:
                        templates += RENDER.findall(inspect.getsource(inspect.unwrap(target)))
                    except (OSError, TypeError):
                        pass
            templates = list(dict.fromkeys(templates))
        title, css, js, partials = "", set(), set(), set()
        for name in templates:
            t_title, assets, t_partials = _template_info(template_dir, name)
            title = title or (t_title or "")
            partials |= t_partials
            css |= {a for a in assets if a.startswith("css/")}
            js |= {a for a in assets if a.startswith("js/")}
        rows.append({
            "area": _area(rule.rule),
            "url": rule.rule,
            "methods": sorted(m for m in rule.methods if m in ("GET", "POST")),
            "endpoint": rule.endpoint,
            "view": f"{_relative(source_file, root)}:{start}",
            "templates": [f"app/templates/{name}" for name in templates],
            "title": title,
            "partials": sorted(f"app/templates/{name}" for name in partials),
            "css": sorted(f"app/static/{name}" for name in css),
            "js": sorted(f"app/static/{name}" for name in js),
        })
    order = {label: index for index, (_, label) in enumerate(AREAS)}
    rows.sort(key=lambda row: (order.get(row["area"], 99), row["url"]))
    return rows


def pages(app):
    """只留「看得到的頁面」：GET 而且有畫面模板。"""
    return [row for row in build(app) if "GET" in row["methods"] and row["templates"]]


def to_markdown(app):
    rows = pages(app)
    out = ["# 頁面與程式檔對照表", "",
           "> 由 `scripts/build_page_map.py` 自動產生，改了程式後重跑就會更新。",
           "> 要改一頁：先看「畫面模板」改文字與版面；按鈕送出後的處理看「路由」；顏色、大小看「樣式檔」。",
           "> 行號是路由函式開始的那一行。有些頁面透過共用函式產生畫面，模板可能列不全，請以實際檔案為準。", ""]
    area = None
    for row in rows:
        if row["area"] != area:
            area = row["area"]
            out += ["", f"## {area}", "", "| 頁面 | 網址 | 路由（檔案:行） | 畫面模板 | 樣式檔／程式檔 |", "| --- | --- | --- | --- | --- |"]
        assets = "<br>".join(row["css"] + row["js"]) or "—"
        templates = "<br>".join(row["templates"])
        out.append(f"| {row['title'] or row['endpoint']} | `{row['url']}` | `{row['view']}` | {templates} | {assets} |")
    out += ["", f"共 {len(rows)} 個頁面。", ""]
    return "\n".join(out)
