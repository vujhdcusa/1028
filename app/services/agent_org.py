"""Agent 組織圖：把 app/agent_skills/ 每個 SKILL.md 的「定義」表整理成一張圖要用的資料。

內容都從技能檔讀，不另外抄一份；技能檔改了，圖跟著變。
「誰會用到誰」照程式實際的呼叫寫在 USES，tests/test_agent_org.py 會核對那些呼叫還在。
"""

import re

from app.services import agent_skills
from app.services.admission_channel_agents import CHANNELS

FORMS = "required-forms-agent"
SHARED = ("find-brochure", "read-brochure-rules", "read-total-scoring")
CHANNEL_SHARED = ("find-brochure", "read-brochure-rules")

# 每個技能檔由哪一支程式讀進去（測試會檢查這支程式裡真的有讀它）
CALLED_FROM = {
    "find-brochure": "app/services/admission_channel_agents.py",
    "read-brochure-rules": "app/services/admission_channel_agents.py",
    "read-total-scoring": "app/services/admission_score_reader.py",
    FORMS: "app/services/admission_forms_agent.py",
}

# 怎麼啟動：畫面上的按鈕，還是本機指令
HOW = {
    "read-total-scoring": "不是畫面上的按鈕：由本機指令 scripts/fill_scores_local.py 執行，補上各校「總成績怎麼算」。",
    FORMS: "管理員在「升學管道與簡章 Agent」頁，對某個招生管道按「找指定表件」時執行。",
    "find-brochure": "招生管道 Agent 找簡章時自動使用，沒有自己的按鈕。",
    "read-brochure-rules": "招生管道 Agent 讀簡章時自動接在指示後面，沒有自己的按鈕。",
}


def definition(slug):
    """技能檔「## 定義」那張表：[(項目, [(文字, 是不是程式名稱), ...]), ...]。"""
    found = re.search(r"^## 定義\n(.*?)(?=^## |\Z)", agent_skills.read(slug)["body"], re.M | re.S)
    rows = []
    for line in (found.group(1) if found else "").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ", 1)]
        if len(cells) != 2 or cells[0] in ("項目", "---") or set(cells[0]) <= set("-: "):
            continue
        parts = [(text, index % 2 == 1) for index, text in enumerate(cells[1].split("`")) if text]
        rows.append((cells[0], parts))
    return rows


def _node(slug, group, **extra):
    skill = agent_skills.read(slug)
    return {"slug": slug, "group": group, "title": skill["title"], "description": skill.get("description", ""),
            "definition": definition(slug), "path": skill["path"], "uses": [], "used_by": [],
            "how": HOW.get(slug, ""), "waiting": 0, "forms_waiting": 0, "channel": None, "label": skill["title"], **extra}


def chart(cards=()):
    """組織圖的資料。cards：admission_channel_agents.overview() 的結果，帶各管道的待核准數（沒給就都是 0）。"""
    by_key = {card["key"]: card for card in cards}
    channels = []
    for key, config in CHANNELS.items():
        card = by_key.get(key, {})
        channels.append(_node(config["skill"], "channel", channel=key, label=config["label"],
                              uses=list(CHANNEL_SHARED), waiting=card.get("waiting", 0),
                              forms_waiting=card.get("forms_waiting", 0),
                              how=f"管理員在「升學管道與簡章 Agent」頁按「{config['label']}」的開始查時執行。"))
    shared = [_node(slug, "shared") for slug in SHARED]
    forms = _node(FORMS, "forms", label="找指定表件", forms_waiting=sum(node["forms_waiting"] for node in channels))
    nodes = {node["slug"]: node for node in [*channels, *shared, forms]}
    for node in channels:
        for slug in node["uses"]:
            nodes[slug]["used_by"].append(node["slug"])
    return {"channels": channels, "shared": shared, "forms": forms, "nodes": nodes,
            "waiting": sum(node["waiting"] for node in channels), "forms_waiting": forms["forms_waiting"]}
