r"""從 app/content/ 的整理資料產生小助手的知識文件：
- technical_bonus_116.json → knowledge/technical-bonus-116.md（技優甄審優待加分表）
- tcte_2y_116.json → knowledge/tcte-2y-116.md（二技統一入學測驗重點，12-02 加）

用法：.venv\Scripts\python.exe scripts\build_technical_bonus_knowledge.py [加分表的學年度]；沒寫就是 116
資料檔改了就重跑一次（小助手的知識庫在執行時讀 knowledge/*.md，重新啟動網站就會用新內容）。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YEAR = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 116
DATA = json.loads((ROOT / "app" / "content" / f"technical_bonus_{YEAR}.json").read_text(encoding="utf-8"))
OUT = ROOT / "app" / "content" / "knowledge" / f"technical-bonus-{YEAR}.md"
PAGE = "/student/technical-bonus"
NOTE = "實際加幾 % 要看你報名的招生類別和證照職類相關程度（簡章第 27～37 頁對照表），以學校審查為準。"


def main():
    src = DATA["source"]
    lines = ["---", f"title: {YEAR} 二技技優甄審 證照競賽優待加分標準表",
             f"source: {src['title']}（印的第 11～12 頁，PDF 第 19～20 頁）",
             f"url: {src['pdf_url']}#page={src['table_pdf_pages'][0]}",
             f"converted: 由 scripts/build_technical_bonus_knowledge.py 從 technical_bonus_{YEAR}.json 產生（{src['extracted_on']} 逐格對照 PDF 原文）",
             "---", "", f"# {YEAR} 二技技優甄審 證照競賽優待加分標準表", "",
             f"出處：{src['title']} 第 11～12 頁「二技技優甄審入學採計之競賽類別優勝名次及證照等級優待加分標準表」。"
             f"系統裡的完整表格：{PAGE}", ""]
    lines += ["## 優待加分是什麼、加在哪裡（證照加分、競賽加分）", ""]
    for item in DATA["how_it_works"]:
        lines.append(f"- {item['topic']}：「{item['text']}」（簡章第 {item['printed_page']} 頁，{item['section']}）")
    lines += ["", f"- {NOTE}", "- 優待加分不是本系統的準備度。", ""]
    sections = (("## 技術士證（甲級、乙級證照）與專技普考、高考加分", ("certificate", "exam")),
                ("## 技能競賽、科展、國手加分", ("competition",)))
    for heading, kinds in sections:
        lines += [heading, ""]
        for row in DATA["rows"]:
            if row["kind"] in kinds:
                who = "、".join(row["names"])
                org = "、".join(row["organizers"]) or "（原文空白）"
                lines.append(f"- {who}（主辦：{org}）｜{row['rank']}：{row['bonus_text'].replace(chr(10), '；')}（簡章第 {row['printed_page']} 頁）")
        lines += ["", f"- {NOTE}" if kinds[0] == "certificate" else "- 同時有 2 種以上只能選一項加分（備註 2）。", ""]
    lines += ["## 加分表備註 1～9（原文，簡章第 12 頁）", ""]
    lines += [f"{i}. {n}" for i, n in enumerate(DATA["notes"], start=1)]
    contact = DATA["committee_contact"]
    lines += ["", "## 簡章前後不一致（國際展能節、國際科技展覽加分 60% 還是 55%）", ""]
    for item in DATA.get("discrepancies", []):
        a, b = item["a"], item["b"]
        lines += [f"- {item['item']}：第 {a['printed_page']} 頁{a['table']}寫「{a['text']}」（PDF 第 {a['pdf_page']} 頁：{src['pdf_url']}#page={a['pdf_page']}）；"
                  f"第 {b['printed_page']} 頁{b['table']}寫「{b['text']}」（PDF 第 {b['pdf_page']} 頁：{src['pdf_url']}#page={b['pdf_page']}）。",
                  f"  {item['advice']}招生委員會：{contact['phone']}，{contact['fax']}，網址 {contact['website']}（簡章第 {contact['printed_page']} 頁）。"
                  "系統說明：/student/twotech-guide#discrepancies"]
    lines += ["", "## 整理時發現的疑義", ""] + [f"- {d}" for d in DATA["doubts"]] + [""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUT)
    build_tcte()


def _quote_line(data, key):
    q = next(x for x in data["quotes"] if x["key"] == key)
    return f"- {q['topic']}：「{q['text']}」（簡章第 {q['printed_page']} 頁，{q['section']}）"


def build_tcte():
    data = json.loads((ROOT / "app" / "content" / "tcte_2y_116.json").read_text(encoding="utf-8"))
    src = data["source"]
    out = ROOT / "app" / "content" / "knowledge" / "tcte-2y-116.md"
    lines = ["---", "title: 116 二技統一入學測驗（統測）重點",
             f"source: {src['title']}（{src['organizer']}）",
             f"url: {src['pdf_url']}#page=3",
             f"converted: 由 scripts/build_technical_bonus_knowledge.py 從 tcte_2y_116.json 產生（{src['extracted_on']} 逐段對照 PDF 原文）",
             "---", "", "# 116 二技統一入學測驗（統測）重點", "",
             f"出處：{src['title']}。系統裡整理好的重點：/student/tcte-2y", "",
             "## 統測要不要考：是否採用統測成績由各二技學校決定", ""]
    lines += [_quote_line(data, key) for key in ("school_decides", "usage", "common_category")]
    t = data["technical_not_used"]
    lines += [f"- 技優保送及甄審不採計統測：「{t['text']}」（{t['source_title']}第 {t['printed_page']} 頁，{t['section']}）", "",
              "## 統測報名、考試、成績公告日期（重要日期）", ""]
    lines += [f"- {d['item']}：{d['date_text']}（簡章第 {d['printed_page']} 頁重要日期）" for d in data["dates"]]
    lines += [f"- {data['dates_note']}"]
    lines += [_quote_line(data, key) for key in ("online_only", "apply_period", "score_day", "recheck")]
    lines += ["", "## 統測考試類別與科目、考試方式", ""]
    lines += [f"- {c['code']} {c['name']}：{len(c['subjects'])} 科（{'、'.join(c['subjects'])}）（簡章第 1 頁）"
              for c in data["categories"]]
    lines += [_quote_line(data, key) for key in ("one_category", "no_calculator", "multiple_choice")] + [""]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
