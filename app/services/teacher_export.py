"""導師班級總覽資料整理與 Excel 匯出服務。

依需求產出班級總覽資料（支援網頁總覽表與 Excel 匯出）：
- 工作表「班級總覽」：學號、姓名、班級、送審校系、自傳狀態、自傳字數、學分缺口或畢業門檻狀態、證照數、待確認送審數。
- 工作表「統計」：以 Excel 公式計算總人數、已送審人數、平均自傳字數、自傳字數標準差、尚未起稿人數。
- 專案個資規則：不放自傳全文、不放缺曠資料、不放電話地址。
"""

from io import BytesIO
import openpyxl
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from app.models import LearningProfileOutput, StudentTarget
from app.services import graduation_case_service, graduation_check_service, sheet_safe, student_rules
from app.services.autobiography_service import OUTPUT_TYPE, latest_draft
from app.services.journey_service import build_journey
from app.services.package_service import latest_review


SUBMITTED_STATUSES = ("已送審", "導師請修改", "導師已確認")


def _target_progress(student, journey, targets):
    """計算目標校系準備度與待補類別。"""
    from app.routes.teacher import gap_needs
    from app.services.gap_service import analyze_gap, student_evidence
    if not targets:
        return []
    evidence = student_evidence(student, journey)
    from app.services.admission_service import published_programs
    newest = {program.id for program in published_programs()}
    rows = []
    for target in targets:
        old = target.rule_version_id not in newest
        gap = analyze_gap(student, target.program, journey, evidence)
        rows.append({
            "program": target.program,
            # 走查 P1-3（2026-11-25）：舊學年度簡章的目標和學生端一樣標「舊學年度」，不列待補
            "old": old,
            "readiness": gap["readiness"],
            "needs": [] if old else gap_needs(gap),
            "pending_mapping": any(item["mapping_pending"] or item["fraction"] is None for item in gap["items"]),
        })
    return rows


def _clean_word_count(output):
    """計算自傳草稿之純字元數（排除空白字元與換行）。"""
    if not output or not output.content_json:
        return 0
    paragraphs = output.content_json.get("paragraphs", [])
    total = 0
    for p in paragraphs:
        text = str(p.get("text") or "").strip()
        cleaned = "".join(text.split())
        total += len(cleaned)
    return total


# 讀寫的資料表：招生規則版本、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果、原始文件……
# 功能 C-11、T-02、T-03、T-04、T-05、T-06、T-07、T-09｜共用程式
def build_class_overview_rows(students):
    """整理供導師班級總覽表與 Excel 匯出使用的每一筆學生資料。"""
    rows = []
    for student in students:
        journey = build_journey(student)
        # 走查 P1-3：舊學年度的目標排在最後（和學生端「舊學年度的目標校系」一致）
        slots = student_rules.target_slots(student)
        targets = slots["current"] + slots["old"]
        target_programs = [target.program for target in targets]
        reviews = [latest_review(student, target.program) for target in targets]

        profile = student.student_profile
        student_no = profile.student_no if profile and profile.student_no else "—"
        class_name = profile.class_name if profile and profile.class_name else "—"
        display_name = student.display_name or "—"

        # 送審校系（多個用「、」）
        if target_programs:
            old_ids = {t.rule_version_id for t in slots["old"]}
            target_programs_text = "、".join(f"{p.school_name} {p.department_name}{'（舊學年度）' if p.id in old_ids else ''}"
                                            for p in target_programs)
        else:
            target_programs_text = "—"

        # 自傳狀態（未起稿／草稿／已送審／導師請修改／導師已確認，由該學生各目標校系的 latest_draft 與 latest_review 推得；推不出來寫「—」）
        if targets:
            statuses = []
            drafts = []
            for target in targets:
                draft = latest_draft(student, target.program)
                if draft:
                    drafts.append(draft)
                rev = latest_review(student, target.program)
                if rev and not draft:
                    # 備審可以先送、自傳還沒寫：這一欄講的是自傳，不能因為有送審就寫「已送審」（11-26 走查：已送審卻 0 字）
                    statuses.append("未起稿")
                elif rev:
                    if rev.status == "pending":
                        statuses.append("已送審")
                    elif rev.status == "needs_revision":
                        statuses.append("導師請修改")
                    elif rev.status == "confirmed":
                        statuses.append("導師已確認")
                    else:
                        statuses.append("已送審")
                elif draft:
                    statuses.append("草稿")
                else:
                    statuses.append("未起稿")

            if "已送審" in statuses:
                autobiography_status = "已送審"
            elif "導師請修改" in statuses:
                autobiography_status = "導師請修改"
            elif "導師已確認" in statuses:
                autobiography_status = "導師已確認"
            elif "草稿" in statuses:
                autobiography_status = "草稿"
            else:
                autobiography_status = "未起稿"

            if drafts:
                latest_d = max(drafts, key=lambda d: d.id)
                autobiography_words = _clean_word_count(latest_d)
            else:
                autobiography_words = 0
        else:
            draft = (LearningProfileOutput.query.filter_by(student_id=student.id, output_type=OUTPUT_TYPE)
                     .order_by(LearningProfileOutput.id.desc()).first())
            if draft:
                autobiography_status = "草稿"
                autobiography_words = _clean_word_count(draft)
            else:
                autobiography_status = "未起稿"
                autobiography_words = 0

        # 學分缺口或畢業門檻狀態（沿用 graduation_check_service 既有結果，不要自創規則）
        graduation_status = graduation_check_service.status_text(graduation_check_service.student_status(student))

        # 證照數
        certificate_count = journey["totals"].get("credential", 0)

        # 待確認送審數
        pending = sum(1 for review in reviews if review and review.status == "pending")
        returned = sum(1 for review in reviews if review and review.status == "needs_revision")
        confirmed = sum(1 for review in reviews if review and review.status == "confirmed")
        review_items = [{"program": program, "status": review.status if review else None}
                        for program, review in zip(target_programs, reviews)]

        rows.append({
            "student": student,
            "student_no": student_no,
            "display_name": display_name,
            "class_name": class_name,
            "target_programs_text": target_programs_text,
            "targets": target_programs,  # 志願序＋插大＋舊學年度；收藏不算（12-02）
            "favorite_count": len(slots["favorites"]),
            "target_progress": _target_progress(student, journey, targets),
            "autobiography_status": autobiography_status,
            "autobiography_words": autobiography_words,
            "graduation_status": graduation_status,
            "certificate_count": certificate_count,
            "pending": pending,
            "returned": returned,
            "confirmed": confirmed,
            "review_items": review_items,
            "totals": journey["totals"],
            "missing": len(journey["missing_categories"]),
        })

    return rows


# 讀寫的資料表：招生規則版本、證照成果、課程規劃版本、課程與成績紀錄、學習歷程產出、備審審查紀錄、學習歷程成果、原始文件……
# 功能 T-09｜共用程式
def export_class_overview_xlsx(students):
    """產出導師班級總覽 Excel 檔案（包含班級總覽與統計工作表）。回傳 BytesIO 串流。"""
    wb = openpyxl.Workbook()

    # 工作表 1：「班級總覽」
    ws_overview = wb.active
    ws_overview.title = "班級總覽"

    headers = [
        "學號", "姓名", "班級", "送審校系", "自傳狀態",
        "自傳字數", "學分缺口或畢業門檻狀態", "證照數", "待確認送審數",
    ]
    ws_overview.append(headers)

    header_font = Font(bold=True)
    for col_idx in range(1, len(headers) + 1):
        ws_overview.cell(row=1, column=col_idx).font = header_font

    rows = build_class_overview_rows(students)
    for r in rows:
        ws_overview.append(sheet_safe.safe_row([
            r["student_no"],
            r["display_name"],
            r["class_name"],
            r["target_programs_text"],
            r["autobiography_status"],
            r["autobiography_words"],
            r["graduation_status"],
            r["certificate_count"],
            r["pending"],
        ]))

    last_row = max(2, len(rows) + 1)

    # 凍結首列與前兩欄（在 C2 凍結）
    ws_overview.freeze_panes = "C2"

    # 開啟自動篩選
    ws_overview.auto_filter.ref = f"A1:I{last_row}"

    # 適中欄寬
    col_widths = {
        "A": 14,  # 學號
        "B": 12,  # 姓名
        "C": 14,  # 班級
        "D": 36,  # 送審校系
        "E": 16,  # 自傳狀態
        "F": 14,  # 自傳字數
        "G": 32,  # 學分缺口或畢業門檻狀態
        "H": 12,  # 證照數
        "I": 16,  # 待確認送審數
    }
    for col_letter, width in col_widths.items():
        ws_overview.column_dimensions[col_letter].width = width

    # 工作表 2：「統計」
    ws_stats = wb.create_sheet(title="統計")
    ws_stats.append(["項目", "數值"])
    ws_stats.cell(row=1, column=1).font = header_font
    ws_stats.cell(row=1, column=2).font = header_font

    stat_items = [
        ("總人數", f"=COUNTA('班級總覽'!A2:A{last_row})"),
        # 已送審＝已經送給導師的人：等待導師、導師請修改、導師已確認三種都算；字樣要和「班級總覽」E 欄完全一樣
        ("已送審人數", "=" + "+".join(f"COUNTIF('班級總覽'!E2:E{last_row}, \"{label}\")" for label in SUBMITTED_STATUSES)),
        ("平均自傳字數", f"=IFERROR(AVERAGE('班級總覽'!F2:F{last_row}),0)"),
        ("自傳字數標準差", f"=IFERROR(STDEV('班級總覽'!F2:F{last_row}),0)"),
        ("尚未起稿人數", f'=COUNTIF(\'班級總覽\'!E2:E{last_row}, "未起稿")'),
    ]
    for item_name, formula in stat_items:
        ws_stats.append([item_name, formula])

    ws_stats.column_dimensions["A"].width = 20
    ws_stats.column_dimensions["B"].width = 24

    # 工作表 3：「欄位說明」（2026-12-01 使用者：老師打開不知道每欄是什麼；文字和系統的 Excel 欄位說明頁同一份）
    from app.services import excel_guide
    ws_help = wb.create_sheet(title="欄位說明")
    ws_help.append(["欄位", "意思與算法"])
    for cell in ws_help[1]:
        cell.font = header_font
    for name, meaning in excel_guide.column_lines(excel_guide.TEACHER):
        ws_help.append([name, meaning])
        if name.startswith("【"):
            ws_help.cell(row=ws_help.max_row, column=1).font = header_font
    ws_help.column_dimensions["A"].width = 24
    ws_help.column_dimensions["B"].width = 90

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream
