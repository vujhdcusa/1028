"""系統安全自我檢查（2026-11-25）：只回報「狀態」，絕不回傳任何金鑰、密碼或網址內容。

每一項：key、label、status（ok／warn／bad）、text（一句話說明）、fix（怎麼改，可為空）。
範例值只用「是否等於已知範例字串」判斷，結果不帶原值。
"""
from flask import current_app

from app.models import User

SAMPLE_SECRETS = {"", "dev-secret-key", "local-demo-only-not-for-production", "change-me", "changeme", "secret", "your-secret-key"}
MIN_SECRET_LENGTH = 32


def _item(key, label, status, text, fix=""):
    return {"key": key, "label": label, "status": status, "text": text, "fix": fix}


# 檢查系統安全設定（金鑰、展示模式、密碼規則等）
# 讀寫的資料表：系統設定、使用者帳號
# 功能 A-30｜共用程式
def run():
    cfg = current_app.config
    # 2026-11-26 管理員走查：展示站（有快速登入帳號）原本顯示「不是展示模式」，和下一項自相矛盾
    demo = bool(cfg.get("LOCAL_DEMO_MODE") or cfg.get("DEMO_ACCOUNTS"))
    items = []

    items.append(_item("demo_mode", "展示模式", "bad" if demo else "ok",
                       "目前是展示模式：資料是假的、驗證碼不強制，只能用在報告現場。" if demo else "不是展示模式。",
                       "正式上線不要用展示站程式啟動。" if demo else ""))
    quick = bool(cfg.get("DEMO_ACCOUNTS"))
    items.append(_item("demo_quick_login", "展示快速登入", "bad" if quick else "ok",
                       "登入頁有快速登入按鈕，任何人點一下就能進任一角色（含管理員）。" if quick else "登入頁沒有快速登入。",
                       "正式環境不要設定 DEMO_ACCOUNTS。" if quick else ""))

    secret = str(cfg.get("SECRET_KEY") or "")
    if secret in SAMPLE_SECRETS:
        items.append(_item("secret_key", "網站簽章金鑰", "bad", "仍是範例值或空白，別人能偽造登入狀態。", "在 .env 設定 SECRET_KEY 為隨機長字串。"))
    elif len(secret) < MIN_SECRET_LENGTH:
        items.append(_item("secret_key", "網站簽章金鑰", "warn", f"不是範例值，但長度不到 {MIN_SECRET_LENGTH} 字元。", "換成更長的隨機字串。"))
    else:
        items.append(_item("secret_key", "網站簽章金鑰", "ok", "已設定，不是範例值。"))

    own_2fa_key = bool(cfg.get("TWO_FACTOR_KEY"))
    items.append(_item("two_factor_key", "驗證碼金鑰加密", "ok" if own_2fa_key else "warn",
                       "已獨立設定。" if own_2fa_key else "沒有獨立設定，由網站簽章金鑰推導；換簽章金鑰後大家要重設雙重驗證。",
                       "" if own_2fa_key else "在 .env 設定 TWO_FACTOR_KEY。"))

    from app.services import feature_switches
    switch_on = feature_switches.is_enabled("two_factor")  # 管理員「功能開關」隱藏時，登入完全不要求驗證碼
    hidden_note, hidden_fix = "雙重驗證目前在「功能開關」隱藏，登入不要求驗證碼。", "需要時到「功能開關」打開雙重驗證。"
    if not switch_on:
        # 雙重驗證整個隱藏時，原本「全體」「管理員」「未設定的管理員」三項重複講同一件事，合成一項
        items.append(_item("two_factor_required", "雙重驗證", "warn", hidden_note, hidden_fix))
    else:
        all_2fa = bool(cfg.get("TWO_FACTOR_REQUIRED")) and not demo
        items.append(_item("two_factor_required", "全體雙重驗證", "ok" if all_2fa else "warn",
                           "學校信箱帳號登入都要六位數驗證碼。" if all_2fa else "沒有強制所有帳號使用驗證碼。",
                           "" if all_2fa else "TWO_FACTOR_REQUIRED 設為 true 並關閉展示模式。"))
        # 11-28 起示範站管理員也要第二步驗證，不再因展示模式扣分
        admin_2fa = bool(cfg.get("ADMIN_TWO_FACTOR_REQUIRED", True))
        items.append(_item("admin_two_factor", "管理員驗證碼", "ok" if admin_2fa else "bad",
                           "管理員登入一定要第二步驗證（六位數驗證碼或通行金鑰）。" if admin_2fa else "管理員登入沒有強制第二步驗證。",
                           "" if admin_2fa else "維持 ADMIN_TWO_FACTOR_REQUIRED 為開啟。"))
        no_2fa_admins = sum(1 for a in User.query.filter_by(role="admin", is_active=True).all() if not a.two_factor_enabled)
        items.append(_item("admin_without_two_factor", "未設定驗證碼的管理員", "ok" if not no_2fa_admins else "warn",
                           "所有啟用中的管理員都已設定驗證碼。" if not no_2fa_admins else f"有 {no_2fa_admins} 位啟用中的管理員還沒設定驗證碼。",
                           "" if not no_2fa_admins else "請對方下次登入完成設定。"))

    csrf = bool(cfg.get("CSRF_ENABLED", True)) and cfg.get("WTF_CSRF_ENABLED", True) is not False
    items.append(_item("csrf", "表單防偽造", "ok" if csrf else "bad",
                       "已啟用。" if csrf else "已關閉，別的網站可能代替使用者送出表單。", "" if csrf else "CSRF_ENABLED 設為 true。"))

    from app.services import ai_gateway
    providers = ai_gateway.order()
    # 勾選但沒有金鑰的 AI 實際不會送出資料，不能算「已開啟」（2026-11-26 走查）
    external = [p for p in providers if p != "ollama" and ai_gateway.has_key(p)]
    no_key = [p for p in providers if p != "ollama" and not ai_gateway.has_key(p)]
    if external:
        items.append(_item("external_ai", "外部 AI", "warn",
                           "已開啟，使用者輸入的內容會送到外部服務（送出前須遮蔽姓名、學號、電話、地址，缺曠資料不得送出）。",
                           "不需要時到「AI 設定」關閉。"))
    else:
        items.append(_item("external_ai", "外部 AI", "ok",
                           "勾選的外部 AI 都還沒設定金鑰，目前不會送出任何資料。" if no_key else "沒有開啟任何外部 AI。"))

    prod = cfg.get("FLASK_ENV") == "production"
    items.append(_item("environment", "執行環境", "ok" if prod else "warn",
                       "正式環境設定。" if prod else "目前不是正式上線的設定（FLASK_ENV 不是 production）。", "" if prod else "正式上線時 FLASK_ENV 設為 production。"))
    return items


# 統計安全檢查的通過、警告、不合格數量
# 功能 A-30｜共用程式
def summary(items):
    counts = {"ok": 0, "warn": 0, "bad": 0}
    for item in items:
        counts[item["status"]] += 1
    return counts


# 2026-11-26 使用者：這頁不只是設定檢查，還要看得到系統做了哪些資安防護。
# 以下是程式裡已經有的防護（說明文字，不是即時檢查）；endpoint 是管理員可以點進去看的頁面。
PROTECTIONS = [
    ("登入錯誤鎖定", "管理員登入頁同一帳號或來源 15 分鐘內錯 5 次，鎖 15 分鐘；六位數驗證碼錯 5 次也鎖。次數記在資料庫，清 Cookie 不會歸零。", "admin_security.login_logs"),
    ("密碼規則", "至少 10 個字元、要有英文和數字、不能含帳號、不能是常見密碼；改密碼後其他裝置自動登出。", None),
    ("雙重驗證", "驗證器六位數加備用碼，可以在功能開關打開或隱藏。", "admin.feature_switches_page"),
    ("表單防偽造", "所有送出的表單都要帶防偽造代碼（CSRF），別的網站無法冒用登入狀態送出。", None),
    ("操作紀錄", "新增、修改、停用、鎖定、解鎖、功能切換都留紀錄，不提供刪除。", "admin.audit_logs"),
    ("送外部 AI 前遮蔽個資", "姓名、學號、電話、地址先遮蔽；缺曠資料不送外部 AI。", "admin.ai_settings_page"),
    ("角色權限", "學生只看自己；導師只看自己班（依學年度）；科助與主任權限分開。", "admin.accounts"),
    ("上傳限制", "單次上傳有大小上限（目前上限 {limit_mb} MB），並檢查檔案類型。", None),
]

# 功能 A-30｜共用程式
def protections(limit_mb):
    """已做好的防護清單；上傳上限的數字依目前設定顯示。"""
    return [(label, text.replace("{limit_mb}", str(limit_mb)), endpoint) for label, text, endpoint in PROTECTIONS]


# 最近一次資安測試（報告：資安深度測試報告_2026-11-25.md）。只寫查證過的狀態，沒查證的寫「待確認」。
LAST_AUDIT = {
    "date": "2026-11-25",
    "counts": {"高": 4, "中": 5, "低": 1},
    "items": [
        ("H1", "高", "導師卸任後仍可能看得到同名班級學生", "已修正（依學年度限制導師範圍）"),
        ("H2", "高", "外部 AI 可能收到可識別的學生資料", "已修正（送出前統一遮蔽）"),
        ("H3", "高", "展示快速登入涵蓋管理員", "部署設定：看上方「展示快速登入」"),
        ("H4", "高", "可能沿用範例簽章金鑰", "部署設定：看上方「網站簽章金鑰」"),
        ("M1～M5、L1", "中／低", "驗證碼範圍、帳密來源限制、登出與快取、網址編號權限、上傳內容驗證、匯出個資最小化", "待確認"),
    ],
}
