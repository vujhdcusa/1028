"""從 116 學年度二技技優保送及甄審入學招生簡章，抄出每個志願的「招生名額」（2026-12-02 使用者決定）。

來源：https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf
簡章分則每個校系一格，格子裡有「志願代碼 201001」和下一列「招生名額 4」，這支程式只抄這兩個數字。
結果寫到 app/content/prospectus_quota.json，格式：
    {"_source": {...}, "201001|116": {"quota": 4, "page": 62}}
鍵和 app/content/prospectus_scoring.json 相同（志願代碼|學年度），page 是 PDF 的第幾頁（從 1 算）。
只抄簡章原文，抄不到的志願不寫進去，畫面就不顯示名額。

用法：python scripts/build_prospectus_quota.py 簡章.pdf [--dry-run]
"""
import argparse
import io
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_JSON = ROOT / "app" / "content" / "prospectus_quota.json"
SCORING_JSON = ROOT / "app" / "content" / "prospectus_scoring.json"
SOURCE_URL = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"
ADMISSION_YEAR = 116

# 「志願代碼 201001 -- -- 2 自傳及讀書計畫」的下一列是「招生名額 4 -- -- 3 歷年成績」
CODE_THEN_QUOTA = re.compile(r"志願代碼\s*(\d{6})[^\n]*\n\s*招生名額\s*(\d+)")


def read_quotas(pdf_path):
    """回傳 {志願代碼: (名額, PDF 頁碼)}；同一個代碼出現兩次且數字不同就停下來，不猜。"""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf_path))
    found = {}
    for index in range(len(document)):
        text = document[index].get_textpage().get_text_bounded().replace("\r\n", "\n").replace("\r", "\n")
        for code, quota in CODE_THEN_QUOTA.findall(text):
            value = (int(quota), index + 1)
            if code in found and found[code][0] != value[0]:
                raise SystemExit(f"志願代碼 {code} 在簡章裡有兩個不同的名額：{found[code]}、{value}")
            found.setdefault(code, value)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", help="116 學年度二技技優保送及甄審入學招生簡章 PDF")
    parser.add_argument("--dry-run", action="store_true", help="只列出結果，不寫檔")
    args = parser.parse_args()
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

    quotas = read_quotas(args.pdf)
    scoring = json.loads(SCORING_JSON.read_text(encoding="utf-8-sig"))
    wanted = sorted(key.split("|")[0] for key in scoring
                    if key.endswith(f"|{ADMISSION_YEAR}") and key.split("|")[0].isdigit())
    missing = [code for code in wanted if code not in quotas]
    page_differs = [code for code in wanted if code in quotas
                    and scoring[f"{code}|{ADMISSION_YEAR}"].get("page") != quotas[code][1]]

    output = {"_source": {"pdf_url": SOURCE_URL, "admission_year": ADMISSION_YEAR,
                          "title": "116 學年度二技技優保送及甄審入學招生簡章", "checked_at": date.today().isoformat()}}
    for code in wanted:
        if code in quotas:
            output[f"{code}|{ADMISSION_YEAR}"] = {"quota": quotas[code][0], "page": quotas[code][1]}

    print(f"簡章裡讀到 {len(quotas)} 個志願的名額；系統有 {len(wanted)} 個 116 志願，對到 {len(wanted) - len(missing)} 個。")
    if missing:
        print("對不到的志願：", "、".join(missing))
    if page_differs:
        print("名額所在頁和配分截圖頁不同的志願：", "、".join(page_differs))
    if args.dry_run:
        return
    OUTPUT_JSON.write_text(json.dumps(output, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"已寫入 {OUTPUT_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
