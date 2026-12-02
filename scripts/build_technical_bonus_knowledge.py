r"""從 app/content/technical_bonus_116.json 產生小助手的知識文件 app/content/knowledge/technical-bonus-116.md。

用法：.venv\Scripts\python.exe scripts\build_technical_bonus_knowledge.py
資料檔改了就重跑一次（小助手的知識庫在執行時讀 knowledge/*.md，重新啟動網站就會用新內容）。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "app" / "content" / "technical_bonus_116.json").read_text(encoding="utf-8"))
OUT = ROOT / "app" / "content" / "knowledge" / "technical-bonus-116.md"
PAGE = "/student/technical-bonus"
NOTE = "實際加幾 % 要看你報名的招生類別和證照職類相關程度（簡章第 27～37 頁對照表），以學校審查為準。"


def main():
    src = DATA["source"]
    lines = ["---", "title: 116 二技技優甄審 證照競賽優待加分標準表",
             f"source: {src['title']}（印的第 11～12 頁，PDF 第 19～20 頁）",
             f"url: {src['pdf_url']}#page={src['table_pdf_pages'][0]}",
             f"converted: 由 scripts/build_technical_bonus_knowledge.py 從 technical_bonus_116.json 產生（{src['extracted_on']} 逐格對照 PDF 原文）",
             "---", "", "# 116 二技技優甄審 證照競賽優待加分標準表", "",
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
    lines += ["", "## 整理時發現的疑義", ""] + [f"- {d}" for d in DATA["doubts"]] + [""]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
