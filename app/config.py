import os

from dotenv import load_dotenv

load_dotenv()


def _local_secret_key():
    """沒設 SECRET_KEY 時（本機開發、展示站）用的簽章金鑰。

    12-22 攻擊測試：以前退回固定字串 dev-secret-key，任何人都能用它偽造登入 cookie 直接進管理後台。
    改成第一次啟動時產生一把隨機金鑰存在 instance/secret_key（不進版本庫），重開沿用，已登入的人不會被登出。
    自動化測試不寫檔，每次用一把臨時的。
    """
    import secrets
    import sys
    from pathlib import Path
    if "pytest" in sys.modules:
        return secrets.token_hex(32)
    path = Path(__file__).resolve().parent.parent / "instance" / "secret_key"
    try:
        saved = path.read_text(encoding="utf-8").strip() if path.exists() else ""
        if len(saved) >= 32:
            return saved
        path.parent.mkdir(parents=True, exist_ok=True)
        saved = secrets.token_hex(32)
        path.write_text(saved, encoding="utf-8")
        return saved
    except OSError:  # 資料夾不能寫：這次啟動用臨時金鑰，重開後大家要重新登入
        return secrets.token_hex(32)


class Config:
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY")
    # 對外通道（ngrok、Cloudflare）時設為 1，讓連結使用對外的 https 網址
    TRUST_PROXY = os.getenv("TRUST_PROXY", "0") == "1"
    # 登入 cookie：別的網站發的請求不帶本站 cookie（Lax 仍允許從 Google 登入導回）；正式站走 https 時設 SESSION_COOKIE_SECURE=true
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    # 個資蒐集告知頁（/privacy）：學校上線前填正式內容
    PRIVACY_ORG_NAME = os.getenv("PRIVACY_ORG_NAME", "")
    PRIVACY_RETENTION = os.getenv("PRIVACY_RETENTION", "")
    PRIVACY_CONTACT = os.getenv("PRIVACY_CONTACT", "")
    PRIVACY_UPDATED = os.getenv("PRIVACY_UPDATED", "")

    if not SECRET_KEY:
        if FLASK_ENV == "production":
            raise ValueError("SECRET_KEY must be set in production environment!")
        SECRET_KEY = _local_secret_key()

    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = os.getenv("DB_PORT", "3306")
    DB_NAME = os.getenv("DB_NAME", "smart_learning_portfolio")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    SQLALCHEMY_DATABASE_URI = (
        f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # 雙重驗證（11-09 使用者決定：所有使用者都要開）。自動化測試與本機展示站預設不強制（見 app/__init__.py）。
    TWO_FACTOR_REQUIRED = os.getenv("TWO_FACTOR_REQUIRED", "true").strip().lower() not in ("0", "false", "no", "off")
    TWO_FACTOR_ISSUER = os.getenv("TWO_FACTOR_ISSUER", "資管科學習歷程")
    # QR 內使用短英文名稱，避免中文網址編碼讓圖形過密，部分手機驗證器難以掃描。
    TWO_FACTOR_QR_ISSUER = os.getenv("TWO_FACTOR_QR_ISSUER", "IM Portfolio")
    # 管理員登入頁（11-10 使用者決定）：就算有人把 TWO_FACTOR_REQUIRED 關掉，管理員仍一定要六位數驗證碼；
    # 閒置 15 分鐘登出。自動化測試與本機展示站預設不強制驗證碼（見 app/__init__.py）。
    ADMIN_TWO_FACTOR_REQUIRED = True
    ADMIN_IDLE_MINUTES = int(os.getenv("ADMIN_IDLE_MINUTES", "15"))
    # 加密 Authenticator 金鑰用；沒設就由 SECRET_KEY 推導（換 SECRET_KEY 後大家要重設雙重驗證）
    TWO_FACTOR_KEY = os.getenv("TWO_FACTOR_KEY")
    # 通行金鑰（2026-11-28，app/services/passkey.py）：只接受這些網域，逗號分隔；空白表示依連線的主機名稱
    PASSKEY_RP_IDS = os.getenv("PASSKEY_RP_IDS", "")
    # 電子郵件通知（2026-11-12，app/services/email_notify.py）。只放 .env，不要把真實帳密寫進程式或文件。
    # .env 範例（數值換成學校提供的）：
    #   MAIL_SMTP_HOST=smtp.example.edu.tw
    #   MAIL_SMTP_PORT=587
    #   MAIL_SMTP_USER=notify@example.edu.tw
    #   MAIL_SMTP_PASSWORD=（學校給的密碼或應用程式密碼）
    #   MAIL_SENDER=資管科學習歷程 <notify@example.edu.tw>
    #   MAIL_SITE_URL=https://（系統網址）
    # 主機或寄件人沒填、自動化測試、本機展示站：一律不寄信，只寫記錄檔與操作紀錄。
    MAIL_SMTP_HOST = os.getenv("MAIL_SMTP_HOST", "")
    MAIL_SMTP_PORT = int(os.getenv("MAIL_SMTP_PORT", "587"))
    MAIL_SMTP_USER = os.getenv("MAIL_SMTP_USER", "")
    MAIL_SMTP_PASSWORD = os.getenv("MAIL_SMTP_PASSWORD", "")
    MAIL_SENDER = os.getenv("MAIL_SENDER", "")
    # 12-24 每個帳號一天最多回報幾則；0 代表不限（以後開放給外面用、怕有人洗版時再設）
    FEEDBACK_DAILY_LIMIT = int(os.getenv("FEEDBACK_DAILY_LIMIT", "0"))
    # 12-01 回報問題：寄給專題小組的信箱（可用逗號分開多個）；沒設就只存在系統、通知管理員
    FEEDBACK_EMAIL = os.getenv("FEEDBACK_EMAIL", "")
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").strip().lower() not in ("0", "false", "no", "off")
    MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "false").strip().lower() in ("1", "true", "yes", "on")
    MAIL_SITE_URL = os.getenv("MAIL_SITE_URL", "")
    MAIL_RETRIES = int(os.getenv("MAIL_RETRIES", "2"))
    MAIL_TIMEOUT = int(os.getenv("MAIL_TIMEOUT", "10"))
    # 備審打包寄到信箱時，附件超過這個大小（MB）就只寄下載連結（要登入才能下載）
    MAIL_MAX_ATTACHMENT_MB = float(os.getenv("MAIL_MAX_ATTACHMENT_MB", "15"))
    # 忘記密碼（2026-12-02，app/services/password_reset.py）
    # PASSWORD_RESET_DEMO_OUTBOX=1：展示模式，不真的寄信，把信寫成檔案到 instance/password_reset_outbox/（含驗證碼）。
    #   預設關閉；**公開站不能開**（任何人都能申請，檔案裡有驗證碼）：scripts/run_public_demo.py 會強制關掉，
    #   FLASK_ENV=production 時程式也一律當作關閉。
    PASSWORD_RESET_DEMO_OUTBOX = os.getenv("PASSWORD_RESET_DEMO_OUTBOX", "").strip().lower() in ("1", "true", "yes", "on")
    PASSWORD_RESET_OUTBOX_DIR = os.getenv("PASSWORD_RESET_OUTBOX_DIR", "")  # 空白＝instance/password_reset_outbox
    # 展示站（有 Demo 快速登入）預設不真的寄驗證碼信：展示資料庫的老師信箱是真的（instance/teacher_emails.csv），
    # 外面的人輸入老師帳號就會寄信打擾老師。要在展示站實測真的寄信，在 .env 設 PASSWORD_RESET_REAL_MAIL_ON_DEMO=1。
    PASSWORD_RESET_REAL_MAIL_ON_DEMO = os.getenv("PASSWORD_RESET_REAL_MAIL_ON_DEMO", "").strip().lower() in ("1", "true", "yes", "on")
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "instance/uploads")
    # 證明書科章（2026-11-30）：空白＝instance/seals/dept-seal.png；只放本機、不進版本控制（2026-11-30 使用者確認專題可使用科章）
    CERT_SEAL_PATH = os.getenv("CERT_SEAL_PATH", "")
    
    max_mb = int(os.getenv("MAX_CONTENT_LENGTH_MB", "30"))
    MAX_CONTENT_LENGTH = max_mb * 1024 * 1024
    
    AI_ENABLED = os.getenv("AI_ENABLED", "false").lower() == "true"
    AI_PROVIDER = os.getenv("AI_PROVIDER", "none").lower()
    AI_API_KEY = os.getenv("AI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    AUTOBIOGRAPHY_AI_PROVIDER = os.getenv("AUTOBIOGRAPHY_AI_PROVIDER", "gemini").lower()
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
    OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    OLLAMA_THREADS = os.getenv("OLLAMA_THREADS", "")  # 本機 AI 最多用幾條 CPU 執行緒；空白＝由 Ollama 決定，整批跑時設 3 電腦比較不卡
    AI_OLLAMA_MODEL = os.getenv("AI_OLLAMA_MODEL", "")  # 空白＝用 ai_gateway 的預設 qwen3.5:9b（顯示卡 8 GB 放得下）
    # 其他 AI 的金鑰（11-11）：只放 .env；用哪幾家、模型、順序由管理員在「AI 設定」頁決定（app/services/ai_gateway.py）
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")  # DeepSeek、Groq 等相容服務改這裡
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    # Google Drive 原型只在本機明確啟用，且 OAuth 與 Picker 設定齊全時開放。
    GOOGLE_DRIVE_PREVIEW_ENABLED = os.getenv("GOOGLE_DRIVE_PREVIEW_ENABLED", "false").lower() == "true"
    GOOGLE_OAUTH_CLIENT_ID = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "")
    # 自傳在 Google 文件中編輯（後端 OAuth，只要 drive.file）：三個值都填了才會開放；權杖只放伺服器記憶體
    GOOGLE_OAUTH_CLIENT_SECRET = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "")
    GOOGLE_OAUTH_REDIRECT_URI = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "")
    GOOGLE_LOGIN_REDIRECT_URI = os.getenv("GOOGLE_LOGIN_REDIRECT_URI", "")
    GOOGLE_CALENDAR_REDIRECT_URI = os.getenv("GOOGLE_CALENDAR_REDIRECT_URI", "")
    GOOGLE_PICKER_API_KEY = os.getenv("GOOGLE_PICKER_API_KEY", "")
    # 學生上傳檔案存哪裡（app/services/storage_service.py）：local＝本機（預設）；google_drive＝Google 雲端硬碟。
    # google_drive 還要填 GOOGLE_STORAGE_REDIRECT_URI，並由管理員在「檔案存放設定」連線；沒連上一律存本機。
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    GOOGLE_STORAGE_REDIRECT_URI = os.getenv("GOOGLE_STORAGE_REDIRECT_URI", "")
    GOOGLE_CLOUD_PROJECT_NUMBER = os.getenv("GOOGLE_CLOUD_PROJECT_NUMBER", "")
    # 小助手對話次數多，用較輕量的模型，和自傳、簡章擷取分開計算每日額度
    ASSISTANT_MODEL = os.getenv("ASSISTANT_MODEL", "gemini-flash-lite-latest")
    # 招生資料 Agent 只擷取科系名稱含這些字的校系（逗號分隔）
    # 11-27：升學 Agent 定期自動巡查（間隔在管理員頁設定，預設每半年）；設 false 可完全關掉背景檢查
    AGENT_AUTO_PATROL = os.getenv("AGENT_AUTO_PATROL", "true").lower() == "true"
    AGENT_PROGRAM_KEYWORDS =[k.strip() for k in os.getenv("AGENT_PROGRAM_KEYWORDS", "資訊管理,資管,資訊應用,資訊工程").split(",") if k.strip()]
    AGENT_SOURCE_FOLDER = os.getenv("AGENT_SOURCE_FOLDER", "instance/agent-sources")
    # 資管科小助手：學校金鑰額度與送審年級
    # 0 或負數代表不限次數（2026-11-24 使用者決定先假設學校沒有上限）
    SCHOOL_AI_DAILY_LIMIT = int(os.getenv("SCHOOL_AI_DAILY_LIMIT", "0"))
    # 2026-11-26 使用者：備審資料專五才可以送導師檢查（原本專二）；實習履歷專四才給導師看
    MIN_REVIEW_GRADE = int(os.getenv("MIN_REVIEW_GRADE", "5"))
    INTERNSHIP_SHARE_GRADE = int(os.getenv("INTERNSHIP_SHARE_GRADE", "4"))
    # 11-26 使用者：專五上起不能再把實習履歷傳給導師（改成唯讀，導師看專四最後存的那一版）
    # 12-01 使用者：「改成專五也能存」→ 預設 6（五年內都不會變唯讀）；要恢復專五唯讀，在 .env 設成 5
    INTERNSHIP_RESUME_CLOSE_GRADE = int(os.getenv("INTERNSHIP_RESUME_CLOSE_GRADE", "6"))
    # 11-26 使用者：專一起先選目標校系；專五上學期才排二技正式志願順序
    # 12-02 使用者定案：每個年級都能排志願序（專三不能排是錯的）→ 預設 1
    PREFERENCE_RANK_GRADE = int(os.getenv("PREFERENCE_RANK_GRADE", "1"))
    # 11-26 指導老師問「怎麼判斷是資管科」：學號第 4～6 碼是科別代碼，資管科是 534（例如 111534105）。
    # 第一次用學校 Google 登入時，代碼不在這裡的學生不自動建帳號；多個代碼用逗號分開。
    STUDENT_DEPARTMENT_CODES = os.getenv("STUDENT_DEPARTMENT_CODES", "534")
    # 12-28 使用者實測：學號第 7 碼是班級，1 是忠班、2 是孝班；第一次登入自動排班、對到導師
    STUDENT_CLASS_CODES = os.getenv("STUDENT_CLASS_CODES", "1=忠,2=孝")
    # 生成自傳要到這個年級才開放（專一到專四只收集拼圖）；送審仍看 MIN_REVIEW_GRADE
    AUTOBIOGRAPHY_OPEN_GRADE = int(os.getenv("AUTOBIOGRAPHY_OPEN_GRADE", "5"))
    DOCUMENT_ANALYSIS_PROVIDER = os.getenv("DOCUMENT_ANALYSIS_PROVIDER", "fake")
    REQUIRE_REAL_DOCUMENT_OCR = False
    # 離線 OCR 引擎：空白＝不啟用（上傳會標示 analysis_failed）；rapidocr＝本機 RapidOCR
    DOCUMENT_OCR_ENGINE = os.getenv("DOCUMENT_OCR_ENGINE", "")
    # 模型等級：server＝伺服器版（預設，較準、較慢）；mobile＝輕量版（較快、記憶體較少）
    OCR_MODEL_TIER = os.getenv("OCR_MODEL_TIER", "server")
    # 執行裝置：cpu＝一般處理器（預設）；dml＝Windows DirectML 顯示卡加速（需安裝 onnxruntime-directml）
    OCR_DEVICE = os.getenv("OCR_DEVICE", "cpu")
    # DirectML 顯示卡編號：筆電的 0 多半是內建顯示，獨立顯示卡常是 1（開發用筆電的 RTX 4060 是 1）
    OCR_DML_DEVICE_ID = int(os.getenv("OCR_DML_DEVICE_ID", "0"))
    # 上傳後的辨識方式：thread＝背景執行緒排隊（預設，學生先看到「辨識中」頁）；inline＝在上傳請求裡跑完
    OCR_QUEUE_MODE = os.getenv("OCR_QUEUE_MODE", "thread")
    AUTOBIOGRAPHY_BACKUP_MODE = os.getenv("AUTOBIOGRAPHY_BACKUP_MODE", "thread")
    CSRF_ENABLED = os.getenv("CSRF_ENABLED", "true").lower() == "true"
    ALLOWED_UPLOAD_EXTENSIONS = {
        value.strip().lower()
        for value in os.getenv("ALLOWED_UPLOAD_EXTENSIONS", "pdf,png,jpg,jpeg,doc,docx,odt,txt").split(",")
        if value.strip()
    }
    LEARNING_PROFILE_ALLOWED_EXTENSIONS = {
        value.strip().lower()
        for value in os.getenv("LEARNING_PROFILE_ALLOWED_EXTENSIONS", "pdf,png,jpg,jpeg").split(",")
        if value.strip()
    }
