from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

PASSWORD_MAX_LENGTH = 256


def password_input_ok(password):
    """擋掉看不見的控制字元與超長字串（2026-11-12）。

    密碼雜湊遇到 \x00 會把後面截掉：「pw\x00任意字」會被當成「pw」而登入成功；
    超長字串則會讓伺服器算雜湊算很久。中文、全形、表情符號都是正常字元，照常比對。
    """
    if not isinstance(password, str) or len(password) > PASSWORD_MAX_LENGTH:
        return False
    return not any(ord(ch) < 32 or ord(ch) == 127 for ch in password)

from app.extensions import db


# ┌ 資料表 users：使用者帳號
# │ 存什麼：存放使用者帳號資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 115 個功能），改欄位前一定要跑完整測試｜資料表
class User(db.Model):
    __tablename__ = "users"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 登入帳號
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    # 密碼雜湊
    password_hash = db.Column(db.String(255), nullable=False)
    # 顯示名稱
    display_name = db.Column(db.String(100), nullable=False)
    # 帳號角色
    role = db.Column(db.String(30), nullable=False, default="student", index=True)
    # 電子郵件
    email = db.Column(db.String(120), nullable=True)
    # 學生自己綁定的備用信箱（11-13）：驗證過才可以收備審打包（app/services/backup_email.py）
    backup_email = db.Column(db.String(255), nullable=True)
    # 備用信箱驗證時間
    backup_email_verified_at = db.Column(db.DateTime, nullable=True)
    # 電子郵件通知開關（帳號設定可關）；管理員另有全域開關（system_settings.email_notify_enabled）
    # 備審時間線行事曆訂閱的私密網址代碼（app/services/calendar_feed.py）；重設後舊網址失效
    calendar_token = db.Column(db.String(64), unique=True, nullable=True)
    # 寄信通知
    email_notify = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    # Google 帳號識別碼
    google_sub = db.Column(db.String(255), unique=True, nullable=True, index=True)
    # 2026-11-29：只用學校 Google 登入建立的帳號，系統密碼是沒人知道的亂碼；本人登入後可直接設一組備用密碼
    password_unset = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # 2026-12-28 登入版本：登出時加一，舊的登入 cookie 就失效（app/services/password_policy.fingerprint）
    session_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # 教職員職稱（11-10）：科辦可以有很多人，用職稱區分主任、副主任、科助、其他行政人員；學生不用
    job_title = db.Column(db.String(30), nullable=True)
    # 雙重驗證（11-09）：金鑰加密後存放（app/services/two_factor.py），開啟時間、最後用過的時間窗（防止同一組碼重用）
    two_factor_secret = db.Column(db.Text, nullable=True)
    # 兩步驟驗證啟用時間
    two_factor_enabled_at = db.Column(db.DateTime, nullable=True)
    # 最後使用的驗證碼時段
    two_factor_last_counter = db.Column(db.Integer, nullable=True)
    # 建立時間
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    # 最後更新時間
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    student_profile = db.relationship(
        "StudentProfile", back_populates="user", uselist=False
    )
    portfolios = db.relationship("Portfolio", back_populates="student")
    agent_tasks = db.relationship("AgentTask", back_populates="requester")
    audit_logs = db.relationship("AuditLog", back_populates="user")
    review_assignments = db.relationship("SubmissionAssignment", back_populates="teacher", foreign_keys="SubmissionAssignment.teacher_id")
    source_documents = db.relationship("SourceDocument", back_populates="owner")

    def set_password(self, password):
        if not password_input_ok(password):
            raise ValueError("密碼不能含有看不見的控制字元，長度也不能超過 256 字。")
        self.password_hash = generate_password_hash(password)
        self.password_unset = False

    def set_unknown_password(self):
        """只用學校 Google 登入：密碼設成沒人知道的亂碼，本人之後可以直接設一組備用密碼。"""
        import secrets
        self.password_hash = generate_password_hash(secrets.token_urlsafe(32))
        self.password_unset = True

    def check_password(self, password):
        if not password_input_ok(password):
            return False
        return check_password_hash(self.password_hash, password)

    @property
    def two_factor_enabled(self):
        return bool(self.two_factor_secret and self.two_factor_enabled_at)


# ┌ 資料表 user_backup_codes：備用驗證碼
# │ 存什麼：兩步驟驗證的備用碼，只存雜湊值
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-03、C-37、C-38、C-39｜資料表
class UserBackupCode(db.Model):
    """雙重驗證備用碼：手機遺失時登入用。只存雜湊值，用過就作廢。"""
    __tablename__ = "user_backup_codes"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 備用碼雜湊值
    code_hash = db.Column(db.String(255), nullable=False)
    # 使用時間
    used_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


# ┌ 資料表 user_passkeys：通行金鑰
# │ 存什麼：第二步驗證用的通行金鑰（FIDO2），只存公鑰，私鑰留在使用者的裝置（2026-11-28 新增）
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-03、C-37、C-38、C-39｜資料表
class UserPasskey(db.Model):
    """通行金鑰（FIDO2／WebAuthn，2026-11-28）：第二步驗證的另一種方式，擋得了釣魚網站。
    只存公鑰，私鑰留在使用者的電腦或手機裡。網域（rp_id）不同就是不同的金鑰，本機網址與公開網址要各自註冊。"""
    __tablename__ = "user_passkeys"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 使用者識別碼
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    credential_id = db.Column(db.String(512), unique=True, nullable=False)  # base64url
    public_key = db.Column(db.Text, nullable=False)  # base64url（COSE 格式公鑰）
    # 簽章次數
    sign_count = db.Column(db.Integer, nullable=False, default=0)
    # 金鑰名稱
    name = db.Column(db.String(60), nullable=False)
    # 註冊網域
    rp_id = db.Column(db.String(255), nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    # 最後使用時間
    last_used_at = db.Column(db.DateTime, nullable=True)


# ┌ 資料表 student_profiles：學生基本資料
# │ 存什麼：存放學生基本資料資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 51 個功能），改欄位前一定要跑完整測試｜資料表
class StudentProfile(db.Model):
    __tablename__ = "student_profiles"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)  # 一位學生一筆（2026-11-13）
    # 學生學號
    student_no = db.Column(db.String(20), unique=True, nullable=False, index=True)
    # 班級名稱
    class_name = db.Column(db.String(50), nullable=True)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=True)
    # 延畢生（2026-11-29）：不掛班，由科主任、副主任代替導師確認送審、看畢業門檻缺口
    deferred_graduation = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # 建立時間
    created_at = db.Column(
        db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    # 最後更新時間
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    user = db.relationship("User", back_populates="student_profile")
