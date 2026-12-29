"""教職員側欄的內容（2026-11-24 第 6 項）：導師、科助、主任、管理員各看到哪些大類與子項目。

放在程式裡而不是模板，是為了好測、好改：新增一頁只要在這裡加一行。
電子獎狀已整個拿掉（程式保留、預設關閉），任何角色的側欄都不列（2026-11-24 使用者決定：開關打開也不列）；
開關打開時入口只在科辦工作台。開關頁：系統設定 →「功能開關」（2026-11-25）。
"""
import re

from flask import url_for
from werkzeug.routing import BuildError

from app.services import assistant_permissions, staff_roles, teacher_permissions


def _optional(label, endpoint, icon):
    """其他分支才有的頁面（例如批次新增學生、AI 執行紀錄）：路由存在才列出，合併前後都不會出錯。"""
    try:
        return [(label, url_for(endpoint), icon)]
    except BuildError:
        return []


def _chief(user):
    return staff_roles.is_chief(user)


def _chief_or_assistant(user):
    # 2026-11-29 檢視身分組合併：原本寫死 ("主任", "副主任", "科助")，漏了代理主任；改用 staff_roles 同一份名單
    return staff_roles.is_chief(user) or staff_roles.is_assistant(user)


# 功能 S-11、S-15、S-36｜共用程式
def student_grade(user):
    """學生目前年級（1～5）；沒有入學年度時回傳 None。"""
    from app.services.journey_service import current_grade
    profile = getattr(user, "student_profile", None)
    return current_grade(profile.admission_year if profile else None)


# 還沒到年級的項目：側欄顯示鎖頭，點了跳出說明（2026-11-28 使用者：要寫原因，並給快速連結）
STUDENT_LOCKS = {
    "企業實習": (4, "實習在專四：專四上學期交實習志願序與實習履歷，專四下學期到企業實習一整學期（資訊管理企業實習 9 學分）。"),
    "實習履歷": (4, "實習履歷在專四上學期才能產生，系統會把「我的五年」的資料帶進來。"),
    "實務專題": (5, "實務專題在專五，照學校規範一路做下來；專題成果也能放進二技備審。"),
}


UNLOCK_ALL = True  # 12-01 使用者決定：「鎖頭拿掉，全部都開給學生用」。STUDENT_LOCKS 保留，改回 False 就恢復上鎖


# 功能 S-11、S-15、S-36｜共用程式
def student_locks(user):
    """{項目名稱: (開放年級, 說明)}，只列出這位學生現在還沒到年級的。UNLOCK_ALL 打開時一律回傳空的（全部開放）。"""
    if UNLOCK_ALL:
        return {}
    grade = student_grade(user)
    if grade is None:
        return {}
    return {label: info for label, info in STUDENT_LOCKS.items() if grade < info[0]}


# 功能 S-11、S-15｜共用程式
def student_nav_groups(user, has_transfer_record=False):
    """學生的新版左側欄（2026-11-28 使用者自己排的結構，新版版面開關打開時才用）。
    兩層：大類＋子項目；子項目第三個欄位是圖示，還沒到年級的改成 "lock"。"""
    locks = student_locks(user)

    def item(label, href, icon):
        return (label, href, "lock" if label in locks else icon)

    # 11-29 使用者：「我的檔案」底下的子選單要恢復（11-28 曾改成單一入口，使用者要求優先做回來）
    # 11-29 使用者：「我的資料總覽」也要收在側欄「我的檔案」底下（恢復子選單時漏了），放第一項
    files = [("我的資料總覽", url_for("student.my_data"), "grid"),
             item("成績單", url_for("student.learning_profile"), "transcript")]
    if has_transfer_record:
        files.append(item("抵免進度", url_for("transfer_credit.student_transfer_credit"), "swap"))
    files += [
        item("企業實習", url_for("student.portfolio_list", category="internship"), "briefcase"),
        item("實習履歷", url_for("student.internship_resume"), "user"),
        item("實務專題", url_for("student.portfolio_list", category="project"), "present"),
        item("檢定證照", url_for("student.learning_profile_credentials"), "check"),
        item("課程學習成果", url_for("student.portfolio_list", category="coursework"), "book"),
        # 11-29 使用者同意（選單逐項檢查問題 5）：作品集、幹部社團志工是自己的經歷，不是學校匯入的獎懲缺曠，移到「我的檔案」
        ("幹部、社團、志工服務", url_for("student.portfolio_list", category="clubs"), "people"),
        ("作品集", url_for("student.portfolio_list", category="works"), "spark"),
    ]
    school = [
        ("匯入獎懲", url_for("award.award_upload_page"), "import"),
        ("競賽／獎狀", url_for("student.awards"), "trophy"),
        # 11-29 使用者：這頁可匯入也能看已存的合計，側欄改名「缺曠記錄」（原「匯入缺曠」，大標是「缺曠記錄查詢」對不上）
        ("缺曠記錄", url_for("attendance.records"), "clock"),
    ]
    return [
        ("首頁", "route", [("首頁（我的五年）", url_for("main.student_dashboard"), "route")]),
        ("我的檔案", "folder", files),
        ("學校獎懲和缺曠", "award", school),
        ("我要升學！", "target", [
            ("二技", url_for("student.target_list", track="twotech"), "grad"),
            # 12-02 使用者定案：收藏與志願序各自一頁
            ("志願序", url_for("student.preferences_page"), "checklist"),
            # 12-27 使用者：選完學校之後要有地方回報有沒有上榜
            ("放榜結果", url_for("admission_result.results"), "check"),
            ("收藏", url_for("student.favorites_page"), "spark"),
            ("插大", url_for("student.target_list", track="transfer"), "school"),
            ("地圖找學校", url_for("student.target_list", view="map"), "map"),
            ("推薦排序", url_for("student.matching"), "chart"),
            ("升學路線比較", url_for("student.pathways"), "split"),
            ("升學時程", url_for("student.schedule"), "calendar"),
            # 12-02 使用者：二技簡章入口只放一個；優待加分、統測重點從這頁進
            ("二技簡章怎麼看", url_for("technical_bonus.guide_page"), "book"),
            ("插大準備", url_for("student.transfer_plans"), "clipboard"),
            # 「目標校系與志願序」和「二技」是同一頁同一個分頁，拿掉重複的一項（11-28 逐項檢查）
            # 「小助手升學規劃」原本連到的其實是「我的待辦」頁；請小助手規劃的按鈕在「推薦排序」頁
            ("我的待辦", url_for("agent_plan.issues"), "checklist"),
        ]),
        # 自傳收在備審資料底下（11-28 使用者第二次決定：兩個是同一件事，收在一起）
        ("備審資料", "file", [
            # 11-29 使用者：大類底下又一項「備審資料」重名，改成「各校備審進度」（點進去一所一所看缺件與送審）
            ("各校備審進度", url_for("student.workbench"), "file"),
            # 11-29 使用者同意（選單逐項檢查問題 3）：自傳頁其實是整份備審 A4 編輯
            ("備審 A4 與自傳", url_for("student.autobiography"), "pen"),
        ]),
        ("畢業門檻", "flag", [("畢業門檻", url_for("student.graduation_check"), "flag")]),
    ]


# 學生頁的「目前在哪一項」：照網址判斷（舊頁面傳來的名稱是舊選單的，例如自傳頁傳「備審資料」，不能用）。
# 下面是「這些網址也算在這一項」的補充（前綴比對）。
STUDENT_EXTRA_PATHS = {
    # 11-29 我的檔案子選單恢復：上傳、文件頁算在「成績單」（上傳證照另外在下面判斷，亮「檢定證照」）
    "/student/learning-profile": ("/student/learning-profile/upload", "/student/learning-profile/documents"),
    "/student/workbench": ("/student/targets/", "/student/package-exclusions"),
}


def _document_type(document_id):
    """側欄判斷用：上傳文件是成績單還是證照；查不到或資料庫有問題就回傳 None（照原本規則）。"""
    try:
        from app.extensions import db
        from app.models import SourceDocument
        document = db.session.get(SourceDocument, document_id)
        return document.document_type if document else None
    except Exception:  # noqa: BLE001  只是決定側欄亮哪一項，不能讓頁面壞掉
        return None


# 讀寫的資料表：原始文件
def student_current_href(groups, full_path):
    """學生側欄要亮哪一項：先比完整網址（含 ?category=），再比路徑前綴，最後看補充表。新增、編輯經歷頁看 category 參數。"""
    from urllib.parse import parse_qs, urlsplit
    items = [href for _n, _i, rows in groups for _l, href, _ic in rows]
    parts = urlsplit(full_path)
    path, query = parts.path, parse_qs(parts.query)
    for href in items:
        if href == full_path:
            return href
    if path == "/student/learning-profile/upload" and (query.get("type") or [None])[0] == "credential":
        for href in items:
            if "credential" in href:
                return href
    # 12-01：證照的辨識中、確認頁和成績單共用 /student/learning-profile/documents/<id>/… 網址，
    # 原本一律亮「成績單」，學生以為「在證照頁上傳後自己跳到成績單」。依文件類型亮「檢定證照」。
    match = re.match(r"^/student/learning-profile/documents/(\d+)(/|$)", path)
    if match and _document_type(int(match.group(1))) == "credential":
        for href in items:
            if "credential" in href:
                return href
    category = (query.get("category") or [None])[0]
    if category and path.startswith("/student/portfolio"):
        for href in items:
            if href.startswith("/student/portfolio?") and f"category={category}" in href:
                return href
    best = None
    for href in items:
        bare = href.split("#")[0]
        if "?" in bare:
            continue
        if path == bare or path.startswith(bare.rstrip("/") + "/"):
            if best is None or len(bare) > len(best):
                best = href
    # 11-29 二技、插大、地圖找學校拆成三個項目：帶 view=map 的是地圖，track=transfer 是插大，其他（含沒參數）是二技
    if path == "/student/targets":
        view = (query.get("view") or [None])[0]
        track = (query.get("track") or [None])[0]
        want = ("/student/targets?view=map" if view == "map" else
                "/student/targets?track=transfer" if track == "transfer" else "/student/targets?track=twotech")
        if want in items:
            return want
    if best:
        return best
    for href in items:
        for prefix in STUDENT_EXTRA_PATHS.get(href, ()):
            if path.startswith(prefix):
                return href
    return None


# 讀寫的資料表：原始文件
def student_crumb(groups, full_path):
    """麵包屑用：目前頁屬於哪個側欄大類、哪一項。大類只有一項的（首頁、畢業門檻）不列大類。對不到回傳 None。"""
    href = student_current_href(groups, full_path)
    if not href:
        return None
    for name, _icon, rows in groups:
        for label, item_href, _ic in rows:
            if item_href == href:
                return {"group": name if len(rows) > 1 else None, "label": label, "href": item_href}
    return None


# 讀寫的資料表：系統設定
# 功能 S-15｜共用程式
def _is_top_admin(user):
    from app.services import staff_accounts  # 放函式裡匯入，避免載入順序互卡
    return staff_accounts.is_primary_admin(user)


def staff_nav_groups(user):
    """回傳 [(大類名稱, 圖示, [(子項目, 網址, 圖示)])]；只有一個子項目的大類在側欄直接顯示成一條連結。"""
    if user.role == "teacher":
        return [
            ("開始", "home", [("工作台", url_for("main.teacher_dashboard"), "home")]),
            ("班級照護", "people", [
                ("學生名單", url_for("main.teacher_roster"), "list"),
                ("畢業門檻", url_for("main.teacher_graduation"), "check"),
                ("目標校系", url_for("main.teacher_targets"), "target"),
                ("升學統計", url_for("admission_result.teacher_stats"), "chart"),
            ] + (_optional("學期回顧", "term_review.teacher_page", "chart") if teacher_permissions.allowed(user, "term_review") else [])),
            # 2026-11-29 使用者：老師找不到學生自傳（只在學生個人頁裡），另開一類放自傳與實習履歷
            ("自傳與履歷", "book", [
                ("學生自傳", url_for("main.teacher_autobiographies"), "book"),
                ("實習履歷", url_for("main.teacher_internship_resumes"), "file"),
            ]),
            ("資源", "file", [("表單下載", url_for("forms.form_list"), "file"),
                              ("查各校配分", url_for("scoring_lookup.page"), "school"),
                              # 2026-12-23：老師和科辦看得到招生 Agent 現在照什麼規則做（唯讀）
                              ("Agent 照什麼規則做", url_for("admin.agent_rules_page"), "rule")]
             + _optional("行事曆", "calendar.page", "calendar")),
        ]
    if user.role == "staff":
        data = [("年級總覽", url_for("main.grade_overview"), "chart")] if assistant_permissions.allowed(user, "grade_overview") else []
        if _chief_or_assistant(user) and assistant_permissions.allowed(user, "meeting_view"):
            data.append(("達成率與預警", url_for("staff.meeting_data"), "chart"))
            data.append(("各班證照張數", url_for("staff.credential_classes"), "check"))  # 12-28 照科辦牆上的統計表
        if _chief(user):
            data += [("全年級學生", url_for("staff.chief_students"), "people")]
            data += _optional("學期回顧", "term_review.chief_page", "chart")
        elif user.job_title == "科助" and assistant_permissions.allowed(user, "student_view"):
            # 2026-11-26 使用者決定：科助也要看個別學生的證照、不及格／重修、缺曠、獎懲（主任可在科助權限關掉）
            data += [("全年級學生", url_for("staff.chief_students"), "people")]
        if _chief(user) or (user.job_title == "科助" and assistant_permissions.allowed(user, "student_view")):
            # 12-28 使用者決定：側欄拿掉「匯入全班缺曠」（12-03 加的）。頁面與路由保留，網址 /staff/attendance-import 仍可開
            data.append(("升學統計", url_for("admission_result.staff_stats"), "chart"))  # 12-27 放榜結果的全科統計
        data.append(("轉學生", url_for("staff.transfer_students"), "swap"))
        # 主任端走查 2026-11-26：轉科案件要主任確認，但入口只是「轉學生」頁裡的一個小字連結；改成側欄一項
        if _chief_or_assistant(user) and assistant_permissions.allowed(user, "transfer_review"):
            data.append(("轉科案件", url_for("staff.transfer_reviews"), "swap"))
        groups = [
            ("開始", "home", [("工作台", url_for("main.staff_dashboard"), "home")]),
            ("學生資料", "people", data),
        ]
        if _chief(user):
            # 設計評審 C1（2026-11-25）：導師班級、科助權限都是「誰負責什麼」，放同一類，不再散在學生資料和最後一個大類
            groups.append(("班級與權限", "key", [("導師班級", url_for("staff.classes"), "class"),
                                              ("科助權限", url_for("staff.assistant_permission_page"), "key"),
                                              ("導師權限", url_for("staff.teacher_permission_page"), "key")]))
        if _chief_or_assistant(user):
            # 2026-11-27 使用者：主任、副主任、科助可以發校內公告（有日期的進對象行事曆）
            groups.append(("校內公告", "file", [("發布公告", url_for("announcement.staff_list"), "file")]))
        groups += [
            ("表單與紀錄", "file", [
                ("表單管理", url_for("forms.staff_forms"), "file"),
                ("操作紀錄", url_for("main.staff_activity"), "log"),
                ("查各校配分", url_for("scoring_lookup.page"), "school"),
                ("Agent 照什麼規則做", url_for("admin.agent_rules_page"), "rule"),
            ] + _optional("行事曆", "calendar.page", "calendar")),
        ]
        return groups
    if user.role == "admin":
        return [
            ("開始", "home", [("系統總覽", url_for("main.admin_dashboard"), "home")]),
            # 2026-11-28 使用者：管理員找東西第一個念頭是「AI 在哪裡」，AI 相關頁面統一放這一類（原本散在三個大類）
            ("AI 與 Agent", "spark", [
                ("AI 總覽", url_for("admin.ai_overview"), "spark"),
                ("AI 設定", url_for("admin.ai_settings_page"), "spark"),
                ("AI 模型設定", url_for("admin.ai_models_page"), "spark"),
                ("小助手", url_for("admin.ai_assistant_page"), "spark"),
                ("升學管道與簡章 Agent", url_for("admin.agent_home"), "spark"),
                ("Agent 組織圖", url_for("admin.agent_org_page"), "spark"),
                ("Agent 照什麼規則做", url_for("admin.agent_rules_page"), "rule"),
                ("資管科最新活動 Agent", url_for("admin.im_news_page"), "spark"),
            ] + _optional("AI 執行紀錄與額度", "admin.ai_runs_page", "spark")),
            ("帳號與角色", "user", [
                ("帳號管理", url_for("admin.accounts"), "user"),
                ("導師班級", url_for("admin.classes"), "class"),
                ("Google 登入設定", url_for("admin.google_workspace_page"), "key"),
            ] + _optional("批次新增學生", "admin.student_batch_page", "people")),
            ("課程與升學", "book", [
                ("年度資料檢查", url_for("admin.year_data_page"), "calendar"),
                ("規則與年度資料", url_for("admin.upkeep_page"), "rule"),
                ("修業科目表", url_for("admin.curriculum_home"), "book"),
                ("課程規則", url_for("admin.course_rules"), "rule"),
                ("二技升學校系", url_for("admin.programs"), "school"),
                ("核准附錄表件", url_for("admin.school_forms"), "school"),
                ("查各校配分", url_for("scoring_lookup.page"), "school"),
                ("升學學校與地圖", url_for("admin_schools.schools_page"), "school"),
                # 2026-11-26 管理員走查：學生端校系篩選是依校系資料自動產生（target_filters），從沒讀過這裡的選項，
                # 管理員在這頁新增什麼都不會生效；先拿掉選單（路由與資料保留，網址仍可開）
            ]),
            ("資料與紀錄", "chart", [
                ("年級總覽", url_for("main.grade_overview"), "chart"),
                ("表單下載", url_for("forms.form_list"), "file"),
                ("操作紀錄", url_for("admin.audit_logs"), "log"),
                ("登入紀錄", url_for("admin_security.login_logs"), "log"),
                ("使用者回報", url_for("feedback.admin_list"), "log"),  # 12-01 頂端列信封按鈕送來的問題
                ("系統更新", url_for("system_updates.admin_page"), "log"),  # 12-24 公告修好哪些功能
            ] + _optional("行事曆", "calendar.page", "calendar")),
            ("系統設定", "gear", [
                ("一般設定", url_for("main.admin_settings"), "gear"),
                # 2026-11-28 使用者：OCR 是本機顯示卡跑的文字辨識，不是 AI，留在系統設定
                ("OCR 辨識設定", url_for("admin.ocr_settings_page"), "scan"),
                ("檔案存放設定", url_for("storage.settings_page"), "cloud"),
                ("資安檢查", url_for("admin_security.security_check_page"), "key"),
                ("功能開關", url_for("admin.feature_switches_page"), "rule"),
            ] + (
                # 2026-12-01 使用者：維護中開關、貼網址找程式、功能總覽集中一頁
                # 2026-12-03 使用者：只有最高管理員有這一項，一般管理員不列
                [("系統維護", url_for("admin_maintenance.page"), "gear")] if _is_top_admin(user) else [])),
        ]
    return []


def current_href(groups, active, path):
    """目前頁面的網址：先看頁面傳來的名稱；對不到就看網址（完全相同優先，其次取最長的上層路徑）。
    整個側欄只會有一條亮起來。"""
    items = [(label, href) for _name, _icon, rows in groups for label, href, _i in rows]
    if active:
        for label, href in items:
            if label == active:
                return href
    # 學生側欄有同一頁帶不同參數的項目（例如 ?category=internship），網址含參數時先找完全相同的
    if "?" in path:
        for _label, href in items:
            if href == path:
                return href
        path = path.split("?", 1)[0]
    best = None
    for _label, href in items:
        if "?" in href or "#" in href:
            continue
        if path == href or path.startswith(href + "/"):
            if best is None or len(href) > len(best):
                best = href
    return best
