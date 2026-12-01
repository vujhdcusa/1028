"""實習自傳「＋ 新增段落」（2026-12-01 使用者：可以讓學生自由填寫或者增加段落）。全部是假資料，僅為測試資料。"""
from werkzeug.datastructures import MultiDict

from app.services import internship_resume as resume

OPTIONS = {"credentials": [], "experiences": []}


def test_extra_paragraphs_follow_the_four_sections():
    form = MultiDict([("bio_mode", "guided"), ("text_family", "假的家庭"),
                      ("extra_title", "參加過的專案"), ("extra_text", "做過假的點餐系統"),
                      ("extra_title", ""), ("extra_text", ""),            # 空的那段不收
                      ("extra_title", "為什麼想實習"), ("extra_text", "")])
    choices = resume.read_choices(form, OPTIONS)
    assert choices["extras"] == [{"title": "參加過的專案", "text": "做過假的點餐系統"},
                                 {"title": "為什麼想實習", "text": ""}]
    blocks = resume.autobiography_blocks(choices)
    assert [b[0] for b in blocks][-2:] == ["參加過的專案", "為什麼想實習"]
    assert blocks[-2][1] == "做過假的點餐系統"


def test_extra_paragraphs_are_capped_and_ignored_in_free_mode():
    pairs = []
    for i in range(10):
        pairs += [("extra_title", f"段{i}"), ("extra_text", "假")]
    choices = resume.read_choices(MultiDict(pairs), OPTIONS)
    assert len(choices["extras"]) == resume.EXTRA_LIMIT
    free = resume.read_choices(MultiDict([("bio_mode", "free"), ("text_free", "整篇自己寫")] + pairs), OPTIONS)
    assert resume.autobiography_blocks(free) == [("", "整篇自己寫", [])]
