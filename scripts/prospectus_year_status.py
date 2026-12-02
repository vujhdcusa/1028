"""簡章學年度查證結果（2026-12-02 使用者錄影回報：中國科大連到 115 簡章，「怎麼只貼舊的？」）。

把每份簡章「116 學年度是不是已經公告」的查證結果寫進 app/content/prospectus_scoring.json 的
year_status、checked_at、latest_note 欄位，畫面（partials/official_scoring.html）讀 latest_note 顯示。
另外補兩種 build_prospectus_scoring.py 做不到的出處：
  - 簡章放在 Google 雲端硬碟、只能從學校公告頁連過去的（中國科大進修部單招、世新暑轉）：
    截圖用瀏覽器開官方公告頁連到的簡章、裁下配分表那一塊；link_url 連學校公告頁。
  - 北商附件下載網址每次不同：link_url 連學校公告頁。

year_status：
  latest        已是 116 學年度簡章
  current       116 學年度尚未公告；115 學年度寒假轉學考是目前最新一期
  not_announced 116 學年度尚未公告，顯示 115 學年度簡章供參考
  not_offered   116 學年度簡章已公告，但沒有招這個校系（同類別）；115 只供參考
  superseded    同一志願代碼已有 116 學年度版本（學生清單只列新版；舊目標才會看到）

用法：python scripts/prospectus_year_status.py   （改完查證表重跑即可；重跑結果相同）
「去年何時公告」只寫查得到的根據（公告日期、簡章內寫的日期或 PDF 檔案建立日期），不猜。
"""

import json
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "app" / "content" / "prospectus_scoring.json"
CHECKED_AT = "2026-12-02"
GENERAL_116 = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"

# 每份 115 簡章：(管道說明, 116 查證結果, 115 何時公告的根據)
NOT_ANNOUNCED = {
    # ---- 二技進修部
    "https://visit.csu.edu.tw/var/file/72/1072/img/349/266273927.pdf":
        ("正修科大進修部二技", "正修招生網只列 115 學年度進修部二技（已結束）", "115 簡章檔案日期 2026-01-29，報名 2026-03-02 起"),
    "https://recruit.ksu.edu.tw/sites/all/files/recruit.ksu.edu.tw/recruit-info/205/1f5397c2319f72d906e3e69d8b8d5bfd-205.pdf":
        ("崑山科大進修部二技", "崑山招生網「116學年度二技進修部招生」頁面已建立，但還沒有放簡章", "115 簡章經 2026-03-03 招生委員會通過"),
    "https://acade.must.edu.tw/files/115%E4%BA%8C%E6%8A%80%E7%B0%A1%E7%AB%A0_%E6%9C%80%E7%B5%82%E7%89%88_20260203083149_20260310210933.pdf":
        ("明新科大進修部二技", "明新教務處網站拒絕連線（403），搜尋也找不到 116 學年度版本", "115 簡章檔案日期 2026-02-02"),
    "https://recruit.cute.edu.tw/115_hsh_two-years-technical_application-guide/":
        ("中國科大新竹校區進修部二技單招", "中國科大招生網二技類別只有 115 學年度公告", "115 簡章於 2026-01-27 公告"),
    "https://recruit.cute.edu.tw/115_tpe_two-years-technical_application-guide/":
        ("中國科大臺北校區進修部二技單招", "中國科大招生網二技類別只有 115 學年度公告", "115 簡章於 2026-01-27 公告"),
    "https://rec.just.edu.tw/var/file/16/1016/attach/43/pta_91001_1682808_93612.pdf":
        ("景文科大進修部二技", "景文招生網的學年度分類只到 115", "115 簡章檔案日期 2025-11-27"),
    "https://nd.nutc.edu.tw/var/file/37/1037/img/457115568.pdf":
        ("臺中科大進修部二技", "中科大進修部最新消息沒有 116 學年度二技招生", "115 簡章檔案日期 2026-03-06"),
    "https://tipfile.takming.edu.tw/PostFolder/F11420060.pdf":
        ("德明財經科大進修部二技單招", "德明招生網進修部二技單招頁只有 115 學年度簡章", "115 簡章檔案日期 2026-02-04"),
    # ---- 二技日間部申請入學
    "https://examweb.yuntech.edu.tw/Exams/Docs/Exam_2/115/GenlReg.pdf":
        ("雲林科大二技申請入學", "雲科招生網二年制申請入學頁仍是 115 學年度", "115 簡章 2026-03-26 開放下載"),
    "https://admission.nutc.edu.tw/var/file/16/1016/img/3593/877266039.pdf":
        ("臺中科大二技申請入學", "中科大招生網二技申請入學簡章列表最新是 115 學年度", "115 簡章檔案日期 2026-03-27"),
    "https://admis.ntub.edu.tw/p/406-1028-116119,r84.php":
        ("臺北商業大學二技申請入學", "北商招生網最新是「115學年度二技申請入學招生簡章公告」", "115 簡章檔案日期 2026-02-24"),
    "https://exam.chihlee.edu.tw/var/file/13/1013/img/3/562962373.pdf":
        ("致理科大日二技申請入學", "致理招生網日二技申請入學頁仍是 115 學年度", "115 簡章檔案日期 2026-04-10"),
    # ---- 暑假轉學考（插大）
    "https://www.aca.ntu.edu.tw/WebUPD/aca/LocalAdmissionClass/115%E8%BD%89%E5%AD%B8%E8%80%83%E7%B0%A1%E7%AB%A0.pdf":
        ("臺灣大學轉學考", "臺大 116 學年度轉學考簡章網址查無檔案（404）", "115 簡章檔案日期 2026-02-25"),
    "https://exam-tcustrans.nsysu.edu.tw/static/file/66/1066/img/671805059.pdf":
        ("中區大學轉學生聯招", "中區轉學考網站只有 115 學年度簡章", "115 簡章檔案日期 2026-04-02"),
    "https://exam.nycu.edu.tw/UST/115/115%E5%AD%B8%E5%B9%B4%E5%BA%A6%E5%8F%B0%E8%81%AF%E5%A4%A7%E8%BD%89%E5%AD%B8%E8%80%83%E7%B0%A1%E7%AB%A0.pdf":
        ("台聯大轉學考", "台聯大轉學考網站還沒有 116 學年度目錄（404）", "115 簡章檔案日期 2026-04-13"),
    "https://www.scu.edu.tw/entrance/anounce/115/G/01-summer/book/115-G-book.pdf":
        ("東吳大學暑假轉學考", "東吳招生網只有 115 學年度暑轉、寒轉；116 暑轉簡章網址查無檔案（404）", "115 簡章檔案日期 2026-04-22"),
    "https://admniu.niu.edu.tw/var/file/54/1054/img/524/523644966.pdf":
        ("宜蘭大學暑假轉學考", "宜大招生網最新是 115 學年度寒假轉學招生", "115 暑轉簡章檔案日期 2026-04-22"),
    "https://recruit.usc.edu.tw/wp-content/uploads/filebase/day/college/transfer/115/115%E6%9A%91%E8%BD%89%28%E5%AE%9A%E6%A1%88%29.pdf?_t=1781236538":
        ("實踐大學暑假轉學考", "實踐招生網最新是 115 學年度第 2 學期寒假轉學", "115 暑轉簡章檔案日期 2026-06-12"),
    "https://oaa.web.shu.edu.tw/%E5%AD%B8%E5%A3%AB%E7%8F%AD%E6%9A%91%E5%81%87%E8%BD%89%E5%AD%B8%E7%94%9F":
        ("世新大學暑假轉學考", "世新教務處學士班暑假轉學生頁仍是 115 學年度", "115 暑轉 2026-04-20 開始報名"),
    "https://www.biol.ntnu.edu.tw/wp-content/uploads/2026/04/115%E5%AD%B8%E5%B9%B4%E5%BA%A6%E4%BA%8C%E5%B9%B4%E7%B4%9A%E5%AD%B8%E5%A3%AB%E7%8F%AD%E8%BD%89%E5%AD%B8%E7%94%9F%E6%8B%9B%E7%94%9F%E7%B0%A1%E7%AB%A0%E6%9A%A8%E9%99%84%E4%BB%B6-0414%E5%85%AC%E5%91%8A.pdf":
        ("臺灣師範大學轉學考", "搜尋與師大招生網都沒有 116 學年度轉學考", "115 簡章於 2026-04-14 公告"),
}
# 115 學年度寒假轉學考：就是目前最新一期（2026 年 10～11 月公告）
CURRENT_WINTER = {
    "https://www.yzu.edu.tw/admissions/files/%E5%AF%92%E5%81%87%E8%BD%89%E5%AD%B8/115/115%E5%AF%92%E5%81%87%E8%BD%89%E5%AD%B8%E8%80%83%E7%B0%A1%E7%AB%A01109%E6%AD%A3%E5%BC%8F.pdf":
        ("元智大學寒假轉學考", "簡章檔案日期 2026-11-09"),
    "https://admniu.niu.edu.tw/var/file/54/1054/img/524/280569176.pdf": ("宜蘭大學寒假轉學考", "簡章檔案日期 2026-10-30"),
    "https://cyutis.cyut.edu.tw/WtrsexamTran/Home/General": ("朝陽科大寒假轉學考", "簡章檔案日期 2026-10-28"),
    "https://adms.tku.edu.tw/File/Userfiles/0000000095/files/115%E5%AD%B8%E5%B9%B4%E5%BA%A6%E6%97%A5%E9%96%93%E5%AD%B8%E5%A3%AB%E7%8F%AD%E5%AF%92%E5%81%87%E8%BD%89%E5%AD%B8%E7%94%9F%E6%8B%9B%E7%94%9F%E7%B0%A1%E7%AB%A0%28%E5%85%AC%E5%91%8A%29%282%29.pdf":
        ("淡江大學寒假轉學考", "簡章檔案日期 2026-11-17"),
    "https://www.ncyu.edu.tw/admission/ServerFile/Get/78a31433-ed34-4691-b5f9-00d9cce848af?nodeId=34564&sId=247213":
        ("嘉義大學寒假轉學考", "簡章檔案日期 2026-11-02"),
    "https://exam.ndhu.edu.tw/var/file/104/1104/attach/49/pta_158283_6405782_70321.pdf": ("東華大學寒假轉學考", "簡章檔案日期 2026-11-09"),
    "https://exam2.thu.edu.tw/EXAM/download.jsp?DOC=31&filename=115_regulations.pdf&title=%E5%AF%92%E5%81%87%E8%BD%89%E5%AD%B8%E8%80%83%E7%B0%A1%E7%AB%A0":
        ("東海大學寒假轉學考", "簡章檔案日期 2026-10-27"),
    "https://exam-acad.nsysu.edu.tw/exam_netlist/pdf_file/aca_transfer_c/TXpjM01qRXhOV1ZzWlY5aWNtbGxabDloWTJGZmRISmhibk5tWlhKZll6SXdNall4TVRFeA%3D%3D.pdf":
        ("中山大學寒假轉學考", "簡章檔案日期 2026-11-11"),
    "https://admission.nutc.edu.tw/var/file/16/1016/img/3678/760562200.pdf":
        ("臺中科大寒假轉學（進修部）", "簡章檔案日期 2026-11-11，網路報名 2026-12-02 起"),
}
# 其他已換成 116 學年度的簡章
LATEST_OTHER = {
    "https://regst.hdut.edu.tw/ezfiles/9/1009/img/340/119968504.pdf":
        "已核對為 116 學年度宏國德霖科大二技進修部單獨招生簡章（簡章檔案日期 2026-11-26，配分與 115 相同）。",
}
# 115 技優甄審簡章（116 已於 2026-11-17 公告，見 GENERAL_116）
GENERAL_115 = {
    "https://www.jctv.ntut.edu.tw/downloads/115/enter/115enter_general.pdf",
    "https://admission.nutc.edu.tw/var/file/16/1016/img/3572/397031185.pdf",
    "https://enrollstudents.nfu.edu.tw/download/20251121001/25845",
}
# 116 技優甄審簡章沒有同校同系同類別（2026-12-02 用 116enter_general.pdf 全文搜尋系名核對）
NOT_OFFERED_116 = {"203001", "207014", "207015", "207018", "299004", "299015", "299020"}
RENAMED_116 = {"299024": "299022"}  # 台北海洋科大電競數位遊戲與動畫設計系 → 116 改列新媒體與遊戲設計應用系

# 簡章只放在 Google 雲端硬碟（學校公告頁連過去）：截圖由瀏覽器開簡章裁下（2026-12-02）
_CUST_NOTE = "簡章寫「書面資料審查成績 滿分為 200 分」，總成績＝書面資料審查成績，等於系統的書面資料審查 100%"
_SHU_NOTE = "簡章寫書面審查一（自傳及讀書計畫）占 50 分、書面審查二（歷年成績單及其他資料）占 50 分，合計 100"
MANUAL_SOURCES = {
    "NIGHT-CUST-HSH-CSIE|115": {"page": 11, "printed_page": "第7頁", "confidence": "medium", "weights_match": True,
                                "note": _CUST_NOTE + "（簡章 PDF 第 11～12 頁，第 12 頁是成績計算說明）"},
    "NIGHT-CUST-TPE-IM|115": {"page": 11, "printed_page": "", "confidence": "medium", "weights_match": True,
                              "note": _CUST_NOTE + "（簡章 PDF 第 11 頁）"},
    "TRF-SHU-IM-2|115": {"page": 9, "printed_page": "第4頁", "confidence": "high", "weights_match": True, "note": _SHU_NOTE},
    "TRF-SHU-AI-2|115": {"page": 9, "printed_page": "第4頁", "confidence": "high", "weights_match": True,
                         "note": _SHU_NOTE + "；簡章表列名額 2 名，系統寫 4 名是 115/07/07 公告的實際名額"},
    "TRF-SHU-DMD-2|115": {"page": 9, "printed_page": "第4頁", "confidence": "high", "weights_match": True, "note": _SHU_NOTE},
    "TRF-SHU-IM-3|115": {"page": 12, "printed_page": "第7頁", "confidence": "high", "weights_match": True, "note": _SHU_NOTE},
}
LINK_TO_PAGE = {  # 來源連結改連學校公告頁（簡章在雲端硬碟或附件網址會變）
    "recruit.cute.edu.tw", "oaa.web.shu.edu.tw", "admis.ntub.edu.tw",
}
# 東吳 115 暑轉：配分寫法和系統不同，說明取代自動產生的「找不到配分」提示
SCU_NOTE = "簡章寫「資料審查×1」，是唯一一項，等於系統的資料審查 100%（簡章印第 21 頁）"


def status_for(key, entry, data):
    code, year = key.split("|")
    url = entry.get("pdf_url") or ""
    if year == "116":
        if url == GENERAL_116:
            return "latest", "已核對為 116 學年度二技技優保送及甄審入學招生簡章（2026-11 公告）。"
        if url in LATEST_OTHER:
            return "latest", LATEST_OTHER[url]
        return "latest", "已核對為 116 學年度簡章。"
    if url in GENERAL_115:
        if code in RENAMED_116:
            return "superseded", (f"116 學年度技優甄審簡章已公告（2026-11），這個校系改列志願代碼 {RENAMED_116[code]}；"
                                  "以下是 115 學年度簡章，只供參考。")
        if f"{code}|116" in data and code not in NOT_OFFERED_116:
            return "superseded", "這是 115 學年度舊版；116 學年度簡章已公告（2026-11），請改看 116 學年度版本。"
        return "not_offered", ("116 學年度技優甄審簡章已公告（2026-11），但沒有招這個校系（同類別）；"
                               "以下是 115 學年度簡章，只供參考。")
    if url in CURRENT_WINTER:
        label, when = CURRENT_WINTER[url]
        return "current", (f"116 學年度簡章尚未公告。目前顯示的是最新一期：{label} 115 學年度簡章（{when}）。")
    if url in NOT_ANNOUNCED:
        label, found, when = NOT_ANNOUNCED[url]
        return "not_announced", (f"116 學年度簡章尚未公告（{CHECKED_AT} 查證：{found}；參考：{when}），"
                                 "目前顯示 115 學年度簡章供參考，不是今年的。")
    raise KeyError(f"{key} 的簡章網址沒有查證結果：{url}")


def apply(data):
    for key, entry in data.items():
        if key.startswith("_"):
            continue
        if key in MANUAL_SOURCES:
            code, year = key.split("|")
            entry.update(MANUAL_SOURCES[key])
            entry["image"] = f"img/prospectus/{code}_{year}.webp"
        if key.startswith("TRF-SCU-") and key != "TRF-SCU-IM-2|115":
            entry["note"] = SCU_NOTE
            entry["weights_match"] = True
            entry["confidence"] = "medium"
        status, note = status_for(key, entry, data)
        entry["year_status"] = status
        entry["checked_at"] = CHECKED_AT
        entry["latest_note"] = note
        host = (entry.get("pdf_url") or "").split("/")[2] if "//" in (entry.get("pdf_url") or "") else ""
        if host in LINK_TO_PAGE:
            entry["link_url"] = entry["pdf_url"]
    return data


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"), object_pairs_hook=OrderedDict)
    apply(data)
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    counts = {}
    for key, entry in data.items():
        if not key.startswith("_"):
            counts[entry["year_status"]] = counts.get(entry["year_status"], 0) + 1
    print(counts)


if __name__ == "__main__":
    main()
