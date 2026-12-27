"""用測試資料啟動展示版網站（SQLite，不會連到 MySQL）。

用法（在專案根目錄）：
    .venv\\Scripts\\python.exe scripts\\run_demo.py
然後打開 http://127.0.0.1:5000

展示帳號（皆為假資料）：
    學生  113534901 / demo1234（王小明，專三，資料剛開始整理）
    學生  113534902 / demo1234（林小美，已送導師確認）
    學生  111534903 / demo1234（張小華，專五，可以產生自傳）
    導師  teacher01 / demo1234（負責資管科三甲、五甲）
    科辦  staff01   / demo1234（林科助，職稱科助：可審核；上架表單要等主任核准）
    科辦  chief01   / demo1234（陳主任，職稱主任：看科辦全部操作紀錄、核准表單上架）
    學生  111534501 / demo1234（示範新同學，空白帳號：沒有任何資料，現場從頭示範）
    管理者 admin     / demo1234
每次啟動都會重建 instance/demo.db。指定 DEMO_EXISTING_INSTANCE 時，
改用該目錄已存在的展示資料庫與上傳目錄，不重建或載入示範資料。
"""

import os
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

from werkzeug.serving import WSGIRequestHandler

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app import create_app  # noqa: E402
from real_ocr import real_ocr_provider  # noqa: E402
import demo_request_gate  # noqa: E402  12-28 大測試 L-01：同時處理的請求數上限
import admission_agent_results as agent_results  # noqa: E402
from app.extensions import db  # noqa: E402
from app.services.admission_service import import_seed_programs  # noqa: E402
from app.services.transfer_exam import import_transfer_programs  # noqa: E402
from app.services import review_snapshot_service  # noqa: E402
from app.services import form_library_service  # noqa: E402
from app.models import (  # noqa: E402
    AdmissionProgram,
    ClassAdvisor,
    CredentialRecord,
    StudentTarget,
    LearningCourseRecord,
    Notification,
    Portfolio,
    StudentProfile,
    User,
)

DEMO_PASSWORD = "demo1234"
BLANK_STUDENT_NO = "111534501"  # 空白帳號（僅為測試資料）

# 登入頁「Demo 快速登入」列出的帳號，和 seed() 建立的帳號一致
DEMO_ACCOUNTS = [
    {"role": "student", "label": "學生", "username": "113534901", "password": DEMO_PASSWORD,
     "name": "王小明", "note": "專三，資料剛開始整理"},
    {"role": "student", "label": "學生", "username": "113534902", "password": DEMO_PASSWORD,
     "name": "林小美", "note": "已送導師確認"},
    {"role": "student", "label": "學生", "username": "111534903", "password": DEMO_PASSWORD,
     "name": "張小華", "note": "專五，可以產生自傳"},
    {"role": "student", "label": "學生", "username": BLANK_STUDENT_NO, "password": DEMO_PASSWORD,
     "name": "示範新同學", "note": "空白帳號，從頭示範"},
    {"role": "teacher", "label": "導師", "username": "teacher01", "password": DEMO_PASSWORD,
     "name": "陳導師", "note": "負責資管科三甲、五甲"},
    # 12-03 使用者：報告時三位老師要能直接登入（帳號是 roster_seed 依名單順序建的 t_04、t_08、t_09；
    # 導師班級由下面 _seed_report_advisors() 在重建資料庫時一併指派）
    {"role": "teacher", "label": "導師", "username": "t_09", "password": DEMO_PASSWORD,
     "name": "楊景琦", "note": "負責五資五孝"},
    {"role": "teacher", "label": "導師", "username": "t_08", "password": DEMO_PASSWORD,
     "name": "李栢松", "note": "負責五資五忠"},
    {"role": "teacher", "label": "導師", "username": "t_04", "password": DEMO_PASSWORD,
     "name": "彭賓鈺", "note": "負責五資五忠"},
    {"role": "staff", "label": "科辦主任", "username": "chief01", "password": DEMO_PASSWORD,
     "name": "陳主任", "note": "核准表單上架、看科辦操作紀錄"},
    {"role": "staff", "label": "科辦", "username": "staff01", "password": DEMO_PASSWORD,
     "name": "林科助", "note": "科助：審核、上架表單"},
]

# 管理員密碼改由 .env 的 DEMO_ADMIN_PASSWORD 設定；沒設才沿用示範密碼（啟動時會提醒）
ADMIN_PASSWORD = os.environ.get("DEMO_ADMIN_PASSWORD") or DEMO_PASSWORD
# 2026-11-29 使用者：通行金鑰與「管理員一定要第二步驗證」還沒實測完，先拿出來，管理員照舊走快速登入。
# 程式保留（資料庫遷移有前後順序，不能整段撤掉）；實測通過後在 .env 設 DEMO_ADMIN_SECOND_STEP=1 就恢復（風險評鑑 R1、R4）。
ADMIN_SECOND_STEP = os.environ.get("DEMO_ADMIN_SECOND_STEP", "").strip().lower() in ("1", "true", "yes")
CUSTOM_ADMIN_PASSWORD = bool(os.environ.get("DEMO_ADMIN_PASSWORD"))
DEMO_ACCOUNTS.append(
    # 開第二步驗證時管理員不放密碼：不出現在快速登入，要自己輸入密碼並通過第二步驗證。
    # 2026-11-29 檢視：.env 設了自己的 DEMO_ADMIN_PASSWORD 也不放，否則這組密碼會印在公開登入頁上
    {"role": "admin", "label": "管理者", "username": "admin",
     # 12-01 使用者：登入頁的「管理者」快速登入拿掉（公開網址也看得到帳號密碼）。管理員一律自己輸入密碼登入
     "password": None, "name": "系統管理者"})


# 12-03 使用者在「導師班級指派」頁指派的三位老師（展示資料庫每次重開都重建，不寫在這裡重開就不見）
# 12-03 修正：學年度要填「今年的學年度」115，不是這班的入學年度 111。導師端只認本學年度的指派
# （app/services/teacher_scope.py），填 111 的話三位老師登入後一個學生都看不到，指派頁也會警告這班沒有導師。
REPORT_ADVISORS = (("楊景琦", "五資五孝", 115), ("李栢松", "五資五忠", 115), ("彭賓鈺", "五資五忠", 115))


def _seed_report_advisors():
    """替快速登入的三位老師指派班級；已經指派過的跳過。要在 roster_seed.seed() 之後呼叫。"""
    for name, class_name, school_year in REPORT_ADVISORS:
        teacher = User.query.filter_by(display_name=name, role="teacher").first()
        if teacher and not ClassAdvisor.query.filter_by(teacher_id=teacher.id, class_name=class_name,
                                                        school_year=school_year).first():
            db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name=class_name, school_year=school_year))
    db.session.commit()


def local_admin_quick_password():
    """只在伺服器電腦上（localhost）顯示的管理員快速登入要帶哪組密碼；None 表示不顯示。
    - 第二步驗證關、用自己的密碼：公開登入頁不列，只有本機列（帶自己的密碼）。
    - 第二步驗證開、沿用示範密碼：本機列（之後仍要第二步驗證）。
    - 其他情況：公開清單已經有管理員，或設了自己的密碼又要第二步，就不列。"""
    return None  # 12-01 使用者：連伺服器電腦上也不放管理者快速登入

# 展示資料庫每次重開都重建：管理員的驗證碼、備用碼、通行金鑰在重建前讀出、重建後寫回（風險評鑑 R5）
ADMIN_SECURITY_TABLES = {"user_backup_codes": ("code_hash", "used_at", "created_at"),
                         "user_passkeys": ("credential_id", "public_key", "sign_count", "name", "rp_id",
                                           "created_at", "last_used_at")}


def read_admin_security(db_path):
    """從舊的展示資料庫讀出管理員的第二步驗證設定；沒有就回傳 None。只讀，不改檔。"""
    import sqlite3
    if not Path(db_path).is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        row = con.execute("SELECT id, two_factor_secret, two_factor_enabled_at, two_factor_last_counter "
                          "FROM users WHERE username = 'admin'").fetchone()
        if not row or not row[1] or not row[2]:
            return None
        saved = {"secret": row[1], "enabled_at": row[2], "last_counter": row[3]}
        tables = {name for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for table, columns in ADMIN_SECURITY_TABLES.items():
            saved[table] = ([dict(zip(columns, r)) for r in
                             con.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE user_id = ?", (row[0],))]
                            if table in tables else [])
        return saved
    except sqlite3.Error:
        return None
    finally:
        con.close()


def restore_admin_security(saved):
    """把 read_admin_security 讀出的設定寫回新建的展示資料庫。金鑰解不開（換了 SECRET_KEY）就放棄。"""
    from datetime import datetime
    from app.models import UserBackupCode, UserPasskey
    from app.services import two_factor
    if not saved:
        return False
    if two_factor.decrypt_secret(saved["secret"]) is None:
        print("注意：管理員驗證碼金鑰解不開（SECRET_KEY 或 TWO_FACTOR_KEY 改過），要在伺服器電腦上重新綁定。")
        return False

    def as_time(value):
        return datetime.fromisoformat(value) if isinstance(value, str) else value

    admin = User.query.filter_by(username="admin").one()
    admin.two_factor_secret = saved["secret"]
    admin.two_factor_enabled_at = as_time(saved["enabled_at"])
    admin.two_factor_last_counter = saved["last_counter"]
    for row in saved.get("user_backup_codes", []):
        db.session.add(UserBackupCode(user_id=admin.id, code_hash=row["code_hash"], used_at=as_time(row["used_at"]),
                                      created_at=as_time(row["created_at"])))
    for row in saved.get("user_passkeys", []):
        db.session.add(UserPasskey(user_id=admin.id, credential_id=row["credential_id"], public_key=row["public_key"],
                                   sign_count=row["sign_count"] or 0, name=row["name"], rp_id=row["rp_id"],
                                   created_at=as_time(row["created_at"]), last_used_at=as_time(row["last_used_at"])))
    db.session.commit()
    return True


SAMPLE_DIR = Path(os.environ.get("DEMO_SAMPLE_DIR") or "D:/democase/ai/docs/OCR測試資料")


def seed_sample_files(student):
    """專五示範學生：把 docs/OCR測試資料 裡的假證照照片、假成績單當成已確認的原始檔帶進來（資料夾不存在就略過）。
    履歷頁可以一鍵把它們加到圖片收納匣、放進證照圖片與成績單。國際證照沒有範例檔，要學生自己在履歷上填。"""
    if not SAMPLE_DIR.is_dir():
        return
    from hashlib import sha256
    from app.models import SourceDocument
    from app.services import storage_service

    def add_document(filename, kind):
        path = SAMPLE_DIR / filename
        if not path.is_file():
            return None
        data = path.read_bytes()
        location = storage_service.save(data, student.id, "learning-profile", filename)
        document = SourceDocument(owner_id=student.id, document_type=kind, display_name=filename, file_path=location,
                                  sha256=sha256(data).hexdigest(), status="confirmed")
        db.session.add(document)
        db.session.flush()
        return document

    certs = [("電腦軟體應用丙級", "丙級", "電腦軟體應用丙級.png", date(2023, 5, 20)),
             ("電腦硬體裝修丙級", "丙級", "電腦硬體裝修丙級.png", date(2023, 11, 13)),
             ("會計事務丙級-資訊項", "丙級", "會計事務-資訊項丙級.png", date(2024, 4, 12)),
             ("電腦軟體應用乙級", "乙級", "電腦軟體應用乙級.png", date(2025, 8, 21))]
    for name, level, filename, day in certs:
        document = add_document(filename, "credential")
        record = CredentialRecord.query.filter_by(student_id=student.id, credential_name=name).first()
        if record is None:
            record = CredentialRecord(student_id=student.id, credential_name=name, level=level, issuing_organization="勞動部",
                                      issue_date=day, confirmation_status="confirmed")
            db.session.add(record)
        if document is not None:
            record.source_document_id = document.id
    add_document("7-1~3年級成績單.png", "transcript")


def ensure_blank_student():
    """空白帳號（2026-11-30 使用者）：只有帳號與班級，沒有成績、證照、經歷，報告時現場從頭示範。僅為測試資料。

    沿用既有展示資料庫時也要補上（快速登入列了它）；已經有就不動。回傳有沒有新建。
    """
    if (User.query.filter_by(username=BLANK_STUDENT_NO).first()
            or StudentProfile.query.filter_by(student_no=BLANK_STUDENT_NO).first()):
        return False
    user = User(username=BLANK_STUDENT_NO, display_name="示範新同學", role="student")
    user.set_password(DEMO_PASSWORD)
    db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=user.id, student_no=BLANK_STUDENT_NO, class_name="資管科五甲",
                                  admission_year=111))
    db.session.commit()
    return True


def seed():
    student = User(username="113534901", display_name="王小明", role="student")
    teacher = User(username="teacher01", display_name="陳導師", role="teacher")
    admin = User(username="admin", display_name="系統管理者", role="admin")
    staff = User(username="staff01", display_name="林科助", role="staff", job_title="科助")
    chief = User(username="chief01", display_name="陳主任", role="staff", job_title="主任")  # 僅為測試資料
    for user in (student, teacher, admin, staff, chief):
        user.set_password(ADMIN_PASSWORD if user is admin else DEMO_PASSWORD)
        db.session.add(user)
    db.session.flush()
    db.session.add(StudentProfile(user_id=student.id, student_no="113534901", class_name="資管科三甲", admission_year=113))

    courses = [
        # 前四門和假成績單（scripts/make_fake_transcript.py）同名、同年級學期、同分數，上傳後認得是同一門課（B26）
        (1, "上", "資訊科技", 3, 86), (1, "下", "程式設計", 3, 88), (1, "下", "國文", 2, 83),
        (1, "下", "網頁設計", 3, 93), (2, "上", "資料庫管理實務(SQL)", 3, 85), (3, "上", "系統分析與設計", 3, 79),
    ]
    for year, semester, name, credits, score in courses:
        db.session.add(LearningCourseRecord(
            student_id=student.id, school_year=year, semester=semester, course_name=name,
            normalized_course_name="".join(name.split()), credits=credits, score=score,
        ))
    db.session.add(CredentialRecord(student_id=student.id, credential_name="電腦軟體應用丙級", level="丙級",
                                    issuing_organization="勞動部", issue_date=date(2025, 5, 20)))
    db.session.add(CredentialRecord(student_id=student.id, credential_name="網頁設計乙級", level="乙級",
                                    issuing_organization="勞動部", issue_date=date(2025, 11, 2)))
    # 最後一筆還沒確認：展示「確認過的經歷才會被 AI 寫進自傳」
    records = [
        ("activity", 1, 1, "資管科迎新宿營", "擔任小隊輔，帶領新生認識校園。", "confirmed"),
        ("service", 2, 1, "資訊週志工", "協助活動報到與場地引導。", "confirmed"),
        ("leadership", 2, 2, "班級學藝股長", "負責班級公告與學習資料整理。", "confirmed"),
        ("activity", 3, 1, "校園黑客松", "三人一組，兩天內完成活動報名網站。", "draft"),
    ]
    for category, year, semester, title, description, status in records:
        db.session.add(Portfolio(student_id=student.id, category=category, school_year=year, semester=semester,
                                 title=title, description=description, status=status))
    db.session.commit()

    # 主線後半：校系資料、導師班級，以及一位已送導師確認的同學
    import_seed_programs()
    # 展示用：再補上 PDF 裡所有國立校系，讓「選很多校系」的畫面有足夠的資料
    import_seed_programs(PROJECT_ROOT / "app" / "content" / "admission_demo_national_116.csv")
    # 2026-11-13：同一份 PDF 附錄裡的私立校系（目標校系地圖才會有私立學校）
    import_seed_programs(PROJECT_ROOT / "app" / "content" / "admission_demo_private_116.csv")
    import_seed_programs(PROJECT_ROOT / "app" / "content" / "admission_demo_night_private_115.csv")  # 2026-11-13 私立二技進修部
    import_seed_programs(PROJECT_ROOT / "app" / "content" / "admission_demo_dayapply_115.csv")
    # 插大（轉學考）：北中南資訊相關科系的示範資料（官方簡章，見 CSV 的出處欄）
    import_transfer_programs()
    # 2026-12-17 使用者決定：全站統一用 115 學年度簡章，116 的資料留著，管理員在「年度資料檢查」可以切換
    from app.services import admission_year
    admission_year.switch(115, None)
    from app.services import school_directory
    from app.services import technical_bonus_calc  # 12-02 技優簡章附錄二對照表（優待加分照簡章規則算）
    print(f"附錄二對照表：匯入 {technical_bonus_calc.import_seed()} 列")
    school_directory.import_defaults()  # 學校名錄：地區、座標、官網、招生網站（目標校系的地圖用）
    db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科三甲", school_year=115))
    classmate = User(username="113534902", display_name="林小美", role="student")
    classmate.set_password(DEMO_PASSWORD)
    db.session.add(classmate)
    db.session.flush()
    db.session.add(StudentProfile(user_id=classmate.id, student_no="113534902", class_name="資管科三甲", admission_year=113))
    db.session.add(LearningCourseRecord(student_id=classmate.id, school_year=1, semester="上", course_name="資訊科技",
                                        normalized_course_name="資訊科技", credits=3, score=90))
    # 113 學年度課綱的資訊類專業科目各一門，學群才判斷得出來（課名都要在科目表裡，B26）
    for year, semester, name, score in ((1, "下", "程式設計", 88), (2, "上", "網頁設計", 85), (2, "下", "管理資訊系統", 82)):
        db.session.add(LearningCourseRecord(student_id=classmate.id, school_year=year, semester=semester, course_name=name,
                                            normalized_course_name=name, credits=3, score=score))
    db.session.add(CredentialRecord(student_id=classmate.id, credential_name="電腦軟體應用丙級", level="丙級",
                                    issuing_organization="勞動部", issue_date=date(2025, 4, 12)))
    db.session.add(Portfolio(student_id=classmate.id, category="competition", school_year=2, semester=2,
                             title="全國商業類技藝競賽 佳作", description="電腦軟體應用組。", status="confirmed"))
    # 從學校獎懲記錄匯入的科上派服務
    service_record = Portfolio(student_id=classmate.id, category="service", school_year=2, semester=1,
                               title="1141學期協助資管科麗山國中社團活動共1次", description="2025/12/30 嘉獎1次",
                               source="award_record", status="confirmed")
    db.session.add(service_record)
    db.session.flush()
    program = (AdmissionProgram.query.filter_by(program_code="208003")
               .order_by(AdmissionProgram.admission_year.desc()).limit(1).one())
    db.session.add(StudentTarget(student_id=classmate.id, rule_version_id=program.id, preference_rank=1))
    _seed_senior(teacher, program)  # 專五學生：示範產生自傳與修改草稿頁的拖放（2026-11-13，B10）
    # 2026-11-13 不放合成表單：表單由科辦按「從學校網站更新表單」抓真的，沒有的請學生到科辦拿紙本
    db.session.flush()
    _seed_my_data_samples(student, classmate, User.query.filter_by(username="111534903").one())
    _seed_readiness_categories(student, classmate, User.query.filter_by(username="111534903").one())
    # 示範學生用假學號（113 學年入學＝專三），不綁學校信箱：真的學生用學校 Google 登入時會建立自己的帳號
    db.session.commit()
    review_snapshot_service.request_review(classmate, program)  # 送審時存快照
    ensure_blank_student()
    _seed_notifications(student, classmate, teacher, (staff, chief))


def _seed_my_data_samples(*students):
    """「我的資料」改版的示範：每位示範學生各一筆實習、一筆學習檔案。內容合成，僅為測試資料。

    要在 `_seed_senior` 之後呼叫（專五學生要先建好）；專五學生放 5 年級，其他學生放 3 年級。
    """
    rows = [
        ("internship", "暑期實習：資訊部門助理（僅為測試資料）", "合成的實習紀錄：協助整理設備清單與使用手冊。"),
        ("coursework", "資料庫課程期末報告（僅為測試資料）", "合成的學習檔案：以範例資料設計簡單的資料表並完成查詢。"),
    ]
    for student in students:
        grade = 5 if student.username == "111534903" else 3
        for category, title, description in rows:
            db.session.add(Portfolio(student_id=student.id, category=category, school_year=grade, semester=1,
                                     title=title, description=description, status="confirmed"))


# 11-29 老師試用：示範學生準備度有類別是 0（例如專題、競賽），看不出系統怎麼算。
# 每一類補一筆合理的已確認示範經歷；只補「這位學生還沒有」的類別，不動其他函式建好的資料。內容合成，僅為測試資料。
READINESS_FILL_ROWS = {
    "activity": ("資管科資訊週闖關活動（僅為測試資料）", "擔任關主，設計程式小遊戲讓學弟妹闖關。",
                 "負責關卡題目與計分表", "兩天約 150 人次參加"),
    "competition": ("校內程式設計比賽 佳作（僅為測試資料）", "兩人一組，限時完成資料排序與查詢的題目。",
                    "負責寫程式與測試", "全校 24 隊，獲得佳作"),
    "service": ("社區長者手機教學志工（僅為測試資料）", "到社區據點教長者使用通訊軟體與辨識詐騙訊息。",
                "負責一對一教學與整理講義", "共 12 小時、服務 10 位長者"),
    "leadership": ("班級資訊股長（僅為測試資料）", "負責班級電腦設備登記與線上表單整理。",
                   "整理班級雲端資料夾與表單", "一學年、維護 6 份班級表單"),
    "project": ("實務專題：校園失物招領網站（僅為測試資料）", "三人一組，用 Flask 與 MySQL 做失物登記、搜尋與認領流程。",
                "負責資料庫設計與後端程式", "完成 5 個功能頁、校內 20 人試用"),
}


def _seed_readiness_categories(*students):
    """讓每位示範學生的準備度每一類（活動、競賽、服務學習、幹部、專題作品）都至少一筆已確認資料。

    要在 `_seed_senior`、`_seed_my_data_samples` 之後呼叫；學生已經有該類資料就跳過，方便和其他示範資料合併。
    """
    for student in students:
        have = {record.category for record in Portfolio.query.filter_by(student_id=student.id).all()
                if record.status == "confirmed"}
        grade = 5 if student.username == "111534903" else 3
        for category, (title, description, role, achievement) in READINESS_FILL_ROWS.items():
            if category in have:
                continue
            db.session.add(Portfolio(student_id=student.id, category=category, school_year=grade - 1, semester=2,
                                     title=title, description=description, role=role, achievement=achievement,
                                     status="confirmed"))
    db.session.flush()


def _seed_notifications(student, classmate, teacher, staff_users):
    """示範通知（2026-11-17 使用者要求）：展示站一啟動，學生、導師、科辦點「通知」就有內容可看。

    內容都對應上面已經建好的示範資料；用 notify_key 標成 demo:，和系統自己產生的通知分開。僅為測試資料。
    """
    senior = User.query.filter_by(username="111534903").one()
    rows = [
        (student, "welcome", "歡迎使用學習歷程系統：先看看想去的學校，備審要準備什麼。", "/student/targets"),
        (student, "graduation", "畢業門檻工作台已整理好你的學分與證照進度，請查看。", "/student/graduation-check"),
        (classmate, "review", "你的目標校系資料已送導師確認。", "/student/targets"),
        (senior, "graduation", "畢業門檻工作台已整理好你的學分與證照進度，請查看。", "/student/graduation-check"),
        (senior, "autobiography", "五年資料已經齊全，可以開始準備自傳與備審資料。", "/student/targets"),
        (teacher, "review", f"{classmate.display_name} 已送出目標校系資料，請確認。", f"/teacher/students/{classmate.id}"),
        (teacher, "senior", f"{senior.display_name} 專五，請留意畢業門檻進度。", f"/teacher/students/{senior.id}"),
    ]
    for user, key, message, link in rows:
        db.session.add(Notification(recipient_id=user.id, notify_key=f"demo:{key}", message=message, link=link))
    # 展示站預設用新版版面（學生左側欄）；程式預設仍是關，管理員「功能開關」可切回舊版。
    # 11-29 使用者：公開站學生端還是頂端選單，要換成側邊選單。要舊版就在 .env 設 DEMO_NEW_LAYOUT=0。
    from app.models import SystemSetting
    if os.environ.get("DEMO_NEW_LAYOUT", "1") != "0" and not SystemSetting.query.filter_by(key="show_new_layout").first():
        db.session.add(SystemSetting(key="show_new_layout", value="1"))
    db.session.commit()


def _seed_senior(teacher, program):
    """專五學生（111 學年入學）：五年資料齊全、已選目標校系、還沒寫自傳。僅為測試資料。"""
    senior = User(username="111534903", display_name="張小華", role="student")
    senior.set_password(DEMO_PASSWORD)
    db.session.add(senior)
    db.session.flush()
    db.session.add(StudentProfile(user_id=senior.id, student_no="111534903", class_name="資管科五甲", admission_year=111))
    db.session.add(ClassAdvisor(teacher_id=teacher.id, class_name="資管科五甲", school_year=115))
    _seed_senior_courses(senior)
    for name, level, day in (("電腦軟體應用丙級", "丙級", date(2023, 5, 20)), ("網頁設計乙級", "乙級", date(2024, 11, 2)),
                             ("資料庫應用乙級", "乙級", date(2025, 6, 15))):
        db.session.add(CredentialRecord(student_id=senior.id, credential_name=name, level=level, issuing_organization="勞動部",
                                        issue_date=day, confirmation_status="confirmed"))
    seed_sample_files(senior)
    records = [
        ("competition", 3, 2, "全國技藝競賽 網頁設計職類 第三名", "獨立完成購物網站前後端。"),
        ("competition", 4, 1, "校園黑客松 最佳技術獎", "三人一組，負責後端 API 與資料庫設計。"),
        ("activity", 2, 1, "資管科資訊週", "擔任工作人員，協助程式體驗攤位。"),
        ("leadership", 3, 1, "資管科學會 活動長", "規劃迎新與資訊週活動。"),
        ("service", 4, 2, "社區長者手機教學志工", "教長者使用通訊軟體與防詐騙。"),
    ]
    for category, year, semester, title, description in records:
        db.session.add(Portfolio(student_id=senior.id, category=category, school_year=year, semester=semester,
                                 title=title, description=description, status="confirmed"))
    db.session.add(StudentTarget(student_id=senior.id, rule_version_id=program.id, preference_rank=1))
    # 12-02 收藏與志願序：張小華另外收藏 2 個資管相關校系（收藏不限數量、不能產生備審，僅為測試資料）
    from app.services.admission_service import published_programs
    from app.services.transfer_exam import is_transfer
    liked = [p for p in published_programs() if p.id != program.id and not is_transfer(p)
             and "資訊管理" in (p.department_name or "")][:2]
    for other in liked:
        db.session.add(StudentTarget(student_id=senior.id, rule_version_id=other.id, is_favorite=True))
    db.session.flush()
    _seed_senior_autobiography(senior, program)


# 示範自傳（僅為測試資料）：寫法參考學長姐的備審作品——有主張的小標題、先講具體的事、再講做了什麼、最後寫體會。
SENIOR_AUTOBIOGRAPHY = [
    ("從拆遊戲設定，走進資訊管理",
     "我從小就喜歡研究電腦遊戲的設定檔，國中時第一次用試算表幫班上整理段考成績，發現資料排整齊之後，"
     "老師和同學做決定都快了很多。進入資管科後，我在專一的資訊科技課第一次寫出會自己計算的表單，"
     "那時我才知道，資訊管理不只是會用電腦，而是把零散的資料變成能幫人做決定的工具。這也是我想繼續就讀資訊管理系的原因。"),
    ("在競賽裡，學會把需求做成系統",
     "專三參加全國技藝競賽網頁設計職類，我一個人負責購物網站的前端與後端。比賽前兩個月，我每天放學留下來練一題，"
     "從畫面切版、資料表設計到結帳流程都反覆測試，最後拿到第三名。這段經驗讓我學會先把需求拆成小步驟，"
     "再一步一步驗證，而不是一開始就急著寫程式。"),
    ("用證照，打穩資料與網頁的基礎",
     "我陸續考取電腦軟體應用丙級、網頁設計乙級與資料庫應用乙級。準備資料庫乙級時，我把歷屆術科整理成自己的筆記，"
     "遇到不懂的 SQL 語法就實際建資料表測試。這些證照不只是成績，更讓我在專題裡能獨立負責資料庫設計。"),
    ("在學會與志工服務中，練習溝通",
     "專三擔任資管科學會活動長，規劃迎新與資訊週，需要和老師、廠商與同學協調時間與預算。"
     "專四到社區教長者用手機，我發現寫程式之外，能用對方聽得懂的話說明，才是真正解決問題。"),
    ("未來規劃：補強資料分析，成為懂需求的開發者",
     "進入二技後，我想補強資料分析與系統分析，修習資料探勘與專案管理相關課程，並參與實務專題。"
     "畢業後希望成為能和使用者溝通需求、再把需求做成好用系統的開發人員。"),
]


def _seed_senior_courses(senior):
    """專五示範學生專一到專四的課（僅為測試資料，分數是編的）。

    專一到專三照展示用成績單的學期與學分排（app/content/demo_senior_courses.py），課名用 111 學年度修業科目表的寫法：
    報告時用這個帳號再上傳那份成績單，同學期同一門課會更新原本那一筆，學分不會變兩倍（12-01 深度實測第 1 項）。
    專四是成績單沒有的課，從科目表補：必修全放、選修放 8 門。"""
    from app.content.demo_senior_courses import SENIOR_TRANSCRIPT_COURSES
    from app.services.eligibility_service import CURRICULUM_FILE, load_curriculum, normalize_course_name
    from app.services.graduation_check_service import ELECTIVE_CATEGORIES, REQUIRED_CATEGORIES
    # 自傳示範內容提到的幾門課，分數固定
    fixed = {"資訊科技": 92, "程式設計": 90, "網頁設計": 88, "管理資訊系統": 85, "資料庫管理實務(SQL)": 91,
             "系統分析與設計": 87, "資料結構": 84, "實務專題": 95}
    rows = list(SENIOR_TRANSCRIPT_COURSES)
    table = load_curriculum(CURRICULUM_FILE).get(111) or {}
    taken = {normalize_course_name(name) for _, _, name, _ in rows}
    # 專四不放：每學期都有的共同科目（專一到專三已經有）、進階通識、校外實習與微學分
    skip = ("進階分類通識", "校外實習", "微學分", "一般科目必修", "校定必修")
    rest = [entry for key, entry in table.items() if key not in taken and entry["category"] not in skip]
    required = [entry["name"] for entry in rest if entry["category"] in REQUIRED_CATEGORIES]
    elective = [entry["name"] for entry in rest if entry["category"] in ELECTIVE_CATEGORIES][:8]
    for index, name in enumerate(required + elective):
        rows.append((4, "上" if index % 2 == 0 else "下", name, 3))
    for index, (year, semester, name, credits) in enumerate(rows):
        db.session.add(LearningCourseRecord(student_id=senior.id, school_year=year, semester=semester, course_name=name,
                                            normalized_course_name="".join(name.split()), credits=credits,
                                            score=fixed.get(name, 70 + (index * 7) % 26), confirmation_status="confirmed"))


def _seed_senior_autobiography(senior, program):
    from app.models import LearningProfileOutput
    from app.services import autobiography_service
    facts = autobiography_service.build_facts(senior, program)
    content = {
        "program_id": program.id, "answers": {}, "kept_paragraphs": [],
        "paragraphs": [{"title": title, "text": text, "sources": []} for title, text in SENIOR_AUTOBIOGRAPHY],
        "facts": facts["items"], "provider": "manual", "edited": True, "version": 1,
        "editor_id": senior.id, "editor_role": "student", "based_on": None,
    }
    db.session.add(LearningProfileOutput(student_id=senior.id, output_type=autobiography_service.OUTPUT_TYPE,
                                         content_json=content,
                                         source_snapshot_json={"program_id": program.id, "fact_count": len(facts["items"])}))


class DemoRequestHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        path = getattr(self, "path", "")
        if unquote(path).startswith("/calendar/"):
            # 請求已處理完成，只隱藏展示站存取日誌中的私密網址。
            self.path = "/calendar/[redacted].ics"
        super().log_request(code, size)


# 既有的展示資料庫是 create_all 建的、沒有遷移紀錄：新版加的欄位在這裡補上（只加可空白的新欄位，不改不刪資料）
NEW_COLUMNS = {"announcements": (("event_start", "DATE"), ("event_end", "DATE")),  # 2026-11-27 校內公告日期
               "users": (("password_unset", "BOOLEAN NOT NULL DEFAULT 0"),  # 2026-11-29 備用密碼
                         ("session_version", "INTEGER NOT NULL DEFAULT 0")),  # 2026-12-28 登出後舊 cookie 失效
               "student_profiles": (("deferred_graduation", "BOOLEAN NOT NULL DEFAULT 0"),),  # 2026-11-29 延畢生
               "student_targets": (("is_favorite", "BOOLEAN NOT NULL DEFAULT 0"),),  # 2026-12-02 收藏與志願序
               "source_documents": (("page_rotation", "INTEGER NOT NULL DEFAULT 0"),),
               "attendance_summaries": (("source", "VARCHAR(10)"),),  # 2026-12-27 缺曠是誰匯入的  # 2026-12-02 PDF 轉向
               "curriculum_courses": (("term_credits_json", "JSON"),)}  # 2026-12-28 修業科目表各學期學分


def split_preferences_over_limit():
    """12-02 收藏與志願序：志願序超過 5 所的學生，依原本順序前 5 所留下，其餘改成收藏（不刪資料）。"""
    from app.services import target_preferences
    moved = 0
    for student_id in {row.student_id for row in StudentTarget.query.filter_by(is_favorite=False)}:
        moved += target_preferences.split_over_limit(db.session.get(User, student_id))
    db.session.commit()
    if moved:
        print(f"志願序超過 5 所：{moved} 筆改成收藏")


def _seed_agent_demo():
    """簡章 Agent 頁的示範內容（僅為測試資料，不連網路）：2 個官方來源、3 筆偵測到的更新、3 次執行紀錄，
    以及 1 個等管理員核准的候選校系（和目前版本只差兩項配分，用來示範「發現變動先列出來，核准才生效」）。"""
    from app.models import AdmissionProgram, AdmissionRequirementItem
    from app.services import admission_agent_service as agent
    admin = User.query.filter_by(username="admin").first()
    program = (AdmissionProgram.query.filter_by(status="published", school_name="國立臺北商業大學")
               .filter(AdmissionProgram.department_name.like("資訊管理系%"))
               .order_by(AdmissionProgram.admission_year.desc(), AdmissionProgram.id).first())
    if not admin or not program or agent.PublicSource.query.first():
        return
    pages = [
        ("國立臺北商業大學 二技招生資訊（示範）", program.source_url or "https://www.ntub.edu.tw/",
         ["<html><body><h1>二技招生資訊</h1><p>示範內容：第一次檢查。</p></body></html>",
          "<html><body><h1>二技招生資訊</h1><p>示範內容：公告新學年度簡章，配分有調整。</p></body></html>"]),
        ("技專校院招生委員會聯合會 二技甄審（示範）", "https://www.jctv.ntut.edu.tw/",
         ["<html><body><h1>二技技優甄審</h1><p>示範內容：第一次檢查。</p></body></html>"]),
    ]
    for name, url, versions in pages:
        source = agent.add_source(name, url=url)
        for html in versions:
            agent.check_source(source, admin, content=html.encode("utf-8"), content_type="text/html")
    items = sorted(program.items, key=lambda item: item.sort_order or 0)
    if len(items) < 2 or items[0].weight_percent < 10:
        return
    # 同一個志願代碼已經有好幾個學年度的版本：候選用「目前最新的學年度＋1」，不會和既有資料撞號
    next_year = max(row.admission_year for row in AdmissionProgram.query.filter_by(program_code=program.program_code)) + 1
    candidate = AdmissionProgram(
        program_code=program.program_code, admission_year=next_year,
        school_name=program.school_name, department_name=program.department_name,
        admission_category=program.admission_category, source_url=program.source_url,
        source_note="示範用的候選資料（僅為測試資料，不是真的簡章）：Agent 發現配分有變動，等管理員核准",
        status="candidate", data_origin="agent", checked_at=date.today(), highlights=program.highlights)
    db.session.add(candidate)
    db.session.flush()
    for index, item in enumerate(items):
        weight = item.weight_percent + (-5 if index == 0 else 5 if index == 1 else 0)
        db.session.add(AdmissionRequirementItem(
            rule_version_id=candidate.id, source_item_name=item.source_item_name, weight_percent=weight,
            mapped_categories=item.mapped_categories, mapping_status="pending", sort_order=item.sort_order,
            requirement=item.requirement))
    db.session.commit()


def add_missing_columns():
    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    with db.engine.begin() as connection:
        for table, columns in NEW_COLUMNS.items():
            if table not in tables:
                continue
            have = {column["name"] for column in inspector.get_columns(table)}
            for name, kind in columns:
                if name not in have:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {kind}"))
                    print(f"資料庫補欄位：{table}.{name}")


def _seed_roster_records():
    """高峰名單的學生補上假的成績與證照（12-01 系統評價：377 位名單學生沒有資料，主任看到「391 件要處理」、達成率整張 0%）。
    課名取自各屆修業科目表，學分、分數、證照都是編的（僅為測試資料）。年級越高修得越多；少數科目不及格、少數人證照不足，
    名單才看得出差別。只在展示站做：正式資料庫灌名單用的 roster_seed 不放成績。已經有成績的學生不動。"""
    import random
    from app.services.eligibility_service import CURRICULUM_FILE, load_curriculum
    from app.services.graduation_check_service import ELECTIVE_CATEGORIES, REQUIRED_CATEGORIES
    from app.services.journey_service import academic_year_of
    from app.services.roster_seed import TEST_MARK
    curriculum = load_curriculum(CURRICULUM_FILE)
    if not curriculum:
        return
    current = academic_year_of(date.today())
    rng = random.Random(20261201)
    certificates = [("電腦軟體應用丙級", "丙級"), ("電腦硬體裝修丙級", "丙級"), ("網頁設計丙級", "丙級"), ("電腦軟體應用乙級", "乙級")]
    certificate_range = {1: (0, 0), 2: (0, 1), 3: (1, 2), 4: (2, 3), 5: (2, 4), 6: (1, 2)}  # 6＝延畢生：多半卡在證照
    has_courses = {row[0] for row in db.session.query(LearningCourseRecord.student_id).distinct()}
    course_rows, credential_rows = [], []
    students = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                .filter(User.role == "student", User.display_name.contains(TEST_MARK)).all())
    for student in students:
        if student.id in has_courses:
            continue
        year = student.student_profile.admission_year
        grade = min(max(current - year + 1, 1), 6)
        terms_done = min((grade - 1) * 2, 10)  # 這學期還沒結束，不算
        table = curriculum.get(year) or curriculum[max(curriculum)]
        required = [entry["name"] for entry in table.values() if entry["category"] in REQUIRED_CATEGORIES]
        elective = [entry["name"] for entry in table.values() if entry["category"] in ELECTIVE_CATEGORIES]
        # 專四結束時通常已修完八成多（專五課少、有實習）；大約一成的學生進度落後、一成多有 1～2 科不及格，名單才有差別
        share = {0: 0, 2: 0.22, 4: 0.45, 6: 0.68, 8: 0.86, 10: 0.97}[terms_done]
        behind = rng.random() < 0.1
        failing = rng.sample(range(60), rng.randint(1, 2)) if rng.random() < 0.12 else []
        picked = (required[:round(len(required) * share * (0.8 if behind else rng.uniform(0.95, 1.0)))]
                  + elective[:round(13 * share * rng.uniform(0.6, 1.0))])
        for index, name in enumerate(picked):
            term = index * terms_done // len(picked)
            course_rows.append({
                "student_id": student.id, "school_year": term // 2 + 1, "semester": "上" if term % 2 == 0 else "下",
                "course_name": name, "normalized_course_name": "".join(name.split()),
                "credits": 3 if name in elective else (3, 3, 3, 3, 4)[index % 5],
                "score": rng.randint(40, 59) if index in failing else rng.randint(60, 98),
                "confirmation_status": "confirmed"})
        low, high = certificate_range[grade]
        count = rng.randint(low, high)
        if grade == 5 and count < 3 and rng.random() < 0.6:
            count = 3  # 專五大多已有三張，留少數人證照不足
        for name, level in certificates[:count]:
            credential_rows.append({"student_id": student.id, "credential_name": name, "level": level,
                                    "issuing_organization": "勞動部", "issue_date": date(year + 1912, 5, 20),
                                    "confirmation_status": "confirmed"})
    if course_rows:
        db.session.bulk_insert_mappings(LearningCourseRecord, course_rows)
    if credential_rows:
        db.session.bulk_insert_mappings(CredentialRecord, credential_rows)
    db.session.commit()
    print(f"名單學生的假成績：{len(course_rows)} 筆課程、{len(credential_rows)} 張證照")


def mark_deferred_demo():
    """11-29 延畢生：把高峰名單的 6 位延畢生標上延畢（獨立區塊，灌名單的程式由別的對話維護）。"""
    from datetime import date
    from app.services import deferred_graduation
    from app.services.journey_service import academic_year_of
    marked = deferred_graduation.mark_demo_students(academic_year_of(date.today()) - 5)
    db.session.commit()
    if marked:
        print(f"延畢生標示：{marked} 位")


def demo_storage_paths(instance, port, existing_instance=None):
    """上傳目錄與使用者回報另存檔的位置（12-28 大測試 X-11）。

    5000（預設）與沿用既有資料（DEMO_EXISTING_INSTANCE）照舊用 demo-uploads、feedback_reports.jsonl，
    展示站重開後舊的上傳檔與回報才對得上；其他埠臨時開的測試站各用各的，不會寫進共用的檔案。"""
    if existing_instance or port in SHARED_STORAGE_PORTS:
        return instance / "demo-uploads", instance / "feedback_reports.jsonl"
    return instance / f"demo-uploads-{port}", instance / f"feedback_reports-{port}.jsonl"


# 沿用共用上傳目錄與回報檔的埠：5000 預設、5097 公開展示站
SHARED_STORAGE_PORTS = (5000, 5097)
SENIOR_RESULT_COUNT = 12


def _seed_senior_results():
    """專五名單學生挑 12 位補成「畢業門檻已達成、有志願序、已回報放榜」（12-28 大測試 F-16、F-17；僅為測試資料）。

    原本全科達成率整欄 0%、備審完成率都是「—」、升學統計整頁 0：這個時間點專五還有課沒修完是正常的，
    但報告時沒有東西可以指。這裡只補資料（課程、證照、志願序、送審、放榜回報、去向），不改任何判定規則。
    要在切換學年度之後呼叫（志願要掛在本學年度的校系上）。已經有放榜回報就不再補。"""
    from datetime import datetime, timezone
    from app.models import PackageReview, StudentAdmissionResult, StudentOutcome
    from app.services import target_preferences
    from app.services.eligibility_service import CURRICULUM_FILE, load_curriculum
    from app.services.graduation_check_service import ELECTIVE_CATEGORIES, REQUIRED_CATEGORIES
    from app.services.journey_service import academic_year_of
    from app.services.roster_seed import TEST_MARK
    if StudentAdmissionResult.query.first():
        return 0
    year = academic_year_of(date.today()) - 4
    table = load_curriculum(CURRICULUM_FILE).get(year)
    programs = sorted((p for p in target_preferences.published_programs() if p.id in target_preferences.current_program_ids()),
                      key=lambda p: p.id)
    national = [p for p in programs if p.school_name.startswith("國立")][:2]
    programs = national + [p for p in programs if not p.school_name.startswith("國立")][:2]
    if not table or not programs:
        return 0
    failed = {row[0] for row in db.session.query(LearningCourseRecord.student_id).filter(LearningCourseRecord.score < 60)}
    students = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
                .filter(User.role == "student", User.display_name.contains(TEST_MARK),
                        StudentProfile.admission_year == year, StudentProfile.deferred_graduation.is_(False))
                .order_by(StudentProfile.student_no).all())
    students = [student for student in students if student.id not in failed]
    step = max(len(students) // SENIOR_RESULT_COUNT, 1)
    chosen = students[::step][:SENIOR_RESULT_COUNT]
    required = [entry["name"] for entry in table.values() if entry["category"] in REQUIRED_CATEGORIES]
    elective = [entry["name"] for entry in table.values() if entry["category"] in ELECTIVE_CATEGORIES][:13]
    certificates = [("電腦軟體應用丙級", "丙級"), ("電腦硬體裝修丙級", "丙級"), ("網頁設計丙級", "丙級")]
    # 每位一種情況，名單才看得出差別：正取並報到、備取遞補後報到、正取但還沒報到、備取等候、未錄取
    cases = [("admitted", None, False, True), ("admitted", None, False, True), ("waitlist", 3, True, True),
             ("admitted", None, False, True), ("admitted", None, False, False), ("waitlist", 5, False, False),
             ("admitted", None, False, True), ("rejected", None, False, False), ("admitted", None, False, True),
             ("waitlist", 2, True, True), ("admitted", None, False, True), ("admitted", None, False, True)]
    now = datetime.now(timezone.utc)
    for index, student in enumerate(chosen):
        have = {"".join(name.split()) for (name,) in db.session.query(LearningCourseRecord.course_name)
                .filter_by(student_id=student.id)}
        for order, name in enumerate(name for name in required + elective if "".join(name.split()) not in have):
            db.session.add(LearningCourseRecord(
                student_id=student.id, school_year=4, semester="上" if order % 2 == 0 else "下", course_name=name,
                normalized_course_name="".join(name.split()), credits=3 if name in elective else 4,
                score=70 + (order * 7) % 26, confirmation_status="confirmed"))
        held = {row.credential_name for row in CredentialRecord.query.filter_by(student_id=student.id)}
        for name, level in [item for item in certificates if item[0] not in held][:max(3 - len(held), 0)]:
            db.session.add(CredentialRecord(student_id=student.id, credential_name=name, level=level,
                                            issuing_organization="勞動部", issue_date=date(year + 1912, 5, 20),
                                            confirmation_status="confirmed"))
        program = programs[index % len(programs)]
        db.session.add(StudentTarget(student_id=student.id, rule_version_id=program.id, preference_rank=1))
        db.session.commit()
        if index % 2 == 0:  # 一半的人備審已送出、導師已確認
            review = review_snapshot_service.request_review(student, program)
            review.status, review.reviewed_at = "confirmed", now
        result, rank, promoted, enrolled = cases[index % len(cases)]
        db.session.add(StudentAdmissionResult(
            student_id=student.id, rule_version_id=program.id, result=result, waitlist_rank=rank, promoted=promoted,
            enrolled=enrolled, source="student", updated_by=student.id))
        if enrolled:
            db.session.add(StudentOutcome(student_id=student.id, kind="study", source="student", updated_by=student.id,
                                          note=f"{program.school_name}（僅為測試資料）"))
        elif result == "rejected":
            db.session.add(StudentOutcome(student_id=student.id, kind="work", source="student", updated_by=student.id,
                                          note="資訊公司助理工程師（僅為測試資料）"))
    db.session.commit()
    print(f"專五示範：{len(chosen)} 位補成門檻已達成並回報放榜")
    return len(chosen)


def main():
    port = int(os.getenv("DEMO_PORT", "5000"))
    existing_instance = os.getenv("DEMO_EXISTING_INSTANCE")
    instance = Path(existing_instance).resolve() if existing_instance else PROJECT_ROOT / "instance"
    # 不同埠號用不同資料庫檔，可以同時開兩個展示網站
    demo_db = instance / ("demo.db" if port == 5000 else f"demo-{port}.db")
    uploads, feedback_log = demo_storage_paths(instance, port, existing_instance)
    if existing_instance:
        if not demo_db.is_file() or not uploads.is_dir():
            raise SystemExit("指定的展示資料庫或上傳目錄不存在，停止啟動。")
    saved_admin = saved_decisions = None
    if not existing_instance:
        instance.mkdir(parents=True, exist_ok=True)
        saved_admin = read_admin_security(demo_db)  # 重建前先讀出管理員的驗證設定（風險評鑑 R5）
        saved_decisions = agent_results.read_decisions(demo_db)  # 12-16：管理員核准過的校系與指定表件
        try:
            demo_db.unlink(missing_ok=True)
        except PermissionError:
            demo_db = instance / f"demo-{port}-{os.getpid()}.db"
            try:
                demo_db.unlink(missing_ok=True)
            except PermissionError:
                pass
    app = create_app({
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{demo_db.as_posix()}",
        "UPLOAD_FOLDER": str(uploads),
        "FEEDBACK_LOG_PATH": str(feedback_log),  # 12-28：臨時測試站的回報不寫進共用的檔案
        "DEMO_ACCOUNTS": DEMO_ACCOUNTS,  # 登入頁顯示展示帳號；正式環境不要設定
        # 瀏覽器的 cookie 只分主機、不分埠：同時開 5020、5021 會互相蓋掉登入（10-27 實測問題 6）
        "SESSION_COOKIE_NAME": f"demo_session_{port}",
        # 示範帳號（密碼公開）不要雙重驗證（2026-11-18 使用者要求）；
        # 管理員要不要第二步驗證看 DEMO_ADMIN_SECOND_STEP（11-29 先關，見上面 ADMIN_SECOND_STEP）
        "TWO_FACTOR_REQUIRED": False,
        "ADMIN_TWO_FACTOR_REQUIRED": ADMIN_SECOND_STEP,
        "DEMO_PORT": port,
        # 11-28 使用者要求：在伺服器電腦上直接開（localhost）時，管理員也有快速登入；經公開網址看不到。
        # 只有管理員密碼沿用示範密碼時才給；在 .env 設了 DEMO_ADMIN_PASSWORD 就不顯示
        # 第二步驗證關著時，管理員已經在一般快速登入清單裡，這裡不用再多列一個
        "DEMO_ADMIN_QUICK_PASSWORD": local_admin_quick_password(),
    })
    app.config["DOCUMENT_ANALYSIS_PROVIDER"] = real_ocr_provider(app.config["DOCUMENT_ANALYSIS_PROVIDER"])
    print(f"OCR 模式：{app.config['DOCUMENT_ANALYSIS_PROVIDER']}")
    if not existing_instance:
        with app.app_context():
            db.create_all()
            seed()
            from app.services import roster_seed  # 11-28 高峰名單：老師 21、科助 1、學生 376
            roster_seed.seed()
            _seed_roster_records()  # 12-01：名單學生補上假的成績與證照（只在展示站；roster_seed 不動）
            _seed_report_advisors()  # 12-03：快速登入的三位老師重開後仍有班級
            _seed_agent_demo()  # 12-01 深度實測第 5 項：簡章 Agent 頁原本全部是 0，報告時沒有東西可以指
            mark_deferred_demo()
            # 12-16 使用者決定匯入：有指定表件的校系，一律待核准；之前核准過的照樣核准
            print("學校指定表件：新增校系 %d 個、沿用 %d 個、表件 %d 筆" % agent_results.load_school_forms())
            # 12-17 使用者決定匯入：Agent 讀到的其餘 115 學年度校系，一樣待核准
            print("其餘校系：新增 %d 個、沿用 %d 個、表件 %d 筆" % agent_results.load_school_programs())
            print("沿用之前的核准：校系 %d 個、表件 %d 筆" % agent_results.apply_decisions(saved_decisions))
            from app.services import admission_year
            admission_year.switch(115, None)        # 示範學生剛選的志願也換成 115 的同一個系
            db.session.commit()
            _seed_senior_results()  # 12-28 大測試 F-16、F-17：達成率與升學統計不再整頁 0
            kept = restore_admin_security(saved_admin)
            # 12-02 使用者：重建資料庫後把之前收到的使用者回報補回來（存在 instance/feedback_reports.jsonl）
            from app.services import feedback
            print(f"使用者回報：從檔案補回 {feedback.restore_from_file()} 則")
    else:
        with app.app_context():
            db.create_all()  # 只補新資料表（例如 11-28 的 user_passkeys），不動既有資料
            add_missing_columns()
            from app.services import technical_bonus_calc  # 12-02：對照表是簡章資料，每次啟動重匯（同學年度先清再匯）
            technical_bonus_calc.import_seed()
            split_preferences_over_limit()
            mark_deferred_demo()
            ensure_blank_student()
            kept = bool(User.query.filter_by(username="admin").first().two_factor_enabled)
    print(f"展示網站：http://127.0.0.1:{port}")
    print(f"帳號（密碼都是 {DEMO_PASSWORD}）：學生 113534901、113534902、111534903、111534501（空白）｜導師 teacher01｜科辦 staff01（科助）、chief01（主任）")
    print("管理者 admin：密碼" + ("由 .env 的 DEMO_ADMIN_PASSWORD 設定" if os.environ.get("DEMO_ADMIN_PASSWORD")
                                 else "沿用示範密碼（建議在 .env 設 DEMO_ADMIN_PASSWORD）")
          + ("，登入一定要第二步驗證。" if ADMIN_SECOND_STEP else "，第二步驗證目前關著（DEMO_ADMIN_SECOND_STEP）。"))
    print("管理者的驗證設定：" + ("已保留，照常用手機或通行金鑰登入。" if kept
                              else f"還沒綁定，請在這台電腦上開 http://localhost:{port}/admin/login 完成第一次設定。"))
    # 12-02 多人同時使用測試：全科統計算一次要 2 秒多，站剛開就有很多人登入時會互相卡住；開站時先算好
    try:
        with app.app_context():
            from app.services import meeting_stats
            meeting_stats.warm_up()
            db.session.remove()
        print("全科統計：已先算好。")
    except Exception as exc:  # noqa: BLE001  算不出來不影響開站，第一位開工作台的人會多等幾秒
        print(f"全科統計：開站時沒有先算好（{exc}），不影響使用。")
    # 12-28 大測試 L-01：同時只放幾個請求進去算，其餘排隊；上傳、轉檔、匯出、靜態檔不受限（規則寫在 scripts/demo_request_gate.py 最上面）。
    # .env 或環境變數 DEMO_MAX_CONCURRENT 可以改；設 0 就不限制，和以前一樣。
    limit = demo_request_gate.limit_from_env()
    if limit:
        app.wsgi_app = demo_request_gate.RequestGate(app.wsgi_app, limit)
        print(f"同時開網頁的請求數：最多 {limit} 個，其餘排隊；上傳、匯出、靜態檔不限（DEMO_MAX_CONCURRENT 可改，0 表示不限制）。")
    else:
        print("同時處理的請求數：不限制（DEMO_MAX_CONCURRENT=0）。")
    app.run(port=port, debug=False, request_handler=DemoRequestHandler)


if __name__ == "__main__":
    main()
