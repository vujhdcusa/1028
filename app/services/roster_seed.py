"""高峰時期名單（2026-11-28 使用者決定，條件：docs/05_交接與專案管理/示範資料條件_高峰400帳號_2026-11-28.md）。

- 老師 22 位、科助 1 位：資管科官網公開的真名與職稱（使用者決定的例外）；只放姓名與職稱，不放學歷、分機。
- 學校信箱不寫在程式裡（2026-11-29 使用者決定）：放在本機的 instance/teacher_emails.csv（instance/ 不會提交），
  每列「姓名,信箱」；有這個檔就替同名、還沒有信箱的老師或科辦帳號填上，報告時老師可以直接用學校 Google 一鍵登入。
  只有老師（科助是科辦）身分組；主任、副主任、代理主任不預先給，由管理員在現場給。
- 學生：假名，標示「僅為測試資料」。每年級 2 班、每班 36 人；延畢生 6 位（110 學年入學、不掛班）；轉學生 10 位。
- 不預先指派導師，由主任在「導師班級指派」現場指派。
- 可以重複執行：已存在的帳號跳過，不覆蓋管理員給過的身分組與改過的資料。
"""
import csv
import random
from pathlib import Path

from flask import current_app

from app.extensions import db
from app.models import StudentProfile, TransferCreditRecord, User
from app.services import identities
from app.services.journey_service import academic_year_of

EMAILS_FILE = "teacher_emails.csv"

PASSWORD = "demo1234"
TEST_MARK = "（僅為測試資料）"

# 官網「師資陣容」：專任（含導師名單上的兩位）與兼任，只放職稱
TEACHERS = [
    ("嚴竹華", "副教授"), ("周建羽", "講師"), ("朱錦文", "副教授"), ("彭賓鈺", "副教授"), ("謝樹明", "副教授"),
    ("益西曲珍", "助理教授級專業技術人員"), ("李岳倫", "講師"), ("李栢松", "專任教師"), ("楊景琦", "專任教師"),
    ("朱緯國", "兼任副教授"), ("吳宗杰", "兼任講師"), ("謝印展", "兼任講師"), ("洪湘園", "兼任講師"),
    ("許惠雅", "兼任講師"), ("羅堅泰", "兼任講師"), ("張丕白", "兼任講師"), ("李春南", "兼任講師"),
    ("許巧諭", "兼任講師"), ("秦宥林", "兼任講師"), ("孫婉倩", "兼任講師"),
    ("陳宗騰", "副教授"),  # 2026-11-29 使用者補：資圖中心主任，也是任課老師
    ("顏家棟", "教師"),  # 2026-11-30 使用者補；官網師資頁是動態載入、網路搜尋也查不到，職稱待使用者確認
]
STAFF = [("staff_01", "蘇渝婷", "科助")]

CLASSES_PER_GRADE = ("忠", "孝")
STUDENTS_PER_CLASS = 36
FIRST_SEQ = 910  # 避開現有示範帳號 901～903
DELAYED_COUNT = 6
TRANSFER_COUNT = 10
GRADE_NAMES = "一二三四五"

SURNAMES = "陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高"
GIVEN = "宇晨柏翰品睿冠廷子涵欣怡家豪雅婷承恩彥廷思妤芷晴佳穎俊傑宥辰語彤詠晴亦安"
LONG_NAMES = ["歐陽詠晴思", "司馬柏翰宇"]  # 特殊姓名：測名單與卡片會不會截斷


def _name(rng):
    return rng.choice(SURNAMES) + rng.choice(GIVEN) + rng.choice(GIVEN)


_HASH = {}


def _password_hash():
    # 400 個帳號密碼都一樣（示範密碼公開），雜湊算一次共用；逐一計算要好幾分鐘
    from werkzeug.security import generate_password_hash
    if "value" not in _HASH:
        _HASH["value"] = generate_password_hash(PASSWORD)
    return _HASH["value"]


def _add_user(username, name, role, title=None):
    if User.query.filter_by(username=username).first():
        return None
    user = User(username=username, display_name=name, role=role, job_title=title, password_hash=_password_hash())
    db.session.add(user)
    db.session.flush()
    identities.record_new_account(user)
    return user


def _add_student(rng, student_no, name, class_name, admission_year, transfer=False):
    if StudentProfile.query.filter_by(student_no=student_no).first():
        return False
    user = _add_user(student_no, name + TEST_MARK, "student")
    if not user:
        return False
    db.session.add(StudentProfile(user_id=user.id, student_no=student_no, class_name=class_name,
                                  admission_year=admission_year))
    if transfer:
        # 2026-11-29 檢視：轉學生頁只列有轉學抵免紀錄的學生；和管理員建立轉學生帳號一樣補一筆「尚未申請」
        db.session.add(TransferCreditRecord(student_id=user.id, status="not_started", note="轉學生帳號建立"))
    return True


def _read_emails(path):
    rows = {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for cells in csv.reader(handle):
            cells = [cell.strip() for cell in cells]
            if len(cells) < 2 or not cells[0] or cells[0] == "姓名":
                continue
            email = cells[1].lower()
            if "@" in email and " " not in email:
                rows[cells[0]] = email
    return rows


# 讀寫的資料表：使用者帳號
def apply_local_emails(path=None):
    """替同名、還沒填信箱的老師或科辦帳號填上學校信箱；回傳填了幾位。沒有檔案就什麼都不做。
    已經有信箱的帳號不覆蓋（管理員可能改過）；信箱已被別的帳號用掉也跳過。呼叫端 commit。"""
    if path is None:
        if current_app.config.get("TESTING"):
            return 0  # 測試不讀本機的真實名單
        path = Path(current_app.instance_path) / EMAILS_FILE
    path = Path(path)
    if not path.is_file():
        return 0
    filled = 0
    for name, email in _read_emails(path).items():
        if User.query.filter(db.func.lower(User.email) == email).first():
            continue
        user = (User.query.filter(User.display_name == name, User.role.in_(("teacher", "staff")))
                .order_by(User.id).first())
        if user and not user.email:
            user.email = email
            filled += 1
    return filled


# 讀寫的資料表：學生基本資料、轉學生抵免進度紀錄、使用者帳號、使用者身分組
def seed(today=None, emails_file=None):
    """灌入名單；回傳這次新增的筆數。呼叫端不用 commit（這裡 commit）。"""
    from datetime import date
    current = academic_year_of(today or date.today())
    rng = random.Random(20261128)
    added = {"teachers": 0, "staff": 0, "students": 0, "delayed": 0, "transfer": 0}
    for index, (name, title) in enumerate(TEACHERS, start=1):
        added["teachers"] += bool(_add_user(f"t_{index:02d}", name, "teacher", title))
    for username, name, title in STAFF:
        added["staff"] += bool(_add_user(username, name, "staff", title))
    for grade in range(1, 6):
        year = current - grade + 1
        for class_index, class_word in enumerate(CLASSES_PER_GRADE):
            class_name = f"五資{GRADE_NAMES[grade - 1]}{class_word}"
            for offset in range(STUDENTS_PER_CLASS):
                seq = FIRST_SEQ + class_index * STUDENTS_PER_CLASS + offset
                name = LONG_NAMES[class_index] if offset == STUDENTS_PER_CLASS - 1 else _name(rng)
                added["students"] += _add_student(rng, f"{year}534{seq}", name, class_name, year)
    delayed_year = current - 5
    for index in range(DELAYED_COUNT):
        added["delayed"] += _add_student(rng, f"{delayed_year}534{992 + index}", _name(rng), None, delayed_year)
    for index in range(TRANSFER_COUNT):  # 插班進專二（前 5 位）與專三（後 5 位），學號照插班那年
        grade = 2 if index < 5 else 3
        year = current - grade + 1
        class_name = f"五資{GRADE_NAMES[grade - 1]}{CLASSES_PER_GRADE[index % 2]}"
        added["transfer"] += _add_student(rng, f"{year}534{982 + index}", _name(rng) + "（轉學生）",
                                          class_name, year, transfer=True)
    added["emails"] = apply_local_emails(emails_file)
    db.session.commit()
    return added
