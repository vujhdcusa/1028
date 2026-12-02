"""12-02 使用者：缺曠全部假別都存、都顯示，合計只有一種算法（原本導師預警、實習履歷只算 7 種）。"""
import pytest

from app.services import attendance_import, internship_resume_draft as drafts
from app.services.absence_reader import rows_from_totals


def test_sum_counts_every_leave_type():
    totals = {"曠課": 2, "心理假": 3, "產假": 4, "婚假": 5, "疫苗假": 6, "至今缺課總時數": 99}
    assert attendance_import.absence_sum(totals) == 20   # 總時數不是假別，不重複加
    assert {"心理假", "產假", "婚假", "疫苗假"} <= set(attendance_import.ABSENCE_LABELS)


def test_resume_table_lists_every_leave_type_plus_total():
    assert drafts.ABSENCE_ROWS == [*attendance_import.ABSENCE_LABELS, "總計"]
    rows = rows_from_totals({"疫苗假": 2, "心理假": 1}, "1132", overall=3)["rows"]
    assert len(rows) == len(drafts.ABSENCE_ROWS)
    assert rows[drafts.ABSENCE_ROWS.index("疫苗假")] == "2節" and rows[-1] == "3節"


def test_old_eight_row_draft_moves_to_matching_labels():
    old = {"rows": ["1節", "2節", "3節", "4節", "5節", "6節", "7節", "28節"], "range": "1132", "image": ""}
    rows = drafts._upgrade_absence(old)["rows"]
    labels = drafts.ABSENCE_ROWS
    assert rows[labels.index("曠課")] == "1節" and rows[labels.index("喪假")] == "7節"
    assert rows[labels.index("總計")] == "28節" and rows[labels.index("心理假")] == ""


def test_school_total_including_vaccine_leave_is_accepted():
    """學校總時數含疫苗假時，原本只加 7 種會說「總計比各項加起來還多」擋下。"""
    form = {f"abs_{i}": "" for i in range(len(drafts.ABSENCE_ROWS))}
    form[f"abs_{drafts.ABSENCE_ROWS.index('病假')}"] = "2節"
    form[f"abs_{drafts.ABSENCE_ROWS.index('疫苗假')}"] = "3節"
    form[f"abs_{len(drafts.ABSENCE_ROWS) - 1}"] = "5節"
    drafts.check_absence(form)


def test_word_table_is_filled_by_label_and_extra_leave_gets_a_row():
    from docx import Document
    from app.services import internship_resume as resume
    document = Document(str(resume.TEMPLATE))
    table = document.tables[4]
    before = [row.cells[0].text.strip() for row in table.rows]
    cells = lambda row: row.cells  # noqa: E731
    values = dict.fromkeys(drafts.ABSENCE_ROWS, "")
    values.update({"公假": "2節", "疫苗假": "3節", "總計": "5節"})
    drafts._fill_absence_table(table, values, cells)
    after = {row.cells[0].text.strip(): row.cells[1].text.strip() for row in table.rows}
    assert after["公假"] == "2節" and after["總計"] == "5節" and after["疫苗假"] == "3節"
    labels = [row.cells[0].text.strip() for row in table.rows]
    assert labels.index("疫苗假") == labels.index("總計") - 1 and len(labels) == len(before) + 1
    assert after.get("心理假") is None   # 沒有時數的假別不加列


@pytest.mark.parametrize("value", ["²", "５", "三"])
def test_absence_hours_with_odd_digits_get_a_chinese_message(value):
    """12-02 使用者「這個怎麼可以打中文」：上標數字、全形數字、中文數字都用中文說明擋下，不出現英文錯誤。（僅為測試資料）"""
    with pytest.raises(ValueError) as error:
        drafts.check_absence({"abs_0": value})
    assert "只能填" in str(error.value)
