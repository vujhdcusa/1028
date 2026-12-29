"""從 116 學年度二技技優保送及甄審入學招生簡章的分則（每個校系一格），把規則補進招生資料檔（2026-11-30）。

來源：https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf（分則在 PDF 第 61～99 頁，頁碼用簡章印的頁碼）。
做的事：
1. 「要求說明」：評分說明裡「項目（xx%）：說明」的說明文字，只補資料檔裡還是空白的項目，不覆蓋人工填過的。
2. 「重點提醒」：字數限制、必繳／選繳、指定表單、重要備註，每條附「（第N頁）」，只填還是空白的校系。
3. 完整抽取結果存成 app/content/admission_prospectus_116_rules.json，給人工核對（每筆有頁碼與原文）。
只抄簡章原文，不改寫、不補猜；抽不到的就留空。

用法：python scripts/import_116_prospectus_rules.py 簡章.pdf [--dry-run]
"""
import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_FILES = [ROOT / "app" / "content" / "admission_demo_national_116.csv",
             ROOT / "app" / "content" / "admission_demo_private_116.csv"]
RULES_JSON = ROOT / "app" / "content" / "admission_prospectus_116_rules.json"
SOURCE_URL = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"

FOOTER = re.compile(r"116\s*學年度二技技優保送及甄審入學招生簡章\s*(\d+)")
NOTE_HEAD = re.compile(r"備\s*註")
NUMBERED = re.compile(r"^\s*(\d+)\s*[\.．、]\s*")
PERCENT_ITEM = re.compile(r"^\s*(?:\d+\s*[\.．、]\s*)?(?P<name>[^（(：:]{1,30}?)\s*[（(]\s*(?P<pct>\d+)\s*[%％]\s*[）)]\s*[：:]?\s*(?P<desc>.*)$")
# 沒有括號的寫法：「在校歷年成績單40%」「2.自傳20%。」
PERCENT_BARE = re.compile(r"^\s*(?:\d+\s*[\.．、]\s*)?(?P<name>[^\d%％：:（(]{1,30}?)\s*(?P<pct>\d+)\s*[%％]\s*[。.]?\s*$")
RULE_MARK = ("※", "*", "＊")
WORD_LIMIT = re.compile(r"\d{3,4}\s*(?:個)?字")
FORM_HINT = re.compile(r"表\s*[AB一二]|指定格式|格式下載|請至.{0,20}下載")
KEEP_NOTE = re.compile(r"須|需|限|請|不再|不予|退還|歸還|註明|門檻|資格|字|頁|格式|證明|加分|面試|繳交|報考|正本|影本|採計|排名|名次")
SPACES = re.compile(r"\s+")


def norm(text):
    return re.sub(r"[\s（）()「」、，,。.:：]", "", text or "")


def clean(text):
    return SPACES.sub(" ", text).strip(" 　")


def join_wrapped(lines):
    """PDF 會把一句話斷成好幾行：不是編號開頭、也不是「必繳／選繳」的行，接到上一行。"""
    out = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        starts_new = bool(NUMBERED.match(line)) or line.startswith(("必繳", "選繳", "※", "*", "◎", "＊", "書面資料評分", "檢閱"))
        if out and not starts_new and not PERCENT_ITEM.match(line) and not PERCENT_BARE.match(line):
            out[-1] = out[-1] + line
        else:
            out.append(line)
    return [clean(x) for x in out]


def parse_blocks(pdf_path):
    import pypdfium2 as pdfium
    document = pdfium.PdfDocument(str(pdf_path))
    blocks = []
    for index in range(len(document)):
        text = document[index].get_textpage().get_text_bounded()
        footer = FOOTER.search(text)
        printed = footer.group(1) if footer else str(index + 1)
        text = FOOTER.sub("", text)
        for chunk in text.split("校系(組)、學程資料")[1:]:
            code = re.search(r"志願代碼\s+(\d{6})", chunk)
            if not code:
                continue
            head = chunk.splitlines()
            school = clean(head[1]) if len(head) > 1 else ""
            dept = clean(head[2].split("指定項目")[0]) if len(head) > 2 else ""
            body = chunk.split("繳交資料", 1)[1] if "繳交資料" in chunk else ""
            body = body.split("\n", 1)[1] if "\n" in body else ""
            note_match = NOTE_HEAD.search(body)
            main, notes = (body[:note_match.start()], body[note_match.end():]) if note_match else (body, "")
            blocks.append({"code": code.group(1), "page": printed, "pdf_page": index + 1, "school": school, "department": dept,
                           "main": join_wrapped(main.splitlines()), "notes": join_wrapped(notes.splitlines())})
    return blocks


def analyse(block):
    page = f"第{block['page']}頁"
    scoring, submission, must, optional, rules, mode = [], [], [], [], [], None
    for line in block["main"]:
        if line.startswith(RULE_MARK):  # 「*送審資料請依序排列」「※未附成績單一律以60分計」：規定，不是繳交項目
            rules.append(line.lstrip("※*＊ "))
            mode = None
            continue
        bare = PERCENT_BARE.match(line)
        if bare:
            scoring.append({"name": clean(bare.group("name")), "percent": int(bare.group("pct")), "desc": ""})
            mode = None
            continue
        if line.startswith("必繳"):
            mode = "must"
            rest = line.split("：", 1)[1] if "：" in line else ""
            if rest:
                must.append(rest)
            continue
        if line.startswith("選繳"):
            mode = "optional"
            rest = line.split("：", 1)[1] if "：" in line else ""
            if rest:
                optional.append(rest)
            continue
        item = PERCENT_ITEM.match(line)
        if item and len(item.group("name")) <= 30:
            scoring.append({"name": clean(item.group("name")), "percent": int(item.group("pct")), "desc": clean(item.group("desc")).rstrip("。")})
            mode = None
            continue
        if line.startswith(("書面資料評分", "檢閱")):
            mode = None
            continue
        submission.append(line)
        if mode == "must":
            must.append(line)
        elif mode == "optional":
            optional.append(line)
    highlights = []
    for line in submission:
        if WORD_LIMIT.search(line):
            highlights.append(f"字數：{NUMBERED.sub('', line)}")
    if must:
        highlights.append("必繳：" + "；".join(NUMBERED.sub("", x).rstrip("。") for x in must))
    if optional:
        highlights.append("選繳：" + "；".join(NUMBERED.sub("", x).rstrip("。") for x in optional))
    if not must and not optional and submission:
        # 沒有分必繳／選繳的校系：整段「繳交資料」就是要準備的東西（很多校系評分說明只寫項目名稱和比重）
        listing = "；".join(NUMBERED.sub("", x).rstrip("。") for x in submission)
        highlights.append("繳交資料：" + (listing if len(listing) <= 220 else listing[:218] + "…"))
    highlights.extend(rules)
    for line in submission:
        if FORM_HINT.search(line):
            highlights.append(f"指定表單：{NUMBERED.sub('', line)}")
    for line in block["notes"]:
        text = NUMBERED.sub("", line).lstrip("◎※*＊ ")
        if text and KEEP_NOTE.search(text) and len(text) <= 160:
            highlights.append(text)
    seen, unique = set(), []
    for text in highlights:
        key = norm(text)
        if key and key not in seen:
            seen.add(key)
            unique.append(f"{text.rstrip('。')}（{page}）")
    return {**block, "submission": submission, "scoring": scoring, "must": must, "optional": optional,
            "rules": rules, "highlights": unique[:8]}


def match_item(name, scoring):
    target = norm(name)
    for entry in scoring:
        if norm(entry["name"]) == target:
            return entry
    for entry in scoring:
        a, b = norm(entry["name"]), target
        if a and b and (a in b or b in a):
            return entry
    return None


def update_csv(path, rules, dry_run):
    raw = path.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    fields = list(rows[0].keys())
    filled_req = filled_note = 0
    first_row = {}
    for row in rows:
        if SOURCE_URL not in (row.get("來源網址") or ""):
            continue
        rule = rules.get(row["志願代碼"])
        if not rule:
            continue
        first_row.setdefault(row["志願代碼"], row)
        if not (row.get("要求說明") or "").strip():
            entry = match_item(row["原始項目名稱"], rule["scoring"])
            if entry and entry["desc"]:
                row["要求說明"] = entry["desc"]
                filled_req += 1
    for code, row in first_row.items():
        # 代碼每年重編：只看同一學年度，不然去年同代碼的別系填過，今年就會被跳過（12-17 北商會計資訊 207014）
        group = [r for r in rows if (r["志願代碼"], r["學年度"]) == (code, row["學年度"])]
        if not any((r.get("重點提醒") or "").strip() for r in group) and rules[code]["highlights"]:
            row["重點提醒"] = "｜".join(rules[code]["highlights"])
            filled_note += 1
    if not dry_run:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator=newline)
        writer.writeheader()
        writer.writerows(rows)
        path.write_bytes(("﻿" + buffer.getvalue()).encode("utf-8"))
    return filled_req, filled_note


def main():
    parser = argparse.ArgumentParser(description="把 116 簡章分則規則補進招生資料檔")
    parser.add_argument("pdf")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    rules = {block["code"]: analyse(block) for block in parse_blocks(args.pdf)}
    if not args.dry_run:
        payload = {"source": SOURCE_URL, "note": "由 scripts/import_116_prospectus_rules.py 從簡章分則抽出，頁碼為簡章印的頁碼；只抄原文，給人工核對用。",
                   "programs": {code: {k: v for k, v in rule.items() if k not in ("main",)} for code, rule in sorted(rules.items())}}
        RULES_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    total_req = total_note = 0
    for path in CSV_FILES:
        req, note = update_csv(path, rules, args.dry_run)
        total_req += req
        total_note += note
    action = "會補" if args.dry_run else "已補"
    print(f"簡章分則校系 {len(rules)} 個；{action}「要求說明」{total_req} 項、「重點提醒」{total_note} 個校系。")


if __name__ == "__main__":
    sys.exit(main())
