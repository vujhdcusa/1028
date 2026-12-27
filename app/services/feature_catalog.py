"""系統功能目錄（2026-12-01）：從 Flask 網址表整理出全部功能、編號、後端位置。

給兩個地方共用：
- `scripts/list_features.py` 產生《功能清單與編號》文件。
- 系統管理員「系統維護 → 功能總覽」頁與「貼網址找程式」。

編號規則（使用者 12-01 決定）：S 學生、T 導師、F 科辦、A 系統管理員、C 共用；畫面、程式、資料表三層用同一個編號。
後端函式上方已經寫了 `# 功能 S-06 …` 註解的，沿用註解裡的編號（之後新增網址不會讓舊編號跑掉）；
還沒寫註解的，依「檔案、行號」順序接在後面編。只讀程式，不碰資料庫。
"""
import inspect
import os
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE_RE = re.compile(r"功能\s*([STFAC])-(\d{2,3})")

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
    "/staff/credential-classes/export.xlsx": "各班證照張數匯出 Excel",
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
# 12-01 深度實測第 6、18 項：自動抓到的名稱不像名稱（英文、半句話、日期）的頁面，人工指定；這裡的名稱最優先
TITLE_FIXES = {
    "/student/autobiography": "寫自傳", "/student/autobiography/batch": "批次生成自傳草稿",
    "/student/autobiography/versions": "自傳版本紀錄", "/student/autobiography-images/<int:student_id>/<image_id>": "自傳裡的圖片",
    "/student/learning-profile/documents/<int:document_id>/processing": "上傳文件辨識中",
    "/student/learning-profile/documents/<int:document_id>/preview": "辨識中的第一頁縮圖",
    "/student/learning-profile/documents/<int:document_id>/view": "確認頁旁的上傳原檔",
    "/student/learning-profile/documents/<int:document_id>/credentials/<int:analysis_index>/fields/<field_key>/source": "證照欄位預覽圖",
    "/student/ai-data": "AI 會用到的資料", "/student/portfolio": "活動與經歷", "/student/portfolio/<int:portfolio_id>/edit": "修改經歷",
    "/student/portfolio/<int:portfolio_id>/summarize": "經歷 AI 整理", "/student/evidence/<int:evidence_id>/view": "看佐證檔（直接顯示）",
    "/student/targets": "目標校系", "/student/targets/<int:program_id>/package.zip": "備審資料打包 ZIP",
    "/student/internship-resume/uploads/<int:upload_id>/view": "看上傳的實習履歷",
    "/student/internship-resume/uploads/<int:upload_id>/page/<int:number>": "上傳履歷的單頁圖",
    "/student/internship-resume/uploads/<int:upload_id>/inline": "上傳履歷直接顯示",
    "/student/internship-resume/uploads/<int:upload_id>": "下載上傳的實習履歷",
    "/student/internship-resume/absence/saved": "履歷帶入缺曠合計",
    "/student/package-uploads/<int:upload_id>/view": "看上傳的備審",
    "/student/package-uploads/<int:upload_id>/page/<int:number>": "上傳備審的單頁圖",
    "/student/package-uploads/<int:upload_id>/inline": "上傳備審直接顯示",
    "/student/package-uploads/<int:upload_id>": "下載上傳的備審",
    "/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/view": "看學生上傳的備審",
    "/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/page/<int:number>": "學生上傳備審的單頁圖",
    "/teacher/students/<int:student_id>/package-uploads/<int:upload_id>/inline": "學生上傳備審直接顯示",
    "/teacher/students/<int:student_id>/package-uploads/<int:upload_id>": "下載學生上傳的備審",
    "/staff/students/<int:student_id>/package-uploads/<int:upload_id>/view": "看學生上傳的備審（科主任）",
    "/staff/students/<int:student_id>/package-uploads/<int:upload_id>/page/<int:number>": "學生上傳備審的單頁圖（科主任）",
    "/staff/students/<int:student_id>/package-uploads/<int:upload_id>/inline": "學生上傳備審直接顯示（科主任）",
    "/staff/students/<int:student_id>/package-uploads/<int:upload_id>": "下載學生上傳的備審（科主任）",
    "/student/portfolio-view/<int:program_id>": "備審 A4 預覽",
    "/teacher/students/<int:student_id>": "學生個人資料（導師）", "/teacher/evidence/<int:evidence_id>/view": "看學生佐證檔",
    "/teacher/students/<int:student_id>/internship-resume": "看學生實習履歷",
    "/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/view": "看學生上傳的實習履歷",
    "/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/page/<int:number>": "學生上傳履歷的單頁圖",
    "/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>/inline": "學生上傳履歷直接顯示",
    "/teacher/students/<int:student_id>/internship-resume/uploads/<int:upload_id>": "下載學生上傳的實習履歷",
    "/teacher/students/<int:student_id>/autobiography/<int:output_id>/edit": "審閱學生自傳",
    "/teacher/students/<int:student_id>/autobiography/<int:output_id>/portfolio": "看學生備審 A4",
    "/teacher/students/<int:student_id>/autobiography/versions/<int:program_id>": "學生自傳版本紀錄",
    "/teacher/autobiography/review/<student_identifier>": "審閱學生自傳（用學號開）",
    "/staff/certificates/print": "整批列印電子獎狀", "/staff/certificates/<int:cert_id>/source": "核准前對照獎懲原始檔",
    "/staff/documents/<int:document_id>/view": "看學生上傳原檔（科辦）",
    "/admin/ai-runs.csv": "AI 執行紀錄匯出 CSV", "/admin/login": "管理員登入", "/admin/e-certificate": "電子獎狀開關",
    "/notifications/panel": "通知小視窗", "/notifications/<int:notification_id>/open": "開啟通知",
    "/health": "系統健康檢查", "/school-docs/<path:name>": "小助手引用的科辦文件",
    "/login/two-factor": "登入第二步驗證", "/login/two-factor/setup": "設定第二步驗證",
}
SUPPORT_RE = re.compile(r"(callback|/progress$|/status$|download|\.docx$|\.csv$|\.xlsx$|\.png$|\.ics$|/source$"
                        r"|^/dashboard/|^/admin$|/verify/|^/staff/login$|/autobiography/program/)")


# 功能 A-25｜共用程式
def kind_of(rule):
    """頁面：使用者會操作的功能；附屬：下載、授權回來、進度查詢、看原檔這類跟著主功能的網址。"""
    return "附屬" if SUPPORT_RE.search(rule) else "頁面"


# 功能 A-25｜共用程式
def nav_labels():
    """選單上的中文名稱：程式裡 ("名稱", url_for("端點")) 的寫法。"""
    labels = {}
    for path in list((ROOT / "app").rglob("*.py")) + list((ROOT / "app" / "templates").rglob("*.html")):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for label, endpoint in LABEL_RE.findall(text):
            labels.setdefault(endpoint, label)
    return labels


# 功能 A-25｜共用程式
def role_of(rule):
    for prefix, code, name in ROLES:
        if rule == prefix or rule.startswith(prefix + "/"):
            return code, name
    return COMMON


# 功能 A-25｜共用程式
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


# 功能 A-25｜共用程式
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


def _comment_codes(src, line):
    """後端函式上方三行內的 `# 功能 X-NN` 註解裡的全部編號，例如 [("S", 64), ("S", 65)]；沒有就回傳空清單。

    一個函式同時接兩個網址時（例如公告新增：科辦 F-01、管理員 A-31），註解寫成
    `# 功能 F-01 新增公告、A-31 新增公告（管理員）｜程式`，兩個網址各自沿用自己的編號（2026-12-02 加註解時補）。
    """
    if not src or not line:
        return []
    try:
        lines = (ROOT / src).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for text in lines[max(0, line - 4):line - 1]:
        found = CODE_RE.search(text)
        if found:
            return [(c, int(n)) for c, n in re.findall(r"([STFAC])-(\d{2,3})", text[found.start():])]
    return []


# 功能 A-25｜共用程式
def build(app):
    """回傳 {"pages": [...], "actions": 送出動作數, "rules": 網址數, "groups": [(字首, 中文, [頁面...]), ...]}。

    每個頁面：code、title、kind（功能／附屬）、rule、endpoint、src、line、actions（送出動作的網址）、linkable。
    """
    labels = nav_labels()
    rules = [r for r in app.url_map.iter_rules() if r.endpoint != "static"]
    pages, actions = [], []
    for rule in rules:
        methods = rule.methods - {"HEAD", "OPTIONS"}
        doc, src, line = describe(app.view_functions[rule.endpoint])
        item = {"rule": rule.rule, "endpoint": rule.endpoint, "doc": doc, "src": src, "line": line,
                "label": TITLE_FIXES.get(rule.rule) or labels.get(rule.endpoint, "") or NAMES.get(rule.rule, ""), "actions": [],
                "kind": "功能" if kind_of(rule.rule) == "頁面" else "附屬", "linkable": "<" not in rule.rule}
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
        (best["actions"] if best else pages[0]["actions"]).append(act["rule"])

    grouped = defaultdict(list)
    for page in pages:
        title = (page["label"] or page["doc"] or "（待補說明）").replace("|", "／")
        if len(title) > 24:  # 說明太長只留冒號或逗號前的名稱
            title = re.split(r"[：；，,]", title)[0][:24]
        page["title"] = title
        grouped[role_of(page["rule"])].append(page)
    groups = []
    for prefix, name in [(c, n) for _, c, n in ROLES] + [COMMON]:
        items = sorted(grouped.get((prefix, name), []), key=lambda p: (p["src"], p["line"]))
        used = set()
        for page in items:  # 先套用程式註解裡已經寫好的編號
            for code, number in _comment_codes(page["src"], page["line"]):
                if code == prefix and number not in used:
                    page["number"] = number
                    used.add(number)
                    break
        next_number = max(used, default=0)
        for page in items:  # 沒有註解的接在後面
            if "number" not in page:
                next_number += 1
                while next_number in used:
                    next_number += 1
                page["number"] = next_number
                used.add(next_number)
        for page in items:
            page["code"] = f"{prefix}-{page['number']:02d}"
            page["role"] = name
        items.sort(key=lambda p: p["number"])
        groups.append((prefix, name, items))
    return {"rules": len(rules), "pages": [p for _, _, items in groups for p in items],
            "actions": len(actions), "groups": groups}
