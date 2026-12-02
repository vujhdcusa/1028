"""備審目錄（12-02 使用者）：長條像完成進度改成文字；「其他佐審資料」等沒分類的評分項目也要對到章節。"""
from types import SimpleNamespace

from app.services.gap_service import chapter_order


def _program(*items):
    return SimpleNamespace(items=[SimpleNamespace(source_item_name=name, weight_percent=weight, category_keys=keys)
                                  for name, weight, keys in items])


def test_unclassified_other_item_counts_for_chapter_10():
    chapters = chapter_order(_program(("書面資料審查", 70, ["autobiography"]), ("其他佐審資料", 30, [])))
    other = next(c for c in chapters if c["code"] == "10")
    assert other["weight"] == 30 and other["weight_item"] == "其他佐審資料"


def test_name_rules_for_grades_and_motivation():
    chapters = {c["code"]: c for c in chapter_order(_program(("成績證明", 40, []), ("就學動機與工作經歷簡述", 60, [])))}
    assert chapters["03"]["weight"] == 40
    assert chapters["04"]["weight"] == 60 and chapters["05"]["weight"] == 60


def test_exam_item_is_not_a_chapter():
    chapters = chapter_order(_program(("二技統一入學測驗（國文、英文）", 50, []), ("自傳", 50, ["autobiography"])))
    assert all(c["weight_item"] != "二技統一入學測驗（國文、英文）" for c in chapters)


def test_template_shows_weight_as_text_not_bar():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "app" / "templates" / "student_gap.html").read_text(encoding="utf-8")
    assert "toc__bar" not in html and "data-toc-weight" in html and "算在「" in html
