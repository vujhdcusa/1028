"""本機免費 AI 補評分（2026-12-13 使用者：有沒有免費方法）。AI、連線都是假的；學校與簡章僅為測試資料。"""
from app.services import admission_score_reader as reader

WANNENG = "肆、審查項目與評分標準 審查項目分數(最高) 1 學業成績 100 採計歷年學業成績總平均 2 書面資料審查 200 技術士證 3 特種身分加分 增加10％"
COVER = "測試科技大學二技進修部簡章"


def row(name, number, unit="%"):
    return {"name": name, "number": number, "unit": unit}


def test_points_are_converted_by_the_program_and_bonus_points_are_not_an_item():
    said = [row("學業成績", 100, "分"), row("書面資料審查", 200, "分"), row("特種身分加分", 10)]
    items, page = reader.check(said, [COVER, WANNENG], (1, 2), "企業管理系", ["企業管理系"])

    assert [(item["name"], item["weight"]) for item in items] == [("學業成績", 33), ("書面資料審查", 67)] and page == 2
    assert "grades" in items[0]["categories"] and "credential" in items[1]["categories"]


def test_made_up_numbers_are_refused():
    assert reader.check([row("學業成績", 50), row("書面資料審查", 50)], [WANNENG], (1,), "企業管理系", [])[0] == []
    assert reader.check([row("書面審查", 60)], ["書面審查 60%"], (1,), "企業管理系", [])[0] == []        # 加起來不是 100


def test_full_marks_for_every_item_do_not_mean_equal_shares():
    said = [row("在校成績", 100, "分"), row("自傳", 100, "分")]
    assert reader.check(said, ["在校成績 滿分 100 分 自傳 滿分 100 分"], (1,), "企業管理系", [])[0] == []
    assert len(reader.check(said, ["總分 200 分 在校成績 100 分 自傳 100 分"], (1,), "企業管理系", [])[0]) == 2


def test_exam_shares_are_removed_and_the_real_page_is_found():
    pages = ["B 類考生 學測成績 A 20% 書審 30%", "進修部考生 在校學業平均成績＝A (25%) 書面審查成績＝B (25%) 面試 (50%)"]
    items, page = reader.check([row("在校學業平均成績", 25), row("書面審查成績", 25), row("面試", 50)], pages, (1, 2), "機械工程系", [])

    assert [item["weight"] for item in items] == [50, 50] and page == 2


def test_scores_of_another_department_are_not_used():
    pages = ["數學系 書面審查 40% 面試 60%", "物理學系 書面審查 50% 面試 50%"]
    said = [row("書面審查", 40), row("面試", 60)]
    assert reader.check(said, pages, (1, 2), "物理學系", ["數學系", "物理學系"])[0] == []
    assert reader.pick_pages(pages, "物理學系") == (2,)


def test_when_a_page_has_several_formulas_only_the_one_written_for_that_department_counts():
    said = [row("書面審查成績", 50), row("在校成績", 50)]
    classes = "A 類 應用日語系 C 類 應用英語系 企業管理系 A 類算法 書面審查成績×50%+在校成績×50% C 類算法 書面審查成績×10%+在校成績×90%"
    names = ["應用日語系", "應用英語系", "企業管理系"]
    assert reader.check(said, [classes], (1,), "應用英語系", names)[0] == []
    first, second = classes.split(" C 類算法")       # 另一種算法寫在沒挑到的下一頁
    assert reader.check(said, [first, second], (1,), "應用英語系", names)[0] == []

    table = "應用英語系 書面審查成績 50% 在校成績 50% 企業管理系 書面審查成績 20% 在校成績 80%"
    assert len(reader.check(said, [table], (1,), "應用英語系", names)[0]) == 2
    assert reader.check(said, [table], (1,), "企業管理系", names)[0] == []


def test_art_skills_and_law_exams_are_not_review_items():
    """2026-12-14 實測：臺藝大的「創意表現」是術科、實踐法律系考民法刑法，都被當成書面審查。"""
    said = [row("資料審查", 40), row("創意表現", 60)]
    items, _ = reader.check(said, ["視覺傳達設計學系 資料審查 40% 專業術科 創意表現 60%"], (1,), "視覺傳達設計學系", [])
    assert [(item["name"], item["weight"]) for item in items] == [("資料審查", 100)]
    assert reader.check([row("民法總則", 50), row("刑法總則", 50)], ["法律學系 民法總則 50% 刑法總則 50%"], (1,), "法律學系", [])[0] == []


def test_a_joint_brochure_page_must_belong_to_the_same_school():
    said, page = [row("書面資料審查", 100)], "國立別校科技大學 電子工程系 書面資料審查 100%"
    assert reader.check(said, [page], (1,), "電子工程系", [], "測試科技大學")[0] == []
    assert reader.check(said, [page], (1,), "電子工程系", [], "國立別校科技大學")[0]


def test_a_subtotal_is_not_another_item():
    said = [row("資料審查", 200, "分"), row("最高學歷歷年成績", 100, "分"), row("其他有利審查資料", 100, "分")]
    items, _ = reader.check(said, ["視光系 資料審查：200 分 一、最高學歷歷年成績：100 分 二、其他有利審查資料：100 分"], (1,), "視光系", [])
    assert [(item["name"], item["weight"]) for item in items] == [("最高學歷歷年成績", 50), ("其他有利審查資料", 50)]


def test_the_whole_formula_is_copied_from_the_brochure_including_exams():
    """2026-12-14 使用者：筆試、面試也要寫進去，學生老師才不用翻簡章；照抄，不換算。"""
    pages = ["應用外語系 筆試（克漏字測驗）10% 書面審查 90%"]
    note = reader.total_note([row("書面審查", 90), row("筆試", 10)], pages, (1,), "應用外語系", [])
    assert note["text"] == "總成績：筆試 10%、書面審查 90%" and note["page"] == "第1頁" and note["pending"]

    law = [row("民法總則", 50), row("刑法總則", 50)]
    pages = ["法律學系 民法總則 50% 刑法總則 50%"]
    assert "民法總則 50%" in reader.total_note(law, pages, (1,), "法律學系", [])["text"]
    points = [row("學業成績", 100, "分"), row("書面資料審查", 200, "分")]
    assert reader.total_note(points, [WANNENG], (1,), "企業管理系", [])["text"] == "總成績：學業成績 100 分、書面資料審查 200 分"


def test_a_page_without_exams_whose_shares_add_up_needs_no_ai():
    page = "數學系 資料審查 1.歷年成績單 50% 2.自傳 讀書計畫 50% 備註 資料審查滿分 100 分"
    assert reader.paper_only_note([page], (1,), "數學系", ["物理學系"])["text"] == "總成績：書面審查 100%（沒有筆試、面試）"
    assert reader.paper_only_note([page + " 面試另行通知"], (1,), "數學系", []) is None
    assert reader.paper_only_note([page + " 物理學系"], (1,), "數學系", ["物理學系"]) is None


def test_figures_of_the_next_department_on_the_same_page_are_refused():
    """實測樹德：小模型把藝術管理系抄成隔壁表演藝術系的 40、60。"""
    page = ("表演藝術系 面試（含術科）：演藝主專長，佔40% 書審：自傳，佔60% "
            "藝術管理系 面試：專業學習基礎、未來發展潛能，佔20% 書審：自傳，佔80% 社會工作系 面試：佔20% 書審：佔80%")
    everyone = ["表演藝術系", "藝術管理系", "社會工作系"]
    assert reader.total_note([row("面試", 40), row("書審", 60)], [page], (1,), "藝術管理系", everyone) is None
    assert "面試 20%、書審 80%" in reader.total_note([row("面試", 20), row("書審", 80)], [page], (1,), "藝術管理系", everyone)["text"]
    assert "40%" in reader.total_note([row("面試（含術科）", 40), row("書審", 60)], [page], (1,), "表演藝術系", everyone)["text"]


def test_joint_transfer_weights_are_copied_by_the_program_itself():
    """實測台聯大：權重寫成 [1.5]，小數不能丟；二、三年級算法不同要分開列；同名的系要對到自己的學校。"""
    page = ("310中央大學電機工程學系(二年級)21微積分[1.5](0007)普通物理[1.5](0008)英文[1](0001)===="
            "308中央大學機械工程學系(二年級)21微積分[2](0007)英文[1](0001)===="
            "309中央大學機械工程學系(三年級)※限符合報考三年級資格者選填21====審查[1](308R)"
            "401政治大學經濟學系(二年級)11經濟學[2](0006)英文[1](0001)")
    assert "微積分 ×1.5、普通物理 ×1.5、英文 ×1" in reader.times_note([page], (1,), "中央大學電機工程學系", "國立中央大學")["text"]
    both = reader.times_note([page], (1,), "中央大學機械工程學系", "國立中央大學")["text"]
    assert "二年級 微積分 ×2" in both and "三年級 審查 ×1" in both
    assert reader.times_note([page], (1,), "經濟學系", "國立中央大學") is None
    assert "經濟學 ×2" in reader.times_note([page], (1,), "經濟學系", "國立政治大學")["text"]


def test_multiples_must_sit_in_the_departments_own_paragraph():
    rows = [row("術科", 1, "倍"), row("面試", 2, "倍")]
    names = ["視覺藝術學系", "設計學系"]
    page = "視覺藝術學系 總成績計算方式 術科×1+面試×2 設計學系 總成績計算方式 面試×1"
    assert reader.total_note(rows, [page], (1,), "視覺藝術學系", names)["text"] == "總成績：術科 ×1、面試 ×2"
    assert reader.total_note(rows, [page], (1,), "設計學系", names) is None


def test_formula_reads_leading_shares_without_ai_and_refuses_when_unsure():
    names = ["應用英語系", "護理系"]
    page = "應用英語系 項目 佔總成績比例 書面資料審查90% 統一入學測驗成績10% 報名資料 護理系 書面審查 60% 書面審查 40%"
    assert reader.shares_note([page], "應用英語系", names)["text"] == "總成績：書面審查 90%、統測 10%"
    assert reader.shares_note([page], "護理系", names) is None            # 同一種寫了兩個數字
    assert reader.shares_note([page, "應用英語系 面試 50% 書面審查 50%"], "應用英語系", names) is None   # 兩段不一樣


def test_ai_answer_passes_when_it_equals_the_leading_shares_of_the_section():
    """實測：AI 把「護理類統測」抄成「護理統測」，逐字比對會擋掉對的答案；改比這一段最前面的百分比。"""
    page = ("護理系 1.護理類統測平均分數(50%) 2.書面資料審查(50%) 書面審查資料：1.歷年成績單30% 2.證照20% 3.自傳50% "
            "視光系 1.共同類統測平均分數(5%) 2.書面資料審查(95%)")
    names = ["護理系", "視光系"]
    assert reader.total_note([row("護理統測平均分數", 50), row("書面資料審查", 50)], [page], (1,), "護理系", names)
    assert reader.total_note([row("統測", 5), row("書面資料審查", 95)], [page], (1,), "護理系", names) is None
    joint = "A01中興大學歷史學系(1101) 中國通史*1 世界通史*1"
    times = [row("中國通史", 1, "倍"), row("世界通史", 1, "倍")]
    assert reader.total_note(times, [joint], (1,), "歷史學系", [], home="國立中正大學") is None
    assert reader.total_note(times, [joint], (1,), "歷史學系", [], home="國立中興大學")


def test_groups_of_the_same_department_use_their_own_section():
    """實測：輔英護理系 B 組被答成 A 組的「統測 100%」，要擋下。"""
    page = ("護理系A組 報名資格 成績計算 統一入學測驗加權成績100% 注意事項 "
            "護理系B組 報名資格 書面審查 自傳70% 其他有利審查資料30% 注意事項")
    names = ["護理系(A組)", "護理系(B組)", "視光系"]
    assert reader.total_note([row("統一入學測驗", 100)], [page], (1,), "護理系(B組)", names) is None
    assert reader.total_note([row("自傳", 70), row("其他有利審查資料", 30)], [page], (1,), "護理系(B組)", names)
    assert reader.total_note([row("統一入學測驗加權成績", 100)], [page], (1,), "護理系(A組)", names)
    assert reader.paper_only_note([page], (1,), "護理系(A組)", names) is None


def test_single_full_share_must_be_a_main_part_not_a_sub_item():
    """實測：龍華電機「書面審查資料 100%　順序 1 自傳」被答成「自傳 100%」。"""
    page = "電機工程系 指定項目 占總成績比率 書面審查資料100% 1自傳 2讀書計畫"
    assert reader.total_note([row("自傳", 100)], [page], (1,), "電機工程系", ["電機工程系"]) is None
    assert reader.total_note([row("書面審查資料", 100)], [page], (1,), "電機工程系", ["電機工程系"])
