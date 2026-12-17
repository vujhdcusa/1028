"""每個技能檔開頭都有固定格式的「定義」，而且裡面寫的程式名稱真的存在（2026-12-14，12-12 指導老師要求技能檔寫清楚）。"""
import importlib
import re

from app.services import agent_skills

FIELDS = ("負責什麼", "輸入", "用到的工具", "輸出", "什麼情況留空")


def definition(slug):
    found = re.search(r"^## 定義\n(.*?)(?=^## )", agent_skills.read(slug)["body"], re.M | re.S)
    assert found, f"{slug} 沒有「定義」這一段"
    return dict(re.findall(r"^\| (\S+) \| (.+) \|$", found.group(1), re.M))


def test_every_skill_has_the_five_fields():
    assert len(agent_skills.slugs()) == 11
    for slug in agent_skills.slugs():
        rows = definition(slug)
        assert [name for name in FIELDS if rows.get(name, "").strip()] == list(FIELDS), slug


def test_named_functions_exist():
    for slug in agent_skills.slugs():
        for module, name in re.findall(r"`(admission_\w+)\.(\w+)`", definition(slug)["用到的工具"]):
            assert hasattr(importlib.import_module(f"app.services.{module}"), name), f"{slug}：{module}.{name} 不存在"


def test_named_skills_exist_and_instructions_still_load():
    for slug in agent_skills.slugs():
        for other in re.findall(r"`([a-z-]+)` 技能", definition(slug)["用到的工具"]):
            assert other in agent_skills.slugs(), f"{slug} 提到的技能 {other} 不存在"
        assert agent_skills.instructions(slug, 資料類別="x").strip()   # 加了定義，不能弄壞「給 AI 的指示」
