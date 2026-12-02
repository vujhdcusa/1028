"""自傳段落註解（組員 111534107 的 46531f2 改寫併入，2026-11-18）。

- 一段可以有多則導師註解；學生和導師都可以回覆（parent_id 指向那則註解）。
- 註解記住寫在哪一版（output_id），學生之後改出新版，舊註解仍保留、照樣顯示。
- 只能標記「已處理」或改回「待處理」，不提供刪除（規格：修改紀錄完整保留）。
"""

from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 autobiography_comments：自傳段落意見
# │ 存什麼：導師對學生自傳某一段落的意見與回覆
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-20、S-63、S-66、S-67、S-70、S-71、T-10、T-18、T-19、T-22｜資料表
class AutobiographyComment(db.Model):
    __tablename__ = "autobiography_comments"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 目標校系編號
    program_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False)
    # 自傳版本編號
    output_id = db.Column(db.Integer, db.ForeignKey("learning_profile_outputs.id"), nullable=False)
    # 段落序號
    paragraph = db.Column(db.Integer, nullable=False)
    # 留言人
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # 回覆對象編號
    parent_id = db.Column(db.Integer, db.ForeignKey("autobiography_comments.id"))
    # 內容
    text = db.Column(db.Text, nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    # 處理完成時間
    resolved_at = db.Column(db.DateTime)
    # 處理人
    resolved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))

    author = db.relationship("User", foreign_keys=[author_id])
    resolved_by = db.relationship("User", foreign_keys=[resolved_by_id])
    output = db.relationship("LearningProfileOutput")
