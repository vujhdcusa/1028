"""列出系統全部功能（2026-12-01 使用者：先知道程式到底有多少功能，再在後端程式碼加功能編號）。

做法：從 Flask 的網址表讀出每一個網址，依網址開頭分成身分（學生、導師、科辦、管理員、共用），
「看得到的頁面」（GET）當一個功能，同一頁底下的送出動作（只收 POST 的網址）算進那個功能。
選單上的中文名稱從程式裡 `("名稱", url_for("端點"))` 的寫法抓；抓不到就用函式說明第一行。

用法（在專案根目錄）：
  .venv\\Scripts\\python.exe scripts\\list_features.py
輸出：docs/05_交接與專案管理/功能清單與編號_<今天>.md（只讀程式，不連資料庫、不改任何東西）
"""
import datetime
import inspect
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import create_app  # noqa: E402

ROLES = [  # (網址開頭, 編號字首, 中文)
    ("/student", "S", "學生"),
    ("/teacher", "T", "導師"),
    ("/staff", "F", "科辦（科主任、副主任、科助）"),
    ("/admin", "A", "系統管理員"),
]
COMMON = ("C", "共用與公開頁（登入、帳號、通知、行事曆、公告、小助手等）")
LABEL_RE = re.compile(r"""\(\s*["']([^"'\n]{2,24})["']\s*,\s*url_for\(\s*["']([A-Za-z_\.]+)["']""")


NAMES = {  # 選單、說明、頁面標題都抓不到時，人工補的名稱（2026-12-01 依網址與程式判斷）
    "/student/agent/proposals": "AI 建議清單", "/student/agent/proposals/<int:plan_id>": "AI 建議明細與採用",
    "/student/award-records/<int:document_id>/review": "獎懲匯入確認", "/student/discipline-records": "獎懲紀錄（懲處）",
    "/student/google/connect": "連接 Google 雲端硬碟", "/student/google/callback": "Google 雲端硬碟授權回來",
    "/student/photo/<int:grade>/<int:semester>": "學期照片",
    "/student/learning-profile/outputs/<int:output_id>/docx": "學習歷程下載 Word",
    "/student/learning-profile/documents/<int:document_id>/review": "上傳文件辨識結果確認",
    "/student/learning-profile/documents/<int:document_id>/source": "看上傳原檔",
    "/student/learning-profile/documents/<int:document_id>/courses/<int:course_index>/source": "看某科目在原檔的位置",
    "/student/portfolio/<int:portfolio_id>/analyze": "經歷 AI 分析", "/student/evidence/<int:evidence_id>": "看佐證檔",
    "/student/calendar/google/callback": "Google 行事曆授權回來", "/student/calendar/download": "下載行事曆檔",
    "/student/agent/runs/<int:task_id>": "AI 工作結果", "/student/agent/runs/<int:task_id>/progress": "AI 工作進度查詢",
    "/student/targets/<int:program_id>/package.docx": "備審資料下載 Word",
    "/student/autobiography/batch/<job_id>/status": "自傳批次產生進度查詢",
    "/teacher/students/<int:student_id>/attendance-records": "學生缺曠紀錄", "/teacher/term-review": "學期回顧",
    "/staff/announcements/new": "新增公告", "/staff/certificates/<int:cert_id>": "電子證明書明細",
    "/staff/forms/<int:item_id>": "表單明細與版本", "/staff/forms/versions/<int:version_id>/download": "下載表單某一版",
    "/staff/students/<int:student_id>": "學生個人資料（科辦）", "/staff/meeting/export.xlsx": "科務會議匯出 Excel",
    "/staff/term-review": "學期回顧（科辦）", "/admin/accounts/batch-students": "批次新增學生",
    "/admin/accounts/batch-students/sample.csv": "批次新增範例 CSV", "/admin/accounts/batch-students/sample.xlsx": "批次新增範例 Excel",
    "/admin/ai-runs/<kind>/<int:run_id>": "AI 執行紀錄明細", "/admin/schools/export/<kind>.csv": "學校資料匯出 CSV",
    "/admin/login-logs/<int:log_id>": "登入紀錄明細", "/admin/announcements/new": "新增公告（管理員）",
    "/admin": "管理員入口", "/admin/storage/google/callback": "Google 雲端儲存授權回來",
    "/account/password": "修改密碼", "/account/backup-email/verify/<token>": "備用信箱驗證",
    "/announcements/<int:announcement_id>": "公告內容", "/assistant/plans": "小助手建議清單",
    "/certificates/<int:cert_id>": "看電子證明書", "/forms/<int:item_id>/download": "下載表單",
    "/graduation/cases/<int:case_id>": "畢業審查案件", "/notifications": "通知",
    "/": "公開首頁", "/login": "登入", "/auth/google": "學校 Google 登入", "/auth/google/callback": "學校 Google 登入回來",
    "/dashboard/<role>": "依身分進首頁",
    "/student/learning-profile/documents/<int:document_id>/status": "辨識進度查詢",
    "/student/package-exclusions": "備審不放入的資料", "/teacher/class-overview.xlsx": "班級總覽匯出 Excel",
    "/teacher/documents/<int:document_id>/view": "看學生上傳原檔",
    "/teacher/students/<int:student_id>/autobiography/program/<int:program_id>": "從通知開學生自傳",
    "/staff/announcements/<int:announcement_id>/edit": "修改公告", "/staff/login": "教職員登入（舊網址）",
    "/admin/announcements/<int:announcement_id>/edit": "修改公告（管理員）", "/certificates/seal.png": "科章圖片",
    "/proposal-preview": "企劃預覽", "/calendar/<token>.ics": "行事曆訂閱檔",
}
SUPPORT_RE = re.compile(r"(callback|/progress$|/status$|download|\.docx$|\.csv$|\.xlsx$|\.png$|\.ics$|/source$"
                        r"|^/dashboard/|^/admin$|/verify/|^/staff/login$|/autobiography/program/)")


def kind_of(rule):
    """頁面：使用者會操作的功能；附屬：下載、授權回來、進度查詢、看原檔這類跟著主功能的網址。"""
    return "附屬" if SUPPORT_RE.search(rule) else "頁面"


def nav_labels():
    labels = {}
    for path in list((ROOT / "app").rglob("*.py")) + list((ROOT / "app" / "templates").rglob("*.html")):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for label, endpoint in LABEL_RE.findall(text):
            labels.setdefault(endpoint, label)
    return labels


def role_of(rule):
    for prefix, code, name in ROLES:
        if rule == prefix or rule.startswith(prefix + "/"):
            return code, name
    return COMMON


def page_title(fn):
    """沒有選單名稱也沒有說明時，從 render_template 的 title= 或模板的 <h1> 找頁名。"""
    try:
        source = inspect.getsource(fn)
    except (TypeError, OSError):
        return ""
    found = re.search(r"""title\s*=\s*["']([^"'\n]{2,30})["']""", source)
    if found:
        return found.group(1)
    for name in re.findall(r"""render_template\(\s*["']([^"']+\.html)["']""", source):
        path = ROOT / "app" / "templates" / name
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="ignore")
            h1 = re.search(r"<h1[^>]*>([^<{]{2,30})", text) or re.search(r"""title\s*=\s*["']([^"'\n]{2,30})["']""", text)
            if h1:
                return h1.group(1).strip()
    return ""


def describe(view):
    fn = inspect.unwrap(view)
    doc = (inspect.getdoc(fn) or "").strip().split("\n")[0]
    if not doc or "。" in doc[:20]:  # 說明是一句話不是名稱時，改用頁面標題
        doc = page_title(fn) or doc
    doc = re.sub(r"[（(]\d{4}-\d{2}-\d{2}[^）)]*[）)]", "", doc).strip("。 ")
    try:
        src = Path(inspect.getsourcefile(fn)).resolve().relative_to(ROOT).as_posix()
        line = inspect.getsourcelines(fn)[1]
    except (TypeError, OSError, ValueError):
        src, line = "", 0
    return doc, src, line


def main():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})
    labels = nav_labels()
    rules = [r for r in app.url_map.iter_rules() if r.endpoint != "static"]
    pages, actions = [], []
    for rule in rules:
        methods = rule.methods - {"HEAD", "OPTIONS"}
        doc, src, line = describe(app.view_functions[rule.endpoint])
        item = {"rule": rule.rule, "endpoint": rule.endpoint, "doc": doc, "src": src, "line": line,
                "label": labels.get(rule.endpoint, "") or NAMES.get(rule.rule, ""), "actions": [],
            "kind": kind_of(rule.rule)}
        (pages if "GET" in methods else actions).append(item)
    # 送出動作掛到「同一個程式檔、網址開頭最長相同」的頁面底下
    for act in actions:
        best, best_len = None, -1
        for page in pages:
            if page["src"] != act["src"]:
                continue
            common = os.path.commonprefix([page["rule"], act["rule"]])
            if len(common) > best_len:
                best, best_len = page, len(common)
        (best["actions"] if best else pages[0]["actions"]).append(act)

    groups = defaultdict(list)
    for page in pages:
        groups[role_of(page["rule"])].append(page)
    order = [(c, n) for _, c, n in ROLES] + [COMMON]

    today = datetime.date.today().isoformat()
    lines = [f"# 系統功能清單與編號（{today}，由 `scripts/list_features.py` 從程式產生）", "",
             "- 怎麼算：一個「看得到的頁面」算一個功能；同一頁底下的儲存、送出、刪除等動作算進那個功能（括號內是動作數）。",
             "- 編號：S 學生、T 導師、F 科辦、A 系統管理員、C 共用。前端、後端、資料庫共用同一個編號，用標籤分層（使用者 12-01 決定）："
             "畫面模板最上面 `{# 功能 S-06 匯入獎懲｜畫面 #}`、後端函式上方 `# 功能 S-06 匯入獎懲｜程式`、資料表定義上方 `# 功能 S-06、S-07｜資料表`。"
             "報告時在 Antigravity 按 Ctrl+Shift+F 搜尋「S-06」，三層一起列出。註解等走查、導師學生頁、學生自傳三個分支合併後再一次加。",
             "- 名稱：有選單名稱的用選單名稱，沒有的用程式函式說明；兩者都沒有的標「（待補說明）」。",
             f"- 總數：網址 {len(rules)} 個 = 頁面 {len(pages)} 個 + 送出動作 {len(actions)} 個。", "",
             "- 類型：「功能」是使用者會操作的頁面；「附屬」是下載檔、Google 授權回來、進度查詢、看原檔這類跟著主功能走的網址。", "",
             "| 身分 | 功能 | 附屬 | 送出動作 |", "| --- | --- | --- | --- |"]
    total = [0, 0, 0]
    for code, name in order:
        items = groups.get((code, name), [])
        main_n = sum(1 for p in items if p["kind"] == "頁面")
        acts = sum(len(p["actions"]) for p in items)
        total = [total[0] + main_n, total[1] + len(items) - main_n, total[2] + acts]
        lines.append(f"| {code} {name} | {main_n} | {len(items) - main_n} | {acts} |")
    lines.append(f"| 合計 | {total[0]} | {total[1]} | {total[2]} |")
    for code, name in order:
        items = sorted(groups.get((code, name), []), key=lambda p: (p["src"], p["line"]))
        if not items:
            continue
        lines += ["", f"## {code} {name}（{len(items)} 個頁面）", "",
                  "| 編號 | 功能 | 類型 | 網址 | 後端程式（檔案:行） | 送出動作 |", "| --- | --- | --- | --- | --- | --- |"]
        for index, page in enumerate(items, 1):
            title = (page["label"] or page["doc"] or "（待補說明）").replace("|", "／")
            if len(title) > 24:  # 說明太長只留冒號或逗號前的名稱
                title = re.split(r"[：；，,]", title)[0][:24]
            acts = "、".join(f"`{a['rule'].rsplit('/', 1)[-1]}`" for a in page["actions"])
            act_text = f"{len(page['actions'])}：{acts}" if page["actions"] else "0"
            lines.append(f"| {code}-{index:02d} | {title} | {'功能' if page['kind'] == '頁面' else '附屬'} "
                         f"| `{page['rule']}` | `{page['src']}:{page['line']}` | {act_text} |")
    out = ROOT / "docs" / "05_交接與專案管理" / f"功能清單與編號_{today}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out.relative_to(ROOT).as_posix(), len(rules), len(pages), len(actions))


if __name__ == "__main__":
    main()
