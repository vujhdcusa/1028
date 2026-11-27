"""功能開關（2026-11-25 使用者決定）：電子獎狀、雙重驗證（六位數驗證碼）由系統管理員決定要不要顯示。
2026-11-26 加「系統效能」：省效能模式（平衡靜態版），怕報告當天組員電腦跑不動；預設關閉＝維持原本動畫。

- 「隱藏」不是刪程式：程式、資料表、既有資料、測試都保留，只是入口不顯示、直接打網址會被導回並說明「目前未開放」。
- 預設隱藏（資料庫沒有這筆設定就當作隱藏；設定裡寫 "default": True 的開關，沒有設定時當作開啟）；存在 system_settings，不用加資料表或資料庫遷移。
- 每次切換都寫一筆操作紀錄（Audit_Logs），記下從什麼狀態改成什麼狀態。
- 開關頁：/admin/feature-switches（側欄「系統設定」→「功能開關」）。
"""
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

# 名稱 → 設定鍵、操作紀錄動作、畫面上的名稱與說明
SWITCHES = {
    "e_certificate": {
        "key": "show_e_certificate",
        "action": "system.e_certificate_switch",
        "label": "電子獎狀",
        "hidden_effect": "科辦選單、工作台、助理捷徑與學生經歷頁都不出現電子獎狀；直接打網址會導回並說明目前未開放。"
                         "已核准的獎狀資料保留，紙本上的驗證網址仍可查驗。",
        "shown_effect": "科辦可以審核、核准、開立電子獎狀，工作台的待處理件數會算進電子獎狀；學生可以在經歷頁申請。",
    },
    "two_factor": {
        "key": "show_two_factor",
        "action": "system.two_factor_switch",
        "label": "雙重驗證（六位數驗證碼）",
        "hidden_effect": "登入只要帳號密碼（或學校 Google），不再要求驗證器的六位數；帳號選單與帳號管理不出現雙重驗證。"
                         "已設定的金鑰與備用碼保留，重新開啟後照舊使用。",
        "shown_effect": "已設定驗證器的帳號登入時要輸入六位數；學校信箱帳號與正式站管理員依原本規定必須設定。",
    },
    # 「我的資料」總覽頁（2026-11-27）：預設開啟；關閉就回到原本的成績單、證照分頁。
    "my_data_overview": {
        "key": "show_my_data_overview",
        "action": "system.my_data_overview_switch",
        "label": "「我的資料」總覽頁",
        "default": True,
        "hidden_effect": "主選單「我的資料」回到成績單頁，分頁列不出現「總覽」；直接打總覽網址會導回成績單頁。獎狀頁與所有資料都保留。",
        "shown_effect": "主選單「我的資料」進入總覽頁，依教育部的區塊（修課紀錄、課程學習成果、多元表現）列出每一類資料與最新一筆。",
    },
    # 注意方向相反：開啟＝省效能（停動畫）。預設關閉＝背景方塊照原本往上飄。
    # 使用者 11-25 規定自動降級不准停背景方塊；只有這個管理員手動開關可以停（11-26 使用者要求的例外）。
    "perf_saver": {
        "key": "perf_saver_mode",
        "action": "system.perf_saver_switch",
        "label": "系統效能：省效能模式（平衡靜態版）",
        "hidden_effect": "目前是一般模式：背景方塊照原本往上飄，毛玻璃與小動畫都照常；每台電腦仍會依自己的效能自動降低特效（背景方塊不受影響）。",
        "shown_effect": "全站（學生、教職員、公開頁）停止背景方塊動畫，並套用精簡特效：毛玻璃改不透明、首頁小人與脈動動畫停止。"
                        "版面、配色與首頁圖案都不變。適合報告當天電腦跑不動時使用。",
    },
}


def is_enabled(name):
    """這個功能目前是否開放；沒有設定、資料表有問題時，照開關的預設值（沒寫 default 就是隱藏）。"""
    from app.models import SystemSetting

    spec = SWITCHES[name]
    default = bool(spec.get("default", False))
    try:
        row = SystemSetting.query.filter_by(key=spec["key"]).first()
    except SQLAlchemyError:
        db.session.rollback()
        # 資料庫壞掉時一律當作關閉（不看 default）：退回舊的分頁，不把可能壞掉的入口亮出來
        return False
    if row is None:
        return default
    return row.value == "1"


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


def status():
    """開關頁用：[(名稱, 設定, 目前是否開放)]。"""
    return [(name, spec, is_enabled(name)) for name, spec in SWITCHES.items()]


HOME_ENDPOINTS = {"student": "main.student_dashboard", "teacher": "main.teacher_dashboard",
                  "staff": "main.staff_dashboard", "admin": "main.admin_dashboard"}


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
