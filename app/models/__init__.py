# 匯入資料模型，讓應用程式及資料庫遷移能取得各資料表定義。
from app.models.agent_task import AgentTask
from app.models.attendance import AttendanceSummary
from app.models.admission_result import StudentAdmissionResult, StudentOutcome
from app.models.autobiography_comment import AutobiographyComment
from app.models.autobiography_suggestion import AutobiographySuggestion
from app.models.ai_usage import AiDailyUsage
from app.models.audit_log import AuditLog
from app.models.portfolio import Portfolio, PortfolioDomainTag, PortfolioEvidence
from app.models.school import School, SchoolDepartmentLink
from app.models.award_record import SchoolAwardRecord
from app.models.certificate import AwardCertificate
from app.models.project import (
    ProjectGroup,
    ProjectMember,
    ProjectType,
    RequirementItem,
    RequirementTemplate,
    StudentProjectAssignment,
)
from app.models.submission import PortfolioGoalSnapshot, PortfolioSubmission, SubmissionEvidence
from app.models.review import ProjectReviewResult, ProjectRevisionRecord, SubmissionAssignment, TeacherReviewFeedback
from app.models.learning_profile import (
    CourseRule,
    CredentialRecord,
    DocumentExtraction,
    LearningCourseRecord,
    LearningProfileOutput,
    SourceDocument,
)
from app.models.user import StudentProfile, User, UserBackupCode, UserPasskey
from app.models.identity import UserIdentity
from app.models.transfer_plan import TransferPlan, TransferPlanSubject
from app.models.admission import (
    AdmissionEligibilityRule,
    AdmissionProgram,
    AdmissionRequiredForm,
    AdmissionRequirementItem,
    AdmissionRuleItemCategory,
    AdmissionScheduleEvent,
    AdmissionSkillRelevance,
    ClassAdvisor,
    PackageReview,
    StudentSchoolForm,
    StudentTarget,
)
from app.models.student_calendar_event import StudentCalendarEvent
from app.models.p0_workbench import (
    ConsentRecord,
    PuzzlePiece,
    PuzzleEvidence,
    EditableDraft,
    ApiKeyMetadata,
    PublicSource,
    PublicSourceSnapshot,
    PublicSourceChange,
    PublicSourcePublication,
)
from app.models.transfer_credit import TransferCreditRecord
from app.models.system_setting import SystemSetting
from app.models.google_doc import AutobiographyGoogleDoc, StudentDriveFolder
from app.models.match_filter import MatchFilterOption
from app.models.graduation_case import GraduationCase, GraduationCaseEvent, Notification
from app.models.form_library import FormCategory, FormItem, FormItemVersion
from app.models.curriculum import CurriculumCourse, CurriculumVersion
from app.models.announcement import Announcement, AnnouncementRead
from app.models.developer_override import DeveloperOverride

__all__ = [
    "AutobiographyComment",
    "AutobiographySuggestion",
    "AiDailyUsage",
    "AwardCertificate",
    "SchoolAwardRecord",
    "AgentTask",
    "AuditLog",
    "Portfolio",
    "PortfolioEvidence",
    "StudentProfile",
    "User",
    "ProjectType",
    "RequirementTemplate",
    "RequirementItem",
    "ProjectGroup",
    "ProjectMember",
    "StudentProjectAssignment",
    "PortfolioSubmission",
    "PortfolioGoalSnapshot",
    "SubmissionEvidence",
    "SubmissionAssignment",
    "TeacherReviewFeedback",
    "ProjectReviewResult",
    "ProjectRevisionRecord",
    "SourceDocument",
    "DocumentExtraction",
    "LearningCourseRecord",
    "CourseRule",
    "CredentialRecord",
    "LearningProfileOutput",
    "ConsentRecord",
    "PuzzlePiece",
    "PuzzleEvidence",
    "EditableDraft",
    "ApiKeyMetadata",
    "PublicSource",
    "PublicSourceSnapshot",
    "PublicSourceChange",
    "PublicSourcePublication",
    "AdmissionProgram",
    "AdmissionRequiredForm",
    "AdmissionEligibilityRule",
    "AdmissionRequirementItem",
    "AdmissionRuleItemCategory",
    "PortfolioDomainTag",
    "School",
    "SchoolDepartmentLink",
    "AdmissionScheduleEvent",
    "StudentSchoolForm",
    "StudentTarget",
    "StudentCalendarEvent",
    "ClassAdvisor",
    "PackageReview",
    "TransferCreditRecord",
    "SystemSetting",
    "AutobiographyGoogleDoc",
    "StudentDriveFolder",
    "MatchFilterOption",
    "GraduationCase",
    "GraduationCaseEvent",
    "Notification",
    "FormCategory",
    "FormItem",
    "FormItemVersion",
    "CurriculumVersion",
    "CurriculumCourse",
    "UserBackupCode",
    "UserPasskey",
    "TransferPlan",
    "TransferPlanSubject",
    "Announcement",
    "AnnouncementRead",
    "DeveloperOverride",
]

from app.models.transfer_review import TransferReviewCase, TransferReviewEvent
from app.models.term_review import TermReview, TermReviewSuggestion
from app.models.nav_pref import UserNavPreference
from app.models.password_reset import PasswordResetCode
