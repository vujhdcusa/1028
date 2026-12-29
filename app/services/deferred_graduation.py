"""延畢生（使用者 2026-11-28 定、11-29 實作）。

- 延畢生不掛任何班級，`StudentProfile.deferred_graduation` 為真；名單、全年級檢視、學生詳細頁顯示「延畢」。
- 沒有導師：學生送審改通知科主任、副主任（含代理主任），由他們代替導師確認或請學生修改。
  只有「延畢而且沒有班級」才改道；一般學生、或延畢生被主任放回某個班級時，照原本的導師流程。
- 科助看得到延畢生的資料（自傳、實習履歷除外，見 chief_student_view），但不能代替導師確認送審。
- 必修選修補救維持「請洽科辦確認補修方式」，證照補救沿用既有文字，這裡不改畢業門檻判定。
"""

from app.models import StudentProfile, User
from app.services import staff_roles

LABEL = "延畢"
HANDLER_LABEL = "科主任"

# 示範資料：高峰名單的延畢生學號是「入學年度 534 992～997」（見 roster_seed、示範資料條件第七節）
DEMO_SEQ = range(992, 998)


# 這位學生是不是延畢生
def is_deferred(student):
    profile = getattr(student, "student_profile", None)
    return bool(profile and profile.deferred_graduation)


# 功能 F-20、S-59｜共用程式
def handled_by_chief(student):
    """延畢而且沒有班級：送審由科主任、副主任代替導師處理。"""
    profile = getattr(student, "student_profile", None)
    return bool(profile and profile.deferred_graduation and not (profile.class_name or "").strip())


# 讀寫的資料表：使用者帳號
# 功能 S-59｜共用程式
def handlers():
    """啟用中的科主任、副主任、代理主任。"""
    rows = (User.query.filter(User.role == "staff", User.is_active.is_(True),
                              User.job_title.in_(staff_roles.CHIEF_TITLES))
            .order_by(User.id).all())
    return rows


# 功能 F-20｜共用程式
def can_decide(user, student):
    """能不能代替導師確認這位學生的送審：只有科主任（含副主任），而且學生是沒有班級的延畢生。"""
    return staff_roles.is_chief(user) and handled_by_chief(student)


# 讀寫的資料表：學生基本資料
def mark_demo_students(admission_year):
    """示範資料：把高峰名單的 6 位延畢生標上延畢、拿掉班級；回傳這次標上的人數。可重複執行。
    獨立成一個函式，灌名單的程式（roster_seed）由別的對話維護，這裡不動它。呼叫端 commit。"""
    numbers = [f"{admission_year}534{seq}" for seq in DEMO_SEQ]
    marked = 0
    for profile in StudentProfile.query.filter(StudentProfile.student_no.in_(numbers)).all():
        if not profile.deferred_graduation or profile.class_name:
            profile.deferred_graduation = True
            profile.class_name = None
            marked += 1
    return marked
