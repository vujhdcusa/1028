"""從備有官方出處的來源資料重產國立二技及日間申請種子。"""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "admission_seed_sources.json"
CONTENT = ROOT / "app" / "content"
COLUMNS = (
    "志願代碼", "學年度", "學校", "科系", "招生類別", "原始項目名稱",
    "加權百分比", "對應資料類別", "對應狀態", "資料來源",
    "要求說明", "來源網址", "重點提醒",
)


def build(groups):
    catalog = json.loads(SOURCE.read_text(encoding="utf-8"))
    seen = set()
    outputs = {}
    for group, programs in catalog.items():
        rows = []
        for program in programs:
            code, year, school, dept, category, note, url, highlights = program["program"]
            key = (code, year)
            if key in seen or not code or len(code) > 20:
                raise ValueError(f"志願代碼重複或格式錯誤：{key}")
            seen.add(key)
            items = program["items"]
            if not items or any(type(item[1]) is not int or not 0 <= item[1] <= 100 for item in items):
                raise ValueError(f"加權需為整數百分比：{key}")
            if sum(item[1] for item in items) != 100:
                raise ValueError(f"加權合計須為 100：{key}")
            if not url.startswith("https://") or not note:
                raise ValueError(f"缺少官方出處：{key}")
            for name, weight, categories, status, requirement in items:
                source = f"{note}｜{url}" if group == "dayapply_115" else note
                rows.append([code, year, school, dept, category, name, weight, categories,
                             status, source, requirement, url, highlights])
        outputs[group] = rows

    for group in groups:
        columns = COLUMNS[:10] if group == "dayapply_115" else COLUMNS
        path = CONTENT / f"admission_demo_{group}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            writer.writerows(row[:len(columns)] for row in outputs[group])
        print(f"{path.name}：{len(catalog[group])} 個志願、{len(outputs[group])} 列")


if __name__ == "__main__":
    build(("national_116", "dayapply_115"))
