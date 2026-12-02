# 定義學生專題資料及其在資料庫中的欄位。
from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 project_types：專題類型
# │ 存什麼：存放專題類型資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-05｜資料表
class ProjectType(db.Model):
    __tablename__ = "project_types"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 代碼
    code = db.Column(db.String(50), nullable=False, unique=True)
    # 名稱
    name = db.Column(db.String(100), nullable=False)
    # 學年度
    school_year = db.Column(db.Integer, nullable=False, index=True)
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    templates = db.relationship("RequirementTemplate", back_populates="project_type", cascade="all, delete-orphan")
    groups = db.relationship("ProjectGroup", back_populates="project_type")


# ┌ 資料表 requirement_templates：需求範本
# │ 存什麼：存放需求範本資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-01、A-05｜資料表
class RequirementTemplate(db.Model):
    __tablename__ = "requirement_templates"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 專題類型識別碼
    project_type_id = db.Column(db.Integer, db.ForeignKey("project_types.id"), nullable=False)
    # 名稱
    name = db.Column(db.String(150), nullable=False)
    # 文件版本
    version = db.Column(db.String(30), nullable=False)
    # 是否啟用
    is_active = db.Column(db.Boolean, nullable=False, default=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    project_type = db.relationship("ProjectType", back_populates="templates")
    items = db.relationship("RequirementItem", back_populates="template", cascade="all, delete-orphan", order_by="RequirementItem.sort_order")
    assignments = db.relationship("StudentProjectAssignment", back_populates="template")


# ┌ 資料表 requirement_items：需求項目
# │ 存什麼：存放需求項目資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-01｜資料表
class RequirementItem(db.Model):
    __tablename__ = "requirement_items"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 需求範本識別碼
    template_id = db.Column(db.Integer, db.ForeignKey("requirement_templates.id"), nullable=False)
    # 成果或項目標題
    title = db.Column(db.String(150), nullable=False)
    # 說明文字
    description = db.Column(db.Text, nullable=True)
    # 流程階段
    stage = db.Column(db.String(30), nullable=False, default="midterm")
    # 是否必要項目
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    template = db.relationship("RequirementTemplate", back_populates="items")


# ┌ 資料表 project_groups：專題小組
# │ 存什麼：存放專題小組資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class ProjectGroup(db.Model):
    __tablename__ = "project_groups"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 專題類型識別碼
    project_type_id = db.Column(db.Integer, db.ForeignKey("project_types.id"), nullable=False)
    # 教師使用者識別碼
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 名稱
    name = db.Column(db.String(100), nullable=False)
    # 學年度
    school_year = db.Column(db.Integer, nullable=False, index=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="active")
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    project_type = db.relationship("ProjectType", back_populates="groups")
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    members = db.relationship("ProjectMember", back_populates="project_group", cascade="all, delete-orphan")
    assignments = db.relationship("StudentProjectAssignment", back_populates="project_group")


# ┌ 資料表 project_members：專題小組成員
# │ 存什麼：存放專題小組成員資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class ProjectMember(db.Model):
    __tablename__ = "project_members"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 專題小組識別碼
    project_group_id = db.Column(db.Integer, db.ForeignKey("project_groups.id"), nullable=False)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 組員貢獻說明
    contribution = db.Column(db.Text, nullable=True)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="active")
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    project_group = db.relationship("ProjectGroup", back_populates="members")
    student = db.relationship("User", foreign_keys=[student_id])


# ┌ 資料表 student_project_assignments：學生專題分派
# │ 存什麼：存放學生專題分派資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-40｜資料表
class StudentProjectAssignment(db.Model):
    __tablename__ = "student_project_assignments"
    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 專題小組識別碼
    project_group_id = db.Column(db.Integer, db.ForeignKey("project_groups.id"), nullable=True)
    # 需求範本識別碼
    template_id = db.Column(db.Integer, db.ForeignKey("requirement_templates.id"), nullable=False)
    # 處理狀態
    status = db.Column(db.String(30), nullable=False, default="active")
    # 指派時間
    assigned_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    student = db.relationship("User", foreign_keys=[student_id])
    project_group = db.relationship("ProjectGroup", back_populates="assignments")
    template = db.relationship("RequirementTemplate", back_populates="assignments")
