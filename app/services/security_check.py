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
        admin_2fa = bool(cfg.get("ADMIN_TWO_FACTOR_REQUIRED", True)) and not demo
        items.append(_item("admin_two_factor", "管理員驗證碼", "ok" if admin_2fa else "bad",
                           "管理員登入一定要六位數驗證碼。" if admin_2fa else "管理員登入沒有強制驗證碼。",
                           "" if admin_2fa else "關閉展示模式並維持 ADMIN_TWO_FACTOR_REQUIRED。"))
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


def summary(items):
    counts = {"ok": 0, "warn": 0, "bad": 0}
    for item in items:
        counts[item["status"]] += 1
    return counts
