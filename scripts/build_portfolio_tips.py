"""從聯招會二技技優甄審簡章（已轉成文字）整理各校系的備審白話建議（2026-11-20）。

用法：
    python scripts/build_portfolio_tips.py <簡章文字檔> <學年度> [輸出 JSON]

文字檔是用 pypdfium2 逐頁轉出的純文字，每頁開頭有「===== 第 N 頁 =====」。
只整理簡章寫明的內容：要交什麼、配分、同分比序、格式規定（字數、表格、簽名、排列順序）與備註；
每條都附簡章印刷頁碼。產出 app/content/portfolio_tips_<學年度>_skill.json，由 app/content/portfolio_tips.py 讀取。

換新學年度：先更新招生資料檔（admission_demo_*_<學年度>.csv），在下面 SOURCES 加一列，再跑一次。
「要交什麼」「配分」用招生資料檔裡核對過的內容；資料檔沒有那一年時才從簡章文字直接讀。
"""
import csv
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {  # 學年度: (簡章名稱, 網址, 核對日期)
    115: ("115 學年度科技校院二年制技優保送及甄審入學招生簡章（聯招會）",
          "https://www.jctv.ntut.edu.tw/downloads/115/enter/115enter_general.pdf", "2026-12-17"),
    116: ("116 學年度科技校院二年制技優保送及甄審入學招生簡章（聯招會）",
          "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf", "2026-12-17"),
}

# 規定用語 → 白話（只換詞，不改意思）
PLAIN = [
    ("電腦繕打", "電腦打字"), ("繕打", "打字"), ("親簽", "親筆簽名"), ("送審資料", "備審資料"),
    ("缺項以零分計", "少交的項目以零分計算"), ("依序排列", "照順序排好"), ("檢附", "附上"),
    ("影本", "影印本"), ("須", "要"), ("俾利", "方便"), ("惟", "但"), ("逾期", "超過期限"),
]
FORMAT_WORDS = re.compile(r"字以內|字為限|字數|頁以內|頁為限|張以內|表[A-ZＡ-Ｚ一二三]|下載|格式|封面|目錄|親簽|簽名|繕打|手寫|A4|裝訂|依序|順序|註明|負責")
SKIP_NOTES = re.compile(r"歸還|退還|留存|留底|備份|畢業門檻")
NOT_A_DOCUMENT = re.compile(r"^僅|^請以|^[一二三四]\.|^選繳資料$|總頁數|評分|^書面審查資料$")      # 夾在繳交資料裡、但不是要交的東西


def plain(text):
    text = re.sub(r"\s+", "", text)
    for old, new in PLAIN:
        text = text.replace(old, new)
    return text.strip("。；;") + "。"


sys.path.insert(0, str(ROOT))
from app.content.portfolio_tips import key_of, norm_school  # noqa: E402  (和網頁對應用同一套寫法)
from app.services import prospectus_toc  # noqa: E402  (「繳交資料」的切法和備審目錄同一套)


def numbered(lines):
    """把換行斷掉的編號項目接回去：1.… 2.… *…"""
    items = []
    for line in lines:
        if re.match(r"^(\d+[.．、]|\*|※)", line) or not items:
            items.append(line)
        else:
            items[-1] += line
    return [re.sub(r"^(\d+[.．、]|\*|※)\s*", "", item).strip() for item in items if item.strip()]


def parse(text):
    pages = re.split(r"\n===== 第 (\d+) 頁 =====\n", text)
    blocks = []
    for k in range(1, len(pages), 2):
        body = pages[k + 1]
        match = re.search(r"招生簡章\s*(\d+)\s*$", body.strip()) or re.search(r"^\s*(\d+)\s*\d{3}\s*學年度", body.strip())
        printed = match.group(1) if match else None
        for part in body.split("校系(組)、學程資料")[1:]:
            lines = [line.strip() for line in part.splitlines() if line.strip()]
            idx = next((j for j, line in enumerate(lines) if re.search(r"指定項目\s*占總成", line)), None)
            if idx is None:
                continue
            dept = re.sub(r"\s*指定項目.*$", "", lines[idx]).strip("　 ")
            school = lines[idx - 1]
            head_end = next((j for j, line in enumerate(lines) if line.startswith("繳交資料")), len(lines))
            head = lines[idx + 1:head_end]
            category = re.search(r"招生類別\s*(\S+)", "\n".join(head))
            written = re.search(r"(?:書面|備審)(?:資料審查|審查資料|審查)\s*(\d+)%", "\n".join(head))
            order = []
            for line in head:
                found = re.search(r"\s(\d)\s+([^\s-][^\s]*)$", line)
                if found and found.group(2) not in ("--",):
                    order.append(found.group(2))
            rest = lines[head_end + 1:]
            note_at = next((j for j, line in enumerate(rest) if re.match(r"^備\s*註", line)), len(rest))
            score_at = next((j for j, line in enumerate(rest[:note_at]) if "評分" in line), note_at)
            submit = numbered(rest[:score_at])
            score_lines = rest[score_at + 1:note_at]
            # 有些校系把評分標準寫成一行：「…評分標準:歷年成績單30%、自傳及其他佐審資料70%。」
            inline = "".join(rest[score_at:note_at])
            inline_weights = re.findall(r"([^:：、，,。\d]{2,20}?)\s*(\d{1,3})\s*%", inline.split("評分標準", 1)[-1]) if "評分標準" in inline else []
            first = [re.sub(r"^備\s*註\s*", "", line) for line in rest[note_at:note_at + 1]]      # 「備註 1.…」第一條寫在同一行
            notes = numbered([line for line in first + rest[note_at + 1:]
                              if line and "招生簡章" not in line and not line.startswith("附錄")])
            blocks.append({
                "school": school, "dept": dept, "category": category.group(1) if category else "",
                "page": printed, "pdf_page": int(pages[k]), "written_percent": int(written.group(1)) if written else None,
                "order": order, "submit": submit, "score": numbered(score_lines), "notes": notes,
                "inline_weights": inline_weights,
            })
    return blocks


def document_name(part):
    """「3.其他佐審資料為個人專科期間社團參與…」→「其他佐審資料」；要核章的保留「經學校核章之」。"""
    part = re.sub(r"^(?:必繳|選繳)(?:資料)?[：:]\s*", "", part.strip())
    name = re.sub(r"【.*|\d+分.*", "", prospectus_toc._short(part)).strip("「」 ")
    name = re.sub(r"^(其他[^為]{2,8}資料)為.*", r"\1", name)
    return f"經學校核章之{name}" if "經學校核章" in part[:12] else name


def format_rule(item):
    """只留和格式有關的半句：「請依序排放，繳交資料不再歸還」→「請依序排放」；沒有格式規定就回傳空白。"""
    parts = [part for part in re.split(r"(?<=[，。])", item) if not SKIP_NOTES.search(part)]
    text = "".join(parts).strip("，。 ")
    return text if FORMAT_WORDS.search(text) else ""


def checked_programs(year):
    """招生資料檔裡這一年的校系：{對應鍵: {"submit": [要交的東西], "weights": [配分]}}。"""
    from app.services.admission_service import parse_highlights
    found = {}
    for path in sorted((ROOT / "app/content").glob(f"admission_*_{year}.csv")):
        for row in csv.DictReader(path.open(encoding="utf-8-sig")):
            if row["學年度"] != str(year):
                continue
            entry = found.setdefault(key_of(row["學校"], row["科系"], row["招生類別"]), {"submit": [], "weights": [], "words": ""})
            entry["weights"].append(f"{row['原始項目名稱']} {row['加權百分比']}%")
            if row.get("重點提醒") and not entry["submit"]:
                entry.update({**checked_entry([], parse_highlights(row["重點提醒"])), "weights": entry["weights"]})
    return found


def checked_entry(weights, highlights):
    """核對過的配分與重點 → {"submit": [要交的東西], "weights": [配分], "words": 字數規定}。"""
    program = SimpleNamespace(highlights=highlights)
    names = [document_name(part) for part in prospectus_toc._segments(prospectus_toc._submit(program))] if highlights else []
    return {"submit": [name for name in names if name and not NOT_A_DOCUMENT.search(name)], "weights": list(weights),
            "words": next((note["text"] for note in highlights if note["text"].startswith("字數")), "")}


def tips_from(block, checked=None):
    page = f"第{block['page']}頁" if block["page"] else ""
    tips = []
    if block["submit"]:
        names = []
        for item in block["submit"]:
            if item.startswith(("送審", "缺項", "備註", "未附")) or "%" in item or item.strip("。") in block["order"]:
                continue
            name = re.split(r"[，,。（(]", item.replace("「", "").replace("」", ""))[0]
            name = re.split(r"為|：|:", name)[0] if len(name) > 18 else name
            if name:
                names.append(name)
        if checked and checked["submit"]:
            names = list(dict.fromkeys(checked["submit"]))
        if names:
            tips.append({"text": "要交：" + ("；" if checked else "、").join(names) + "。", "page": page})
    weights = []
    for item in block["score"]:
        found = re.match(r"^([^（(：:]+?)\s*[（(]\s*(\d+)\s*%\s*[）)]", item)
        if found:
            weights.append(f"{found.group(1)} {found.group(2)}%")
    if not weights:
        weights = [f"{name.strip()} {pct}%" for name, pct in block.get("inline_weights", [])]
    if not weights:
        # 評分標準散在繳交資料裡：「在校歷年成績單40%」「學習能力（30%）」；加起來約 100 才採用
        found = re.findall(r"([一-鿿A-Za-z、及與]{2,16})\s*[（(：:]?\s*(\d{1,3})\s*%", "".join(block["submit"] + block["score"]))
        if found and 95 <= sum(int(p) for _, p in found) <= 105:
            weights = [f"{name} {pct}%" for name, pct in found]
    if checked and checked["weights"]:
        weights = checked["weights"]
    if weights:
        tips.append({"text": "配分：" + "、".join(weights) + "。先準備占分最高的項目。", "page": page})
    for item in block["submit"] + block["notes"]:
        if format_rule(item):
            tips.append({"text": plain(format_rule(item)), "page": page})
    if checked and checked["words"] and not any("字" in tip["text"] for tip in tips[2:]):
        tips.append({"text": plain(re.sub(r"(?<=[、：。])\d{1,2}\.", "", checked["words"])), "page": page})
    if block["order"]:
        tips.append({"text": "同分時依序比：" + "、".join(block["order"]) + "。", "page": page})
    seen, unique = set(), []
    for tip in tips:
        if tip["text"] not in seen:
            seen.add(tip["text"])
            unique.append(tip)
    return unique


def build(text, programs, source_row):
    """簡章全文 → {對應鍵: 備審提醒}。programs 是核對過的校系內容；source_row 是（簡章名稱, 網址, 核對日期）。"""
    (source, source_url, checked_on), result = source_row, {}
    for block in parse(text):
        percent = block["written_percent"]
        summary = (f"這個管道只看書面資料（占 {percent}%），備審就是全部。" if percent == 100
                   else f"書面資料審查占總成績 {percent}%。" if percent else "請照簡章準備書面資料。")
        key = key_of(block["school"], block["dept"], block["category"])
        result[key] = {
            "school": norm_school(block["school"]), "department": block["dept"], "channel": "技優甄審",
            "source": source, "source_url": source_url, "checked": checked_on,
            "page": f"第{block['page']}頁" if block["page"] else "", "pdf_page": block["pdf_page"],
            "summary": summary, "tips": tips_from(block, programs.get(key)),
        }
    return result


def main():
    text, year = Path(sys.argv[1]).read_text(encoding="utf-8"), int(sys.argv[2])
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / f"app/content/portfolio_tips_{year}_skill.json"
    result = build(text, checked_programs(year), SOURCES[year])
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(result)} 個校系 → {out}")


if __name__ == "__main__":
    main()
