"""導師班級指派（管理員與科主任共用）：新增、移除都寫操作紀錄；只記編號與學年度，不記學生資料。

同班可有多位導師；同一位導師同班同學年度不能重複。移除沿用既有行為（刪除指派這一列，操作紀錄永久保留）。
"""

from app.extensions import db
from app.models import ClassAdvisor, User
from app.services import audit_service


# 指派導師時資料不對的錯誤（畫面會顯示錯誤原因）
# 功能 A-10、F-18｜共用程式
class AssignmentError(ValueError):
    pass


# 指派某位老師當某班某學年的導師
# 讀寫的資料表：操作稽核紀錄、導師班級關係、學生基本資料、使用者帳號、使用者身分組
# 功能 A-10、F-18｜共用程式
def add(actor, teacher_id, class_name, school_year):
    teacher = db.session.get(User, teacher_id or 0)
    class_name = (class_name or "").strip()
    from app.services import identities
    if not teacher or not teacher.is_active or not identities.has_role(teacher, "teacher"):
        raise AssignmentError("請選擇導師帳號")
    if not school_year:
        # 12-03 使用者：畫面上的「學年度」會被當成入學年度（填 111），導師其實看不到學生。
        # 畫面拿掉這一格，一律用本學年度；導師端也只認本學年度的指派（app/services/teacher_scope.py）。
        from datetime import date
        from app.services.journey_service import academic_year_of
        school_year = academic_year_of(date.today())
    if not class_name:
        raise AssignmentError("請填寫班級")
    if len(class_name) > 50:  # 12-02 夜間走查（S1-11）：班級名稱 5000 字也存（資料表最多 50 字）
        raise AssignmentError(f"班級名稱最多 50 個字，現在是 {len(class_name)} 個字。")
    if class_name in ("延畢", "延畢生"):
        # 12-28 大測試 F-30：延畢生不掛班、沒有導師（12-01 的決定，學生詳細頁也是這樣寫），這裡講清楚不用指派、由誰跟
        raise AssignmentError("延畢生不掛班、沒有導師，不用在這裡指派：由科主任、副主任代替導師確認送審、追蹤畢業門檻缺口。"
                              "名單在「全年級學生」，班級選「延畢生」。")
    from app.services.student_batch_import import existing_class_names
    if class_name not in existing_class_names():  # 12-02 夜間走查（CHF-05）：不存在的班級也能指派，導師看不到任何學生
        raise AssignmentError(f"班級「{class_name}」目前沒有學生，請從清單挑現有班級。新班級要先請系統管理員在「帳號」頁批次匯入學生，再回來指派導師。")
    if not 100 <= school_year <= 200:  # 12-01 防呆：和畫面一樣只收民國學年度（以前負數、99999 都會存進去）
        raise AssignmentError("學年度請填民國年，例如 115。")
    if ClassAdvisor.query.filter_by(teacher_id=teacher.id, class_name=class_name, school_year=school_year).first():
        raise AssignmentError("這位導師已經負責這個班級")
    advisor = ClassAdvisor(teacher_id=teacher.id, class_name=class_name, school_year=school_year)
    db.session.add(advisor)
    db.session.flush()
    audit_service.record(actor, "class_advisor.add", "class_advisor", advisor.id,
                         {"teacher_id": teacher.id, "school_year": school_year})
    db.session.commit()
    return advisor


# 取消一筆導師指派
# 讀寫的資料表：操作稽核紀錄、導師班級關係
# 功能 A-10、F-18｜共用程式
def remove(actor, advisor_id):
    advisor = db.session.get(ClassAdvisor, advisor_id)
    if advisor:
        audit_service.record(actor, "class_advisor.remove", "class_advisor", advisor.id,
                             {"teacher_id": advisor.teacher_id, "school_year": advisor.school_year})
        db.session.delete(advisor)
        db.session.commit()


# 讀寫的資料表：導師班級關係、學生基本資料、使用者帳號、使用者身分組
# 功能 A-10、F-18｜共用程式
def page_data():
    """班級指派頁共用的清單（管理員頁與科主任頁同一個樣板）。"""
    from collections import Counter
    from datetime import date
    from app.models import StudentProfile
    from app.services.journey_service import academic_year_of
    from app.services import identities
    # 2026-11-26 管理員走查：班級名稱打錯一字，導師就看不到學生，畫面卻沒有任何提示。
    # 清單每班顯示學生人數（0 人標警示），並列出本學年度還沒有導師的班級；學年度預填本學年度。
    class_counts = Counter(p.class_name for p in StudentProfile.query.all() if p.class_name)
    current_year = academic_year_of(date.today())
    from app.services.filter_guard import class_grade_order
    # 12-02 篩選連動：班級依年級數字排（一、二、三、四、五），不是字面排序
    advisors = sorted(ClassAdvisor.query.all(), key=lambda a: (-(a.school_year or 0), class_grade_order(a.class_name)))
    covered = {a.class_name for a in advisors if a.school_year == current_year}
    return {
        "advisors": advisors,
        "teachers": User.query.filter(User.id.in_(identities.teacher_ids_subquery()), User.is_active.is_(True))
                    .order_by(User.display_name).all(),  # 2026-11-28 身分組：切到科辦的導師也列出
        "class_names": sorted(class_counts, key=class_grade_order),
        "class_counts": class_counts,
        "current_year": current_year,
        "classes_without_advisor": sorted((name for name in class_counts if name not in covered), key=class_grade_order),
        # 12-02：還沒有班級的學生（Google 登入自動建立的），和每個班本學年度的導師姓名（下拉選單上顯示）
        "students_without_class": students_without_class(),
        "class_teachers": {name: "、".join(sorted(x.teacher.display_name for x in advisors
                                                   if x.class_name == name and x.school_year == current_year and x.teacher))
                           for name in class_counts},
    }


# ---------- 還沒有班級的學生（12-02 使用者：Google 登入建立的學生沒有班級、沒有導師，科主任沒辦法把他排進去） ----------

# 讀寫的資料表：學生基本資料、使用者帳號
# 功能 A-10、F-18｜共用程式
def students_without_class():
    """還沒有班級的學生（多半是第一次用學校 Google 登入自動建立的帳號）。延畢生本來就不掛班級，不列在這裡。"""
    from app.models import StudentProfile
    rows = (User.query.join(StudentProfile, StudentProfile.user_id == User.id)
            .filter(User.role == "student", User.is_active.is_(True)).order_by(User.username).all())
    return [student for student in rows
            if not (student.student_profile.class_name or "").strip()
            and not student.student_profile.deferred_graduation]


# 讀寫的資料表：操作稽核紀錄、導師班級關係、學生基本資料、使用者帳號
# 功能 A-10、F-18｜共用程式
def set_student_class(actor, student_id, class_name):
    """把一位學生排進現有的班級；這個班的導師之後就看得到他。回傳 (學生, 這個班本學年度的導師姓名清單)。

    班級只能挑現有的（和指派導師、管理員改班級同一條規則），避免打錯一個字學生就從所有名單消失。
    """
    from datetime import date
    from app.services.journey_service import academic_year_of
    from app.services.student_batch_import import existing_class_names

    student = db.session.get(User, student_id or 0)
    if not student or student.role != "student" or not student.student_profile:
        raise AssignmentError("找不到這位學生")
    class_name = " ".join((class_name or "").split())
    if not class_name:
        raise AssignmentError("請選擇班級")
    known = existing_class_names() | {row.class_name for row in ClassAdvisor.query.all() if row.class_name}
    if class_name not in known:
        raise AssignmentError(f"「{class_name}」目前沒有這個班級，請從清單挑現有班級。")
    old_name = student.student_profile.class_name
    if old_name != class_name:
        student.student_profile.class_name = class_name
        audit_service.record(actor, "student.class_name.update", "user", student.id, {"from": old_name, "to": class_name})
        db.session.commit()
    year = academic_year_of(date.today())
    teachers = [row.teacher.display_name for row in
                ClassAdvisor.query.filter_by(class_name=class_name, school_year=year).all() if row.teacher]
    return student, teachers
