"""導師稱呼：名字後面加「老師」；名字本身已經是「陳導師」「王老師」時不重複加（2026-12-24 回報 F-348）。"""

TITLES = ("老師", "導師", "主任", "教授")


# 功能 T-10｜共用程式
def with_title(name):
    name = (name or "").strip()[:40]
    return name if name.endswith(TITLES) else f"{name}老師"
