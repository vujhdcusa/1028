"""主線後半：二技校系備審要求、學生目標校系、導師班級與導師確認。"""

from datetime import datetime, timezone

from app.extensions import db


def _utcnow():
    return datetime.now(timezone.utc)


# ┌ 資料表 admission_rule_versions：招生規則版本
# │ 存什麼：存放招生規則版本資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 52 個功能），改欄位前一定要跑完整測試｜資料表
class AdmissionProgram(db.Model):
    """一個志願（校系＋招生類別＋學年度）。

    status：candidate（候選，學生看不到）／published（正式）
    data_origin：manual（管理者手動或種子資料）／agent（招生資料 Agent 擷取）
    """

    __tablename__ = "admission_rule_versions"
    __table_args__ = (db.UniqueConstraint("program_code", "admission_year", name="uq_program_year"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 招生校系代碼
    program_code = db.Column(db.String(20), nullable=False, index=True)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=False, index=True)
    # 學校名稱
    school_name = db.Column(db.String(100), nullable=False)
    # 科系名稱
    department_name = db.Column(db.String(100), nullable=False)
    # 招生類別
    admission_category = db.Column(db.String(50), nullable=True)
    # 官方或外部來源網址
    source_url = db.Column(db.String(500), nullable=True)
    # 來源補充說明
    source_note = db.Column(db.String(255), nullable=True)
    # 處理狀態
    status = db.Column(db.String(20), nullable=False, default="candidate", index=True)
    # 資料建立來源類型
    data_origin = db.Column(db.String(20), nullable=False, default="manual")
    # 來源最後查核日期
    checked_at = db.Column(db.Date, nullable=True)
    # 簡章重點提醒（2026-11-10）：[{"text": ..., "page": ...}]，例如特殊表格、字數頁數限制、門檻
    highlights = db.Column(db.JSON, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    items = db.relationship(
        "AdmissionRequirementItem", back_populates="program", cascade="all, delete-orphan",
        order_by="AdmissionRequirementItem.sort_order",
    )

    eligibility_rules = db.relationship(
        "AdmissionEligibilityRule", back_populates="program", cascade="all, delete-orphan",
        order_by="AdmissionEligibilityRule.sort_order",
    )

    @property
    def total_weight(self):
        return sum(item.weight_percent or 0 for item in self.items)


# ┌ 資料表 admission_rule_items：招生規則項目
# │ 存什麼：存放招生規則項目資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-06、A-07、A-36｜資料表
class AdmissionRequirementItem(db.Model):
    """簡章上的一個評分項目，以及它對應到本系統的哪些資料類別。

    對應的類別存在 admission_rule_item_categories（一個類別一列，第一正規化，2026-11-13）。
    mapped_categories 保留為讀寫方便的屬性：讀出「credential,competition」這樣的字串，寫入時拆成多列。
    mapping_status：confirmed（確定）／pending（待確認）
    """

    __tablename__ = "admission_rule_items"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 招生規則版本識別碼
    rule_version_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False, index=True)
    # 來源文件中的原始項目名稱
    source_item_name = db.Column(db.String(100), nullable=False)
    # 招生項目加權百分比
    weight_percent = db.Column(db.Integer, nullable=False)
    category_rows = db.relationship("AdmissionRuleItemCategory", cascade="all, delete-orphan",
                                    order_by="AdmissionRuleItemCategory.sort_order")
    # 規則項目對應狀態
    mapping_status = db.Column(db.String(20), nullable=False, default="pending")
    # 招生或課程要求內容
    requirement = db.Column(db.Text, nullable=True)
    # 是否必要項目
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    program = db.relationship("AdmissionProgram", back_populates="items")

    @property
    def category_keys(self):
        return [row.category_key for row in self.category_rows]

    @property
    def mapped_categories(self):
        return ",".join(self.category_keys)

    @mapped_categories.setter
    def mapped_categories(self, value):
        keys = value.split(",") if isinstance(value, str) else list(value or [])
        keys = list(dict.fromkeys(key.strip() for key in keys if key and key.strip()))
        self.category_rows = [AdmissionRuleItemCategory(category_key=key, sort_order=order)
                              for order, key in enumerate(keys)]


# ┌ 資料表 admission_rule_item_categories：簡章項目對應類別
# │ 存什麼：記錄每個備審項目對應到哪些學習資料類別（多對多拆表）
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# （目前沒有網址直接讀寫這張表，是背景工作或其他資料表帶出來用的）｜資料表
class AdmissionRuleItemCategory(db.Model):
    """評分項目對應的一個資料類別（例如 credential）。一個項目可以對應多個類別，一個類別一列。"""

    __tablename__ = "admission_rule_item_categories"

    # 簡章項目編號
    item_id = db.Column(db.Integer, db.ForeignKey("admission_rule_items.id", ondelete="CASCADE"), primary_key=True)
    # 資料類別代碼
    category_key = db.Column(db.String(30), primary_key=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)


# ┌ 資料表 admission_required_forms：簡章指定表件
# │ 存什麼：存放各校系簡章指定、要學生另外下載填寫或請人填寫的官方表件（例如自我推薦摘要表、推薦函）
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-57、S-59、S-60、S-63、S-66、S-67、T-19｜資料表
class AdmissionRequiredForm(db.Model):
    """某個志願的簡章指定表件，一列一份（2026-12-12 指導老師：備審要照各校簡章附錄的格式）。

    原本只有北商資管 116 一個志願，寫死在 services/admission_required_forms.py；
    改成存資料表後，新增一間學校只要加資料、不用改程式。
    filled_by：student（學生自己填）／recommender（推薦人填）／school（學校或師長核章）
    表件內容一律由人填寫；系統只提供官方表格與提醒，不代填。
    """

    __tablename__ = "admission_required_forms"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 招生規則版本識別碼
    rule_version_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False, index=True)
    # 表件名稱（簡章原文）
    label = db.Column(db.String(100), nullable=False)
    # 簡章附錄編號（例如「表 A」「附錄三」）
    appendix_ref = db.Column(db.String(50), nullable=True)
    # 簡章 PDF 頁序（從第 1 頁開始數）
    prospectus_page = db.Column(db.Integer, nullable=True)
    # 由誰填寫
    filled_by = db.Column(db.String(20), nullable=False, default="student")
    # 是否必繳
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    # 官方表件下載網址
    download_url = db.Column(db.Text, nullable=True)
    # 官方表件下載頁網址
    official_page_url = db.Column(db.String(500), nullable=True)
    # 補充說明
    note = db.Column(db.String(255), nullable=True)
    # 表件用途：portfolio＝備審要交的表；document＝要繳但沒有指定格式的文件；admin＝特殊情況才用的行政表（複查、切結、放棄錄取…），不進備審匯出
    kind = db.Column(db.String(20), nullable=False, default="portfolio")
    # 空白表印在簡章 PDF 的第幾頁（例如「18」「58-59」）；有值時 download_url 是簡章 PDF，匯出只切這幾頁
    form_pages = db.Column(db.String(20), nullable=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    # 核對狀態：confirmed＝人核對過，學生看得到；pending＝招生 Agent 擷取、等管理員核准，學生看不到
    status = db.Column(db.String(20), nullable=False, default="confirmed", index=True)
    # 資料來源：manual＝人工匯入；agent＝招生 Agent 擷取
    data_origin = db.Column(db.String(20), nullable=False, default="manual")

    program = db.relationship("AdmissionProgram", backref=db.backref(
        "required_form_rows", cascade="all, delete-orphan", order_by="AdmissionRequiredForm.sort_order"))


# ┌ 資料表 admission_schedule_events：招生時程
# │ 存什麼：存放二技各招生管道的重要日期
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07、A-33、A-36、C-04、C-05、C-06、C-07、C-36、F-03、S-36、S-48、S-49｜資料表
# 功能 S-50、S-51、S-52、S-53｜資料表
class AdmissionScheduleEvent(db.Model):
    """招生重要日程的一個項目（例如「網路報名」）。

    status：candidate（Agent 擷取的候選）／published（管理員核准，招生時程頁使用）／
            retired（被新核准的版本取代）／rejected（管理員退回）
    同一個招生管道、同一個學年度核准後，會整組取代 app/content/admission_schedule.csv 的日程。
    """

    __tablename__ = "admission_schedule_events"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 招生管道
    channel = db.Column(db.String(30), nullable=False, index=True)
    # 招生年度
    admission_year = db.Column(db.Integer, nullable=False, index=True)
    # 名稱
    name = db.Column(db.String(100), nullable=False)
    # 開始時間
    start_at = db.Column(db.DateTime, nullable=False)
    # 結束時間
    end_at = db.Column(db.DateTime, nullable=True)
    # 補充備註
    note = db.Column(db.String(255), nullable=True)
    # 官方或外部來源網址
    source_url = db.Column(db.String(500), nullable=True)
    # 處理狀態
    status = db.Column(db.String(20), nullable=False, default="candidate", index=True)
    # 資料建立來源類型
    data_origin = db.Column(db.String(20), nullable=False, default="agent")
    # 來源變更編號
    change_id = db.Column(db.Integer, db.ForeignKey("public_source_changes.id"), nullable=True)
    # 審核人
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 審查時間
    reviewed_at = db.Column(db.DateTime, nullable=True)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)


# ┌ 資料表 admission_eligibility_rules：報考資格規則
# │ 存什麼：存放各校系簡章的報考資格條件，用來判斷學生能不能報名
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-07、A-13、A-36｜資料表
class AdmissionEligibilityRule(db.Model):
    """一筆招生版本的報名資格條件與官方來源定位。"""

    __tablename__ = "admission_eligibility_rules"
    __table_args__ = (
        db.Index("ix_admission_eligibility_rule_version_status", "rule_version_id", "mapping_status"),
    )

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 招生規則版本識別碼
    rule_version_id = db.Column(
        db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False, index=True
    )
    # 條件群組
    rule_group = db.Column(db.Integer, nullable=False, default=1)
    # 條件類型
    condition_type = db.Column(db.String(40), nullable=False)
    # 比較方式
    operator = db.Column(db.String(30), nullable=False)
    # 條件值
    value_json = db.Column(db.JSON, nullable=True)
    # 說明文字
    description = db.Column(db.Text, nullable=False)
    # 官方或外部來源網址
    source_url = db.Column(db.String(500), nullable=True)
    # 簡章出處
    source_location = db.Column(db.String(150), nullable=True)
    # 規則項目對應狀態
    mapping_status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    # 是否必要項目
    is_required = db.Column(db.Boolean, nullable=False, default=True)
    # 顯示排序
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    program = db.relationship("AdmissionProgram", back_populates="eligibility_rules")


# ┌ 資料表 student_targets：學生升學目標
# │ 存什麼：存放學生升學目標資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 幾乎所有功能都會用到這張表（共 54 個功能），改欄位前一定要跑完整測試｜資料表
class StudentTarget(db.Model):
    """學生選擇的目標校系；可以選多個，用來切換比較。"""

    __tablename__ = "student_targets"
    __table_args__ = (db.UniqueConstraint("student_id", "rule_version_id", name="uq_student_target"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 招生規則版本識別碼
    rule_version_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False)
    # 選擇時間
    selected_at = db.Column(db.DateTime, nullable=False, default=_utcnow)

    # 志願序
    preference_rank = db.Column(db.Integer)
    # 12-02 使用者定案：收藏（True，不設上限、只代表喜歡）與志願序（False，二技最多 5 所、可排序、能產生備審與自傳）
    is_favorite = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    program = db.relationship("AdmissionProgram")


# ┌ 資料表 student_school_forms：學生線上填的學校指定表件
# │ 存什麼：學生在系統上填的學校指定表件內容（例如北商表 A），一位學生一個校系一張表一列
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 S-60｜資料表
class StudentSchoolForm(db.Model):
    """2026-12-16：存學生填的內容，不存檔案；下載時才寫進學校的原始空白表。"""

    __tablename__ = "student_school_forms"
    __table_args__ = (db.UniqueConstraint("student_id", "rule_version_id", "form_key", name="uq_student_school_form"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 招生規則版本識別碼
    rule_version_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False)
    # 表件代碼
    form_key = db.Column(db.String(50), nullable=False)
    # 學生填的內容（JSON）
    answers_json = db.Column(db.JSON, nullable=False)
    # 建立時間
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 最後儲存時間
    updated_at = db.Column(db.DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)


# ┌ 資料表 class_advisors：導師班級關係
# │ 存什麼：存放導師班級關係資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 A-03、A-10、A-36、C-04、C-06、C-09、C-11、C-15、F-18、F-28、S-59、S-70｜資料表
# 功能 S-75、T-01、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-11、T-12｜資料表
# 功能 T-13、T-14、T-15、T-16、T-17、T-18、T-19、T-20、T-21、T-22、T-23｜資料表
class ClassAdvisor(db.Model):
    """導師負責的班級。導師只能看到這些班級的學生。"""

    __tablename__ = "class_advisors"
    __table_args__ = (db.UniqueConstraint("teacher_id", "class_name", "school_year", name="uq_class_advisor"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 教師使用者識別碼
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 班級名稱
    class_name = db.Column(db.String(50), nullable=False)
    # 學年度
    school_year = db.Column(db.Integer, nullable=False)

    teacher = db.relationship("User")


# ┌ 資料表 package_reviews：備審審查紀錄
# │ 存什麼：存放備審審查紀錄資料
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-11、F-17、F-19、F-20、F-23、F-24、F-25、F-28、S-12、S-38、S-44、S-45｜資料表
# 功能 S-55、S-56、S-57、S-58、S-59、S-60、S-63、S-64、S-65、S-66、S-67、S-68｜資料表
# 功能 S-71、T-02、T-03、T-04、T-05、T-06、T-07、T-09、T-10、T-12、T-18、T-23｜資料表
class PackageReview(db.Model):
    """學生針對某個目標校系，請導師確認備審資料內容。

    status：pending（等待導師）／confirmed（導師已確認）／needs_revision（需要修改）
    確認、請學生修改、撤回確認都會寫進 audit_logs（services/review_snapshot_service.py）。
    """

    __tablename__ = "package_reviews"

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 學生使用者識別碼
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 招生規則版本識別碼
    rule_version_id = db.Column(db.Integer, db.ForeignKey("admission_rule_versions.id"), nullable=False)
    # 教師使用者識別碼
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # 處理狀態
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    # 補充或審查意見
    comment = db.Column(db.Text, nullable=True)
    # 導師確認時有沒有看自傳（2026-11-18 指導老師：看自傳是選擇，不是強制）；None＝舊資料或尚未決定
    autobiography_viewed = db.Column(db.Boolean, nullable=True)
    # 備審準備度百分比
    readiness_percent = db.Column(db.Integer, nullable=True)
    # 學生送審當下的內容（事實清單、自傳版本、完成度）；導師確認的就是這一份，之後學生再改也不會變
    snapshot_json = db.Column(db.JSON, nullable=True)
    # 提出請求時間
    requested_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
    # 審查時間
    reviewed_at = db.Column(db.DateTime, nullable=True)

    student = db.relationship("User", foreign_keys=[student_id])
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    program = db.relationship("AdmissionProgram")


# ┌ 資料表 admission_skill_relevance：技優招生類別與職類相關程度對照
# │ 存什麼：存放技優簡章附錄二的招生類別與職類（類科）對照表，用來照固定規則計算優待加分
# │ 現場要改的話：改欄位（新增、改長度、改預設值）要同時做「資料庫遷移」（migrations/），
# │   不能只改這個檔案；只想改畫面上的欄位名稱，去改畫面檔（app/templates/）就好。
# 功能 C-06、S-55、S-56、S-57、S-72｜資料表
class AdmissionSkillRelevance(db.Model):
    """技優簡章附錄二「招生類別與相關職類(類科)對照表」的一格（2026-12-02 使用者要求）。

    資料來源：app/content/technical_bonus_relevance_116.json（scripts/build_technical_bonus_relevance.py 從 PDF 抽出，
    逐格和原文核對過）。用來照固定規則算優待加分（services/technical_bonus_calc.py），不經過 AI。
    qualification：certificate（技術士證）／exam_general（專技普考）／exam_senior（專技高考）／
    intl_competition、intl_subject、national_competition、regional_competition、exhibition（競賽與展覽）
    relevance：照簡章原文，例如「高度相關」「中度相關」「低度相關」「限甲級」「未分相關度」
    """

    __tablename__ = "admission_skill_relevance"
    __table_args__ = (db.Index("ix_skill_relevance_year_category", "school_year", "category_key"),)

    # 資料列唯一識別碼
    id = db.Column(db.Integer, primary_key=True)
    # 簡章學年度
    school_year = db.Column(db.Integer, nullable=False)
    # 招生類別代碼
    category_code = db.Column(db.String(10), nullable=False)
    # 招生類別名稱（簡章原文）
    category_name = db.Column(db.String(50), nullable=False)
    # 招生類別比對用名稱（去括號）
    category_key = db.Column(db.String(50), nullable=False)
    # 資格種類（技術士證、專技普考、專技高考、競賽或展覽）
    qualification = db.Column(db.String(30), nullable=False)
    # 職類或類科代碼
    item_code = db.Column(db.String(10), nullable=True)
    # 職類、類科或競賽名稱（簡章原文）
    item_name = db.Column(db.String(255), nullable=False)
    # 相關程度（簡章原文）
    relevance = db.Column(db.String(20), nullable=False)
    # 簡章印的頁碼
    printed_page = db.Column(db.Integer, nullable=False)
    # PDF 頁序
    pdf_page = db.Column(db.Integer, nullable=False)
    # 跨頁時接續的 PDF 頁序
    continued_pdf_page = db.Column(db.Integer, nullable=True)
