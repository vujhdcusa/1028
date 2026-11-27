"""「我的資料」總覽頁的卡片資料（依教育部學習歷程檔案的三個區塊分組）。

每張卡：key、label、count（筆數）、latest（最新一筆的名稱，沒有就是 None）、href（看全部）、add_href（新增）。
成績單與證照的筆數，照成績單頁、證照頁自己的查詢方式算（LearningCourseRecord、CredentialRecord）。
"""
from flask import url_for

from app.models import CredentialRecord, LearningCourseRecord, Portfolio
from app.services.award_gallery import award_gallery


def _portfolio_card(key, label, categories, records, category_param=None):
    """經歷類的卡片：records 是已依「新到舊」排好的經歷。"""
    mine = [record for record in records if record.category in categories]
    if category_param:
        href = url_for("student.portfolio_list", category=category_param)
        add_href = url_for("student.portfolio_new", category=category_param)
    else:  # 活動・幹部・服務：不帶分類，列出全部經歷
        href = url_for("student.portfolio_list")
        add_href = url_for("student.portfolio_new")
    return {"key": key, "label": label, "count": len(mine),
            "latest": mine[0].title if mine else None, "href": href, "add_href": add_href}


def my_data_cards(user):
    records = (Portfolio.active().filter_by(student_id=user.id)
               .order_by(Portfolio.created_at.desc(), Portfolio.id.desc()).all())

    courses = (LearningCourseRecord.query.filter_by(student_id=user.id)
               .order_by(LearningCourseRecord.school_year.desc(), LearningCourseRecord.semester.desc(),
                       LearningCourseRecord.id.desc()).all())
    credentials = (CredentialRecord.query.filter_by(student_id=user.id)
                   .order_by(CredentialRecord.id.desc()).all())
    transcript = {"key": "transcript", "label": "成績單", "count": len(courses),
                  "latest": courses[0].course_name if courses else None,
                  "href": url_for("student.learning_profile"), "add_href": url_for("student.learning_profile")}
    credential = {"key": "credential", "label": "證照", "count": len(credentials),
                  "latest": credentials[0].credential_name if credentials else None,
                  "href": url_for("student.learning_profile_credentials"),
                  "add_href": url_for("student.learning_profile_credentials")}

    # 獎狀：學校獎勵、競賽與活動的獎狀照片、自己新增的獎狀，三段加總（和獎狀頁同一個算法）
    gallery = award_gallery(user)
    award = {"key": "award", "label": "獎狀", "count": gallery["count"], "latest": None,
             "href": url_for("student.awards"), "add_href": url_for("student.portfolio_new", category="award")}
    if gallery["own"]:
        award["latest"] = gallery["own"][0].title
    elif gallery["rewards"]:
        first = gallery["rewards"][0]
        # 學校獎勵常沒有名稱：改用原因前 20 字，原因也空就寫「學校獎勵」
        award["latest"] = first.name or (first.reason or "")[:20] or "學校獎勵"
    elif gallery["evidence"]:
        award["latest"] = f"{gallery['evidence'][0][1].title}的獎狀"  # 只有競賽或活動底下的獎狀照片時

    return [
        {"group": "修課紀錄", "cards": [transcript]},
        {"group": "課程學習成果", "cards": [
            _portfolio_card("coursework", "學習檔案", ("coursework",), records, "coursework"),
            _portfolio_card("project", "專題作品", ("project",), records, "project"),
            _portfolio_card("internship", "實習", ("internship",), records, "internship"),
        ]},
        {"group": "多元表現", "cards": [
            credential,
            _portfolio_card("competition", "競賽", ("competition",), records, "competition"),
            award,
            _portfolio_card("activity_group", "活動・幹部・服務", ("activity", "leadership", "service"), records),
        ]},
    ]
