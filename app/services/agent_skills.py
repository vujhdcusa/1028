"""讀 app/agent_skills/<名稱>/SKILL.md：每個招生 Agent 的做法寫在那裡，程式執行時直接讀，不另外抄一份在程式裡。

要改 Agent 怎麼判斷：管理員到「規則與年度資料」頁改「## 給 AI 的指示」那一段，存檔後下一次執行就會用新的。
"""

import re
from pathlib import Path

from app.services import upkeep_files

FOLDER = Path(__file__).resolve().parents[1] / "agent_skills"
SECTION = "給 AI 的指示"


def read(slug):
    """回傳 {"name", "description", "search", "title", "body", "path"}。"""
    text = source(slug)
    _, head, body = text.split("---", 2)
    meta = dict(line.split(":", 1) for line in head.strip().splitlines() if ":" in line)
    meta = {key.strip(): value.strip() for key, value in meta.items()}
    title = re.search(r"^# (.+)$", body, re.M)
    return {"search": "", **meta, "title": title.group(1) if title else slug, "body": body.strip(),
            "path": f"app/agent_skills/{slug}/SKILL.md"}


def instructions(slug, **values):
    """SKILL.md 裡「給 AI 的指示」那一段；{{名稱}} 換成程式帶進來的內容。"""
    text = upkeep_files.skill_instructions(source(slug))
    if not text:        # 管理員存的那一版讀不到指示：改用程式附的原版，排程和按鈕不能因此整個停掉
        text = upkeep_files.skill_instructions(upkeep_files.original("skill", slug))
    if not text:
        raise ValueError(f"{slug} 的 SKILL.md 沒有「{SECTION}」這一段")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def slugs():
    return sorted(path.parent.name for path in FOLDER.glob("*/SKILL.md"))


def source(slug):
    """整份內容：管理員在網頁上改過就用那一版，沒有就用程式附的原版。"""
    return upkeep_files.text("skill", slug)
