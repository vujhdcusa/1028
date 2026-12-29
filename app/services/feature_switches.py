"""功能開關（2026-11-25 使用者決定）：雙重驗證（六位數驗證碼）等功能由系統管理員決定要不要顯示。
電子獎狀原本也是其中一個開關，2026-12-27 使用者決定整個功能拿掉，這裡不再列。
2026-11-26 加「系統效能」：省效能模式（平衡靜態版），怕報告當天組員電腦跑不動；預設關閉＝維持原本動畫。

- 「隱藏」不是刪程式：程式、資料表、既有資料、測試都保留，只是入口不顯示、直接打網址會被導回並說明「目前未開放」。
- 預設隱藏（資料庫沒有這筆設定就當作隱藏；設定裡寫 "default": True 的開關，沒有設定時當作開啟）；存在 system_settings，不用加資料表或資料庫遷移。
- 每次切換都寫一筆操作紀錄（Audit_Logs），記下從什麼狀態改成什麼狀態。
- 開關頁：/admin/feature-switches（側欄「系統設定」→「功能開關」）。
"""
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

# 名稱 → 設定鍵、操作紀錄動作、畫面上的名稱與說明。
# on_text／off_text：開關頁「開啟時／關閉時」各一句（11-28 使用者：字太多看不出差別）。
SWITCHES = {
    "two_factor": {
        "key": "show_two_factor",
        "action": "system.two_factor_switch",
        "label": "雙重驗證（六位數驗證碼）",
        "on_text": "設定過驗證器的帳號，登入要輸入六位數",
        "off_text": "只要帳號密碼或學校 Google 就能登入",
    },
    # 「我的資料」總覽頁（2026-11-27）：預設開啟；關閉就回到原本的成績單、證照分頁。
    "my_data_overview": {
        "key": "show_my_data_overview",
        "action": "system.my_data_overview_switch",
        "label": "「我的資料」總覽頁",
        "default": True,
        "on_text": "學生點「我的資料」先看分類總覽",
        "off_text": "直接進成績單，沒有「總覽」分頁",
    },
    # 12-02 使用者：「把這個設成開關功能，放在系統管理員裡」——只用學校 Google 登入、還沒有系統密碼的人，
    # 登入後（或看完歡迎頁後）會先被帶到「修改密碼」請他設一組備用密碼。預設開啟＝和原本一樣；
    # 關閉後登入直接進首頁、不再提醒，要設的人仍可自己到「修改密碼」設定。
    "backup_password_prompt": {
        "key": "show_backup_password_prompt",
        "action": "system.backup_password_prompt_switch",
        "label": "Google 登入後提醒設備用密碼",
        "default": True,
        "on_text": "只用 Google 登入的人，登入後先請他設備用密碼",
        "off_text": "登入直接進首頁；要設可自己到「修改密碼」",
    },
    # 12-02 使用者：「這個收在管理員裡面」——自傳頁的「用自己的 Gemini 金鑰（選填）」預設不給學生看；
    # 管理員開啟後學生才看得到那一格、送出的金鑰才會被採用（只用一次、不儲存，規則不變）。
    "own_gemini_key": {
        "key": "show_own_gemini_key",
        "action": "system.own_gemini_key_switch",
        "label": "學生可用自己的 Gemini 金鑰寫自傳",
        "on_text": "自傳頁多一格「用自己的金鑰」，只用一次、不儲存",
        "off_text": "學生看不到這一格，一律用學校的 AI",
    },
    # 12-02 使用者：「把這個修改密碼和忘記密碼收在系統管理員裡面，當天報告會沒有時間報告到」。
    # 兩項預設都關：帳號選單與登入頁的入口不顯示，直接打網址顯示「此功能目前未開放」；程式、資料表都保留。
    # 「修改密碼」關著時系統管理員自己仍然可以用（管理員密碼要能換）；連帶不再把只用 Google 登入的人帶去設備用密碼。
    "password_change": {
        "key": "show_password_change",
        "action": "system.password_change_switch",
        "label": "修改密碼（含備用信箱、通知信設定）",
        "on_text": "帳號選單有「修改密碼」，可設備用信箱",
        "off_text": "只有系統管理員能改自己的密碼，其他人看不到入口",
    },
    "forgot_password": {
        "key": "show_forgot_password",
        "action": "system.forgot_password_switch",
        "label": "忘記密碼（信箱收驗證碼重設）",
        "on_text": "登入頁有「忘記密碼」，寄驗證碼到信箱",
        "off_text": "登入頁不顯示，忘記密碼請找導師或管理員重設",
    },
    # 新版版面（2026-11-28 全系統版面改版）：預設關閉；關閉時整個系統跟現在一樣。
    # 第一步只換學生電腦版的左側欄（和教職員同一套外殼，分組由使用者自己排）。
    "new_layout": {
        "key": "show_new_layout",
        "action": "system.new_layout_switch",
        "label": "新版版面",
        "on_text": "學生改用左側欄，和老師、科辦同一種版面",  # 12-01 縮短：開關頁一句最多 34 字
        "off_text": "維持現在的頂端選單",
    },
    # 系統效能（11-26）。儲存的意思是「開啟＝省效能（停動畫）」，預設關閉＝背景方塊照原本往上飄。
    # 開關頁反過來顯示（inverted）：和其他開關一樣「開啟＝功能打開」（11-28 使用者：方向相反看不懂）。
    # 使用者 11-25 規定自動降級不准停背景方塊；只有這個管理員手動開關可以停（11-26 使用者要求的例外）。
    "perf_saver": {
        "key": "perf_saver_mode",
        "action": "system.perf_saver_switch",
        "label": "省效能模式",
        "ui_label": "背景動畫與毛玻璃",
        "group": "display",
        "inverted": True,
        "on_text": "背景方塊往上飄，卡片是半透明毛玻璃",
        "off_text": "省電：方塊停住、改實心底，電腦跑不動時用",
    },
    # 12-28 使用者：「把特效這個功能改成在系統管理員可以開關的」——帳號選單的「特效」（自動／全開／精簡）
    # 預設不顯示，大家一律用「自動」；開啟後每個人才能自己選。
    "effects_menu": {
        "key": "show_effects_menu",
        "action": "system.effects_menu_switch",
        "label": "帳號選單的「特效」設定",
        "group": "display",
        "on_text": "每個人可自己選特效：自動、全開、精簡",
        "off_text": "選單不顯示「特效」，一律用自動",
    },
}


# 讀寫的資料表：系統設定
# 功能 A-01、A-03、A-12、A-13、A-30、A-35、C-16、C-17、C-21、C-23、C-27、F-15｜共用程式
# 功能 F-17、S-12、S-18｜共用程式
def is_enabled(name):
    """這個功能目前是否開放；沒有設定、資料表有問題時，照開關的預設值（沒寫 default 就是隱藏）。"""
    from app.models import SystemSetting

    spec = SWITCHES[name]
    default = bool(spec.get("default", False))
    try:
        # 自動測試可以用設定 FEATURE_SWITCH_DEFAULTS 換掉預設值（tests/conftest.py：密碼兩項在測試裡預設開，原本的測試照舊）
        from flask import current_app
        default = bool(current_app.config.get("FEATURE_SWITCH_DEFAULTS", {}).get(name, default))
    except RuntimeError:
        pass
    try:
        row = SystemSetting.query.filter_by(key=spec["key"]).first()
    except SQLAlchemyError:
        db.session.rollback()
        # 資料庫壞掉時一律當作關閉（不看 default）：退回舊的分頁，不把可能壞掉的入口亮出來
        return False
    if row is None:
        return default
    return row.value == "1"


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 A-12、A-13｜共用程式
def save(name, enabled, user):
    """儲存開關並寫入操作紀錄；呼叫端負責 commit。回傳是否有改變。"""
    from app.models import AuditLog, SystemSetting

    spec = SWITCHES[name]
    row = SystemSetting.query.filter_by(key=spec["key"]).first()
    previous = is_enabled(name)
    value = "1" if enabled else "0"
    if row:
        row.value, row.updated_by_id = value, user.id
    else:
        db.session.add(SystemSetting(key=spec["key"], value=value, updated_by_id=user.id))
    db.session.add(AuditLog(user_id=user.id, action=spec["action"], target_type="system_setting",
                            detail_json={"from": previous, "to": bool(enabled)}))
    return previous != bool(enabled)


# 讀寫的資料表：系統設定
# 功能 A-01、A-12、A-13｜共用程式
def password_change_open(user):
    """這個人現在能不能用「修改密碼」頁：開關開著，或他是系統管理員（管理員密碼一定要能換）。"""
    return is_enabled("password_change") or bool(user and user.role == "admin")


# 讀寫的資料表：系統設定
# 功能 A-01、A-12、A-13｜共用程式
def status():
    """開關頁用：[(名稱, 設定, 目前是否開放)]。"""
    return [(name, spec, is_enabled(name)) for name, spec in SWITCHES.items()]


HOME_ENDPOINTS = {"student": "main.student_dashboard", "teacher": "main.teacher_dashboard",
                  "staff": "main.staff_dashboard", "admin": "main.admin_dashboard"}


# 功能 A-03｜共用程式
def closed_response(name):
    """功能隱藏時直接打網址：顯示「此功能目前未開放」並給回工作台的按鈕，不出錯誤碼、不改任何資料。"""
    from flask import render_template, url_for

    from app.routes.main import get_current_user

    user = get_current_user()
    endpoint = HOME_ENDPOINTS.get(user.role) if user else None
    label = SWITCHES[name]["label"]
    return render_template("error_page.html", user=user, code=None, back=None,
                           title="此功能目前未開放",
                           message=f"「{label}」目前由系統管理員關閉，暫時不能使用；既有資料都保留。"
                                   "需要使用時請洽系統管理員。",
                           home_url=url_for(endpoint) if endpoint else None)
