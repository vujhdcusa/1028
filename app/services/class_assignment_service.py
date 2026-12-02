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
    if not class_name or not school_year:
        raise AssignmentError("請填寫班級與學年度")
    if len(class_name) > 50:  # 12-02 夜間走查（S1-11）：班級名稱 5000 字也存（資料表最多 50 字）
        raise AssignmentError(f"班級名稱最多 50 個字，現在是 {len(class_name)} 個字。")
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
    }
