"""自傳「建議修改」（像 Google 文件的建議模式，2026-11-20）。

導師選取某一段裡的一句話提出替換；學生接受（存成新的一版）或不接受。
原文在學生接受前不動；紀錄不提供刪除（規格：修改紀錄完整保留）。
"""

from datetime import datetime, timezone

from app.extensions import db


# ┌ 資料表 autobiography_suggestions：自傳修改建議
# │ 存什麼：小助手對自傳提出的修改建議，學生接受才生效
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 F-20、S-66、S-67、T-18｜資料表
class AutobiographySuggestion(db.Model):
    __tablename__ = "autobiography_suggestions"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 目標校系編號
    program_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False)
    output_id = db.Column(db.Integer, db.ForeignKey("learning_profile_outputs.id"), nullable=False)  # 提出建議時的那一版
    # 段落序號
    paragraph = db.Column(db.Integer, nullable=False)
    # 起始字元位置
    start = db.Column(db.Integer, nullable=False)
    # 結束字元位置
    end = db.Column(db.Integer, nullable=False)
    original = db.Column(db.Text, nullable=False)       # 被建議修改的原文（接受時用它確認文字還在）
    # 建議改寫
    replacement = db.Column(db.Text, nullable=False)
    # 留言人
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.String(12), nullable=False, default="pending", index=True)  # pending／accepted／rejected／stale
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    # 處理完成時間
    resolved_at = db.Column(db.DateTime)
    # 處理人
    resolved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    result_output_id = db.Column(db.Integer, db.ForeignKey("learning_profile_outputs.id"))  # 接受後產生的新版

    author = db.relationship("User", foreign_keys=[author_id])
    resolved_by = db.relationship("User", foreign_keys=[resolved_by_id])
    output = db.relationship("LearningProfileOutput", foreign_keys=[output_id])
