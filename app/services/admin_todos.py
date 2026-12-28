"""管理員首頁「今天要處理什麼」：只統計系統裡已經存在的資料，每一項都連到既有的處理頁。

規格「四、管理員」：核准或駁回 AI 擷取的候選更新、資料來源維護（失效標紅）、核對資料分類、
指派導師；另外把 OCR 失敗與雲端儲存斷線列出來，管理員才知道要檢查設定。
"""
from datetime import datetime, timedelta, timezone

from flask import current_app, url_for
from sqlalchemy import func

from app.extensions import db
from app.models import (
    AdmissionEligibilityRule,
    AdmissionProgram,
    AdmissionRequirementItem,
    AdmissionScheduleEvent,
    AgentTask,
    ClassAdvisor,
    DocumentExtraction,
    PublicSource,
    PublicSourceChange,
    StudentProfile,
    User,
)

OCR_FAILURE_DAYS = 7


# 讀寫的資料表：AI 代理工作、公開資料來源
# 功能 A-07、A-36｜共用程式
def failed_source_ids():
    """網址來源中，最近一次「檢查來源」失敗的來源編號（網址可能失效，畫面標紅）。"""
    latest = (db.session.query(AgentTask.target_id, func.max(AgentTask.id))
              .filter(AgentTask.task_type == "admission_source_check", AgentTask.target_type == "public_source")
              .group_by(AgentTask.target_id).all())
    task_ids = [task_id for _, task_id in latest]
    if not task_ids:
        return set()
    failed = {task.target_id for task in AgentTask.query.filter(AgentTask.id.in_(task_ids), AgentTask.status == "failed")}
    url_ids = {row.id for row in PublicSource.query.filter_by(source_type="url", is_active=True)}
    return failed & url_ids


# 讀寫的資料表：導師班級關係、學生基本資料、使用者帳號
# 功能 A-36｜共用程式
def classes_without_advisor():
    """有啟用學生、但還沒有任何導師負責的班級。"""
    names = {name for (name,) in db.session.query(StudentProfile.class_name)
             .join(User, StudentProfile.user_id == User.id)
             .filter(User.is_active.is_(True), StudentProfile.class_name.isnot(None), StudentProfile.class_name != "")}
    covered = {name for (name,) in db.session.query(ClassAdvisor.class_name).distinct()}
    return sorted(names - covered)


def _drive_disconnected():
    from app.services import storage_service
    app = current_app._get_current_object()
    if not storage_service.wants_drive(app.config):
        return False
    return not (storage_service.configured(app.config) and storage_service.token_holder(app).connected)


def _curriculum_pending():
    from app.services.curriculum_agent_service import pending_count
    return pending_count()


def _year_data_expired():
    from app.services.year_data import expired_count
    return expired_count()


def _feedback_unhandled():
    from app.services.feedback import unhandled_count
    return unhandled_count()


def _school_forms_pending():
    from app.models import AdmissionRequiredForm
    return (db.session.query(AdmissionProgram.school_name).join(AdmissionRequiredForm, AdmissionRequiredForm.rule_version_id == AdmissionProgram.id)
            .filter(AdmissionRequiredForm.status == "pending").distinct().count())


def _candidate_years():
    """候選校系是哪幾個學年度的（12-28 大測試 A-06：大數字要看得出是哪一年的）；沒有候選時回空字串。"""
    years = sorted(value for (value,) in db.session.query(AdmissionProgram.admission_year)
                   .filter_by(status="candidate").distinct())
    return "、".join(str(value) for value in years) + " 學年度" if years else ""


# 讀寫的資料表：報考資格規則、招生規則版本、招生規則項目、招生時程、AI 代理工作、操作稽核紀錄、導師班級關係、課程規劃版本……
# 功能 A-36｜共用程式
def admin_todos():
    """回傳待辦卡清單；每張卡：key、label（標題）、count、hint（說明）、href（處理頁）。

    why（有的卡才有）：數字常常很大的卡，多一句白話說明「這個數字在算什麼、為什麼這麼多、不處理會怎樣」。
    """
    since = datetime.now(timezone.utc) - timedelta(days=OCR_FAILURE_DAYS)
    schedule_groups = (db.session.query(AdmissionScheduleEvent.channel, AdmissionScheduleEvent.admission_year)
                       .filter_by(status="candidate").distinct().count())
    pending_mapping = (AdmissionRequirementItem.query.filter_by(mapping_status="pending").count()
                       + AdmissionEligibilityRule.query.filter_by(mapping_status="pending").count())
    todos = [
        {"key": "candidate-programs", "label": "候選校系待核准",
         "count": AdmissionProgram.query.filter_by(status="candidate").count(),
         "hint": (f"{_candidate_years()}系統自動整理回來或手動建立的校系，核准後學生才看得到；"
                  "這是長期累積的數量，不用今天做完，可以分批核准"),
         "why": "一個校系算一筆，一所學校有很多系、每個招生類別又各算一筆，所以常常上千筆。"
                "系統自動整理回來的先放「候選」，對過官方簡章才核准（在處理頁搜尋到只剩一所學校時，可以整所一次核准）；"
                "沒核准的，學生和老師都查不到這個校系。",
         "href": url_for("admin.programs", status="candidate")},
        {"key": "school-forms", "label": "附錄表件待核准", "count": _school_forms_pending(),
         "hint": "有幾所學校的指定表件還沒核准；看過空白表按核准，學生才看得到", "href": url_for("admin.school_forms")},
        {"key": "candidate-schedules", "label": "候選招生日程待核准", "count": schedule_groups,
         "hint": "以「一個管道、一個學年度」為一組，對照原文後核准或退回",
         "href": url_for("admin.agent_home") + "#candidate-schedules"},
        {"key": "pending-changes", "label": "簡章有更新，還沒整理",
         "count": PublicSourceChange.query.filter(PublicSourceChange.status != "extracted").count(),
         "hint": "官方來源有新內容，還沒按「擷取加權」整理成候選校系", "href": url_for("admin.agent_home") + "#source-changes"},
        {"key": "failed-sources", "label": "資料來源檢查失敗", "count": len(failed_source_ids()),
         "hint": "最近一次抓取失敗，網址可能失效，請更新或改用上傳", "href": url_for("admin.agent_home") + "#public-sources"},
        {"key": "pending-mapping", "label": "資料分類待核對", "count": pending_mapping,
         "hint": "簡章評分項目、報考資格還沒確認對應到哪一類資料；這是長期累積的數量，不用今天做完，可以分批核對",
         "why": "每個校系有好幾個評分項目和報考資格條件，一條算一筆，所以比校系數多很多。"
                "系統自動整理時先照名稱猜它對應學生的哪一類資料（證照、成績、自傳…），等人核對。"
                "沒核對的：評分項目學生仍看得到，但會註明「依簡章名稱推論」；"
                "報考資格那一條不會判定符合，只顯示「資格規則尚未完成確認」。",
         "href": url_for("admin.programs", status="pending")},
        {"key": "curriculum", "label": "修業科目表待確認", "count": _curriculum_pending(),
         "hint": "系統自動從資管科網頁抓到新版本，或抓到的內容檢查不通過；確認後畢業門檻才會使用",
         "href": url_for("admin.curriculum_home")},
        {"key": "year-data", "label": "年度資料過期", "count": _year_data_expired(),
         "hint": "簡章、統測日期、科目表等資料已經過期或缺少，學生看到的可能是舊的",
         "href": url_for("admin.year_data_page")},
        {"key": "classes-without-advisor", "label": "班級還沒指派導師", "count": len(classes_without_advisor()),
         "hint": "有學生的班級還沒有導師負責", "href": url_for("admin.classes")},
        {"key": "ocr-failures", "label": f"近 {OCR_FAILURE_DAYS} 天文字辨識失敗",
         "count": DocumentExtraction.query.filter(DocumentExtraction.status == "failed",
                                                   DocumentExtraction.updated_at >= since.replace(tzinfo=None)).count(),
         "hint": "學生上傳的成績單或證照，系統沒能讀出上面的字；連續失敗請檢查文字辨識設定", "href": url_for("admin.ocr_settings_page")},
        # 12-02 使用者：頂端列信封送來的回報，管理員登入時要看得到還有幾則沒處理
        {"key": "feedback", "label": "使用者回報待處理", "count": _feedback_unhandled(),
         "hint": "學生、老師、科辦從頂端列信封按鈕送來的問題，看完標記處理狀態",
         "href": url_for("feedback.admin_list", status="待處理")},
    ]
    if _drive_disconnected():
        todos.append({"key": "storage-disconnected", "label": "雲端儲存未連線", "count": 1,
                      "hint": "設定要存到 Google 雲端硬碟，但目前沒有連線，檔案暫存本機",
                      "href": url_for("storage.settings_page")})
    return todos
