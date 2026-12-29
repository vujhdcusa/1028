"""12-02 使用者：成績單學期視窗的原圖沒對準那一學期（原本放整份 PDF）。改成只裁那個學年欄、標出這一學期的列。合成資料。"""
from types import SimpleNamespace

from app.routes.student import _term_boxes


def _doc(courses):
    return SimpleNamespace(extraction=SimpleNamespace(result_json={"courses": courses}))


def _course(grade, term, top):
    return {"grade_level": f"{grade}年級", "semester": term, "source_page": 1, "source_rotation": 0,
            "source_bbox": [100 + grade * 600, top, 600 + grade * 600, top + 30]}


def test_term_box_covers_whole_year_column_and_marks_only_that_term():
    courses = [_course(4, "第一學期", 400), _course(4, "第二學期", 440), _course(4, "第一學期", 480),
               _course(3, "第二學期", 400)]
    page, box, rotation, mine = _term_boxes(_doc(courses), 4, 2)
    assert page == 1 and rotation == 0
    assert box == [2500, 400, 3000, 510]          # 整個專四那一欄（上下學期）
    assert mine == [[2500, 440, 3000, 470]]        # 只標第二學期那一列


def test_no_box_when_term_has_no_position():
    assert _term_boxes(_doc([_course(4, "第一學期", 400)]), 4, 2) is None
    assert _term_boxes(_doc([{"grade_level": "4年級", "semester": "第二學期"}]), 4, 2) is None
    assert _term_boxes(SimpleNamespace(extraction=None), 4, 2) is None
