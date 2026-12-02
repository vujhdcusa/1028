"""學生端校系清單上方的學年度提示：依資料實際的學年度與查詢日期組句，不寫死年份。

查詢日期優先用校系的 `checked_at`，沒有時讀出處說明裡的「YYYY-MM-DD核對」。
讀不到學年度時，寫「依各校最新公告簡章」。
"""
import re
from collections import defaultdict
from datetime import date

FALLBACK = "依各校最新公告簡章"
_CHECKED = re.compile(r"(\d{4}-\d{2}-\d{2})\s*核對")


def _checked(program):
    if program.checked_at:
        return program.checked_at
    match = _CHECKED.search(program.source_note or "")
    if match:
        try:
            return date.fromisoformat(match.group(1))
        except ValueError:
            return None
    return None


# 功能 S-45、S-48｜共用程式
def year_notice(programs):
    """programs：目前這個分頁的校系。回傳要顯示的一句話；不同學年度分開寫。"""
    groups = defaultdict(list)
    for program in programs:
        if program.admission_year:
            groups[program.admission_year].append(program)
    if not groups:
        return f"校系資料{FALLBACK}整理；新學年度簡章公告後會更新。"
    parts = []
    for year in sorted(groups, reverse=True):
        dates = [d for d in map(_checked, groups[year]) if d]
        when = f"（查詢日期 {max(dates).isoformat()}）" if dates else ""
        parts.append(f"{year} 學年度{when}")
    return f"目前清單依官方簡章整理：{'；'.join(parts)}。新學年度簡章公告後會更新。"
