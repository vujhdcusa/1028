"""導師學生名單：自傳進度看板（五欄人數、點一欄名單只留那一欄）與六類資料缺漏表（12-28 顧問建議 B、C）。

數字只用 teacher_export.build_class_overview_rows() 已算好的自傳狀態與六類筆數，畫面只負責排序、數人數。
僅為測試資料：不連線，學生都是測試帳號。
"""
import re

from app.extensions import db
from app.models import ClassAdvisor
from app.services import teacher_export
from tests.test_graduation_case_pages import as_user, make_case, pages_app

KINDS = ["grades", "credential", "activity", "competition", "service", "leadership"]
STEPS = ["未起稿", "草稿", "已送審", "導師請修改", "導師已確認"]


def _fake_rows(monkeypatch, plan):
    """拿真的那一列當底，依 plan 複製成好幾位（僅為測試資料）。plan：[(姓名, 自傳狀態, 沒有資料的類別)]"""
    real = teacher_export.build_class_overview_rows

    def build(students):
        rows = real(students)
        if not rows:
            return rows
        out = []
        for name, status, lacking in plan:
            row = dict(rows[0])
            row["display_name"] = name
            row["autobiography_status"] = status
            row["totals"] = {key: (0 if key in lacking else 2) for key in KINDS}
            row["missing"] = len(lacking)
            out.append(row)
        return out

    monkeypatch.setattr(teacher_export, "build_class_overview_rows", build)


def _board(html):
    return {name: int(n) for name, n in re.findall(r'data-bio-col="([^"]+)" data-bio-count="(\d+)"', html)}


PLAN = [
    ("測試甲", "未起稿", ["competition", "leadership", "service"]),
    ("測試乙", "未起稿", []),
    ("測試丙", "草稿", ["competition"]),
    ("測試丁", "已送審", ["competition", "credential"]),
    ("測試戊", "已送審", []),
    ("測試己", "導師請修改", ["leadership"]),
    ("測試庚", "導師已確認", []),
]


def test_board_five_columns_in_order_with_head_counts(tmp_path, monkeypatch):
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, PLAN)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    board = _board(html)
    assert list(board) == STEPS  # 由左到右：未起稿 → 草稿 → 已送審 → 請修改 → 已確認
    assert board == {"未起稿": 2, "草稿": 1, "已送審": 2, "導師請修改": 1, "導師已確認": 1}
    assert sum(board.values()) == len(PLAN)
    assert "7 人，由左到右" in html
    # 上方件數卡的「待審」算的是備審；看板這一句要講明這裡只算自傳，兩個數字才不會被當成對不上
    assert "這裡只算自傳；備審資料送審的人數看上面的「待審」" in html
    # 「已送審」那一欄標「等你看」，而且只有它用提醒色
    todo = re.findall(r'class="bio-board__col bio-board__col--todo"[^>]*data-bio-col="([^"]+)"', html)
    assert todo == ["已送審"]
    # 每一欄的名字前面都有「自傳」兩個字（「自傳已送審」），和上面件數卡的「待審」分得開
    assert re.search(r'data-bio-col="已送審"[^>]*><b>2</b><span class="bio-board__name"><span class="bio-board__pre">自傳</span>已送審</span><span class="bio-board__hint">等你看</span>', html)
    assert html.count('<span class="bio-board__pre">自傳</span>') == 5


def test_board_click_keeps_only_that_status_rows(tmp_path, monkeypatch):
    """點一欄＝選一個單選鈕；樣式把其他狀態的列藏起來。這裡核對每一列的標記和欄的人數對得上。"""
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, PLAN)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    marks = re.findall(r'<tr class="row-link[^>]*data-bio="(\d)"', html)
    assert len(marks) == len(PLAN)
    for index, status in enumerate(STEPS):
        count = _board(html)[status]
        assert marks.count(str(index)) == count
        assert f'id="bio-pick-{index}"' in html and f'for="bio-pick-{index}"' in html
        assert f'#bio-pick-{index}:checked ~ .table-wrap tbody tr[data-bio]:not([data-bio="{index}"])' in html
        assert f"7 人中 {count} 人" in html  # 篩選後那一句寫「幾人中幾人」
    assert 'id="bio-pick-all" checked' in html and 'for="bio-pick-all">看全部 7 人' in html
    # 「幾人中幾人」講明是全部學生的數字；再加其他篩選後實際顯示幾人由畫面上的程式填進另一句
    assert html.count("（這是全部學生的數字") == 5
    assert html.count("data-bio-shown hidden>再加上搜尋、「只看有待確認」或件數卡篩選後，名單現在顯示 <b data-bio-shown-n>") == 5
    for index, status in enumerate(STEPS):
        assert f'data-bio-now="{index}" data-bio-now-count="{_board(html)[status]}"' in html
    # 展開列跟著原來那一列一起藏
    assert len(re.findall(r'<tr class="row-expand"[^>]*data-bio="\d"', html)) == len(PLAN)


def test_board_column_with_nobody_cannot_be_clicked(tmp_path, monkeypatch):
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, [("測試甲", "草稿", []), ("測試乙", "草稿", [])])
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert _board(html) == {"未起稿": 0, "草稿": 2, "已送審": 0, "導師請修改": 0, "導師已確認": 0}
    assert html.count('class="bio-board__col bio-board__col--none"') == 4 and html.count("沒有人</span>") == 4
    assert 'id="bio-pick-0"' not in html and 'id="bio-pick-1"' in html  # 0 人的欄沒有可以選的鈕
    assert "bio-board__col--todo" not in html.split("</style>", 1)[1]  # 沒有人等你看就不出現提醒色


def test_gap_table_dots_order_totals_and_top_sentence(tmp_path, monkeypatch):
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, PLAN)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    panel = html[html.index('id="data-gaps"'):]
    rows = re.findall(r'<tr data-gap-row data-gap-missing="(\d)">(.*?)</tr>', panel, re.S)
    assert [int(n) for n, _ in rows] == [3, 2, 1, 1]  # 缺最多的排最上面；六類都有的不列
    names = [re.search(r">([^<]+)</a>", body).group(1) for _, body in rows]
    assert names == ["測試甲", "測試丁", "測試丙", "測試己"]
    # 只有缺的格子有圓點，而且附一段文字（不只靠顏色）
    assert re.findall(r'data-gap-dot="(\w+)"', rows[0][1]) == ["competition", "service", "leadership"]
    assert rows[0][1].count("<td></td>") == 3 and "缺競賽</span>" in rows[0][1]
    assert sum(len(re.findall("data-gap-dot", body)) for _, body in rows) == 7
    totals = dict(re.findall(r'data-gap-total-of="(\w+)">(\d+) 人', panel))
    assert totals == {"grades": "0", "credential": "1", "activity": "0", "competition": "3", "service": "1", "leadership": "2"}
    assert "這類共缺" in panel
    lead = re.search(r"data-gap-lead>([^<]+)<", panel).group(1)
    assert lead == "五專四甲 7 人中，最缺的是「競賽」，3 人還沒有。" or lead == "你帶的學生 7 人中，最缺的是「競賽」，3 人還沒有。"
    assert "其餘 3 人六類都有資料" in panel
    assert 'href="#data-gaps"' in html and "data-no-stack" in panel  # 上面那一句連到這張表；手機上維持表格


def test_gap_sentence_when_several_kinds_tie(tmp_path, monkeypatch):
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, [("測試甲", "草稿", ["competition", "service"]), ("測試乙", "草稿", [])])
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert "2 人中，最缺的是「競賽」、「服務學習」，各有 1 人還沒有。" in html
    _fake_rows(monkeypatch, [("測試甲", "草稿", KINDS), ("測試乙", "草稿", [])])
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert "2 人中，六類各有 1 人還沒有，沒有哪一類特別缺。" in html


def test_gap_empty_state_when_everyone_has_all_six(tmp_path, monkeypatch):
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, [("測試甲", "草稿", []), ("測試乙", "未起稿", [])])
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    panel = html[html.index('id="data-gaps"'):]
    assert "六類資料都有了" in panel and "data-gap-table" not in panel and "gap-dot\"" not in panel
    assert "2 人六類都有資料了。" in html and 'href="#data-gaps"' not in html


def test_no_class_shows_neither_board_nor_gap_table(tmp_path):
    app = pages_app(tmp_path)
    make_case(app)
    with app.app_context():
        ClassAdvisor.query.delete()
        db.session.commit()
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    assert "還沒有負責的班級" in html
    assert "data-bio-board" not in html and 'id="data-gaps"' not in html and "data-gap-jump" not in html


def test_numbers_match_source_function_without_any_patch(tmp_path):
    """不換資料：畫面上的人數要等於來源函式算出來的。"""
    app = pages_app(tmp_path)
    make_case(app)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    with app.app_context():
        from app.models import User
        from app.services.teacher_scope import students_for_teacher
        rows = teacher_export.build_class_overview_rows(students_for_teacher(User.query.filter_by(username="tea").one()))
    board = _board(html)
    for status in STEPS:
        assert board[status] == sum(1 for row in rows if row["autobiography_status"] == status)
    totals = dict(re.findall(r'data-gap-total-of="(\w+)">(\d+) 人', html))
    lacking = {key: sum(1 for row in rows if not row["totals"].get(key, 0)) for key in KINDS}
    if any(lacking.values()):
        assert {key: int(n) for key, n in totals.items()} == lacking
        assert len(re.findall("data-gap-row", html)) == sum(1 for row in rows if row["missing"])
    else:
        assert "六類資料都有了" in html


def test_zero_rows_note_with_clear_link(tmp_path, monkeypatch):
    """看板和搜尋、「只看有待確認」一起用篩到 0 列：表格下面有一句白話說明和清除篩選的連結（一開始藏著）。"""
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, PLAN)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    note = re.search(r'<p class="roster-none" data-roster-none role="status" hidden>([^<]+)<a href="([^"]+)" data-roster-none-clear>([^<]+)</a></p>', html)
    assert note and note.group(1) == "這個條件下沒有學生。" and note.group(3) == "清除篩選"
    assert note.group(2) == "/teacher/roster"  # 回到沒有任何篩選的名單
    assert html.index("</table>") < html.index("data-roster-none") < html.index('id="data-gaps"')
    # 帶班級篩選進來時，清除後留在同一班
    html = as_user(app, "tea").get("/teacher/roster?class_name=五專四甲&pending=1").get_data(as_text=True)
    href = re.search(r'<a href="([^"]+)" data-roster-none-clear>', html).group(1)
    assert href.startswith("/teacher/roster?class_name=") and "pending" not in href


def test_first_screen_is_compact_on_desktop(tmp_path, monkeypatch):
    """1366 寬第一屏要看得到第一位學生：看板每欄排成一行、缺漏那一句和狀態篩選同一列、工具列一列；手機維持五欄不橫捲。"""
    app = pages_app(tmp_path)
    make_case(app)
    _fake_rows(monkeypatch, PLAN)
    html = as_user(app, "tea").get("/teacher/roster").get_data(as_text=True)
    style = html.split("</style>", 1)[0]
    desktop = style[style.index("@media (min-width: 1100px) {\n  [data-page=\"teacher-roster\"] .roster-topline"):]
    assert ".bio-board__col { flex-direction: row;" in desktop
    assert ".teacher-roster-toolbar { display: flex;" in desktop
    assert "grid-template-columns: repeat(5, minmax(0, 1fr))" in style  # 任何寬度都是五欄等分，不會撐出橫向捲動
    top = html[html.index('<div class="roster-topline">'):html.index('id="class-roster"')]
    assert 'class="statusbar"' in top and "data-gap-jump" in top
