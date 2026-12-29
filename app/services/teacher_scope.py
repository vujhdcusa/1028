"""導師與學生的查閱範圍，由有效學年度的班級指派決定。"""

from datetime import datetime, timedelta, timezone

from app.models import ClassAdvisor, StudentProfile, User
from app.services.journey_service import academic_year_of

TAIPEI = timezone(timedelta(hours=8))


# 很多功能都會用到（共 31 個功能），改這裡會影響全站，改之前先跑完整測試
def effective_school_year():
    return academic_year_of(datetime.now(TAIPEI).date())


def _current_assignments():
    return ClassAdvisor.query.filter_by(school_year=effective_school_year())


def _is_teacher(user):
    # 2026-11-28 身分組：目前身分切到科辦（例如代理主任）時，他仍是導師
    from app.services import identities
    return bool(user) and user.is_active and identities.has_role(user, "teacher")


def _advised_class_query(teacher):
    classes = _current_assignments().with_entities(ClassAdvisor.class_name)
    return classes.filter_by(teacher_id=teacher.id).filter(_is_teacher(teacher))


# 這位導師帶哪些班
# 讀寫的資料表：導師班級關係、使用者身分組
# 功能 T-02、T-03、T-04、T-05、T-06、T-07、T-09｜共用程式
def advised_classes(teacher):
    return sorted({name for (name,) in _advised_class_query(teacher)})


def _student_scope(teacher):
    return (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
            .filter(User.role == "student", User.is_active.is_(True),
                    StudentProfile.class_name.in_(_advised_class_query(teacher).statement)))


# 這位導師可以看的學生
# 讀寫的資料表：導師班級關係、學生基本資料、使用者帳號、使用者身分組
# 功能 C-04、C-06、C-11、F-28、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-18｜共用程式
# 功能 T-23｜共用程式
def students_for_teacher(teacher):
    return _student_scope(teacher).order_by(StudentProfile.student_no).all()


# 這位導師能不能看這位學生（不是自己班的就不行）
# 讀寫的資料表：導師班級關係、學生基本資料、使用者帳號、使用者身分組
# 功能 C-06、C-09、C-15、S-70、S-75、T-01、T-09、T-10、T-11、T-12、T-13、T-14｜共用程式
# 功能 T-15、T-16、T-17、T-18、T-19、T-20、T-21、T-22｜共用程式
def can_view_student(teacher, student):
    return _student_scope(teacher).filter(User.id == student.id).first() is not None


# 12-28 大測試 T-09：導師開別班（或不存在）的學生，各頁統一用這一句，不再有的說「沒有權限」、有的說「找不到」
NOT_YOUR_STUDENT = "這位學生不在你帶的班級，所以看不到這一頁。請回「學生名單」，從名單點選你班上的學生。"


# 讀寫的資料表：導師班級關係、使用者帳號、使用者身分組
# 功能 C-15、S-59｜共用程式
def advisors_for_student(student):
    profile = student.student_profile
    if student.role != "student" or not student.is_active or not profile or not profile.class_name:
        return []
    teacher_ids = (_current_assignments().filter_by(class_name=profile.class_name)
                   .with_entities(ClassAdvisor.teacher_id))
    from app.services import identities
    return (User.query.filter(User.id.in_(identities.teacher_ids_subquery()), User.is_active.is_(True),
                              User.id.in_(teacher_ids.statement))
            .order_by(User.id).all())
