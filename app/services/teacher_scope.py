"""導師與學生的查閱範圍，由有效學年度的班級指派決定。"""

from datetime import datetime, timedelta, timezone

from app.models import ClassAdvisor, StudentProfile, User
from app.services.journey_service import academic_year_of

TAIPEI = timezone(timedelta(hours=8))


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


def advised_classes(teacher):
    return sorted({name for (name,) in _advised_class_query(teacher)})


def _student_scope(teacher):
    return (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
            .filter(User.role == "student", User.is_active.is_(True),
                    StudentProfile.class_name.in_(_advised_class_query(teacher).statement)))


def students_for_teacher(teacher):
    return _student_scope(teacher).order_by(StudentProfile.student_no).all()


def can_view_student(teacher, student):
    return _student_scope(teacher).filter(User.id == student.id).first() is not None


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
