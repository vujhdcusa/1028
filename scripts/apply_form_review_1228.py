"""把 2026-12-28 逐本對簡章核對指定表件的結果，套進資料庫（頁碼、下載處、參考格式、退回套錯的、補漏抓的）。

用法：python scripts/apply_form_review_1228.py <資料庫檔> [--apply] [--approve-open]
  不加 --apply 只列出會改什麼，不寫入。--approve-open：另外把「已開放校系」的表件核准，學生就看得到。
每一筆都先比對學校名稱，對不上就跳過；重複執行不會再改一次。核對依據寫在開發日誌 2026-12-28。
"""
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone

REF = "（參考格式，可以自己排版）"
ICARE = "https://icare.cycu.edu.tw/news/read/getFile.jsp?"
UCH = ("https://admissions.uch.edu.tw/uploads/bulletin_file/file/6b23b0888861620a310096dd/"
       "115%E5%AF%92%E8%BD%89%E7%B0%A1%E7%AB%A0.pdf")

# 退回：簡章沒有要求，或那個系不適用
REJECT = {"國立高雄科技大學": [92], "建國科技大學": [280, 281], "德育護理健康學院": [282, 283], "慈濟大學": [108],
          "國立屏東大學": [54, 61, 67, 71]}

# (學校, [編號], {欄位: 新值})；suffix＝表名後面加註，已經加過就不再加
FIXES = [
    ("中信科技大學", [227, 228, 229], {"prospectus_page": 8, "download_url": None, "form_pages": None, "suffix": "（簡章漏印空白表，要向學校索取）"}),
    ("中國科技大學", [230], {"prospectus_page": 9}),
    ("中國科技大學", range(231, 239), {"prospectus_page": 10}),
    ("中國科技大學", [239], {"prospectus_page": 9, "form_pages": "22", "copy_url_from": 230}),
    ("中臺科技大學", range(219, 227), {"is_required": 0, "suffix": REF}),
    ("中臺科技大學", [219, 220], {"prospectus_page": 10}),
    ("中臺科技大學", range(240, 245), {"is_required": 0, "suffix": REF}),
    ("亞東科技大學", [245], {"prospectus_page": 6, "note": "應屆畢業生用第 20 頁那張；第 19、21 頁是填表說明"}),
    ("健行科技大學", range(5, 24), {"is_required": 0, "download_url": UCH, "form_pages": "19", "suffix": REF}),
    ("國立東華大學", [83], {"suffix": "（目前下載到的是 113 學年度版，請到系網換新的）"}),
    ("國立宜蘭大學", [*range(34, 48), 48, 49, 50], {"suffix": REF}),
    ("國立宜蘭大學", range(34, 48), {"prospectus_page": 13}),
    ("國立宜蘭大學", [48], {"prospectus_page": 13}), ("國立宜蘭大學", [49], {"prospectus_page": 14}),
    ("國立宜蘭大學", [50], {"prospectus_page": 12}),
    ("國立屏東大學", [n for n in range(51, 83) if n not in (54, 61, 67, 71)], {"suffix": "（可以用自己做的目錄頁代替）"}),
    ("國立臺北護理健康大學", [249, 252, 255], {"form_pages": "25-26"}),
    ("國立臺北護理健康大學", [248, 251, 254, 256, 257], {"is_required": 0}),
    ("國立臺南藝術大學", [84, 86, 87, 88, 89], {"form_pages": "33-34", "suffix": "（要親手寫，不能用電腦打）"}),
    ("國立臺灣大學", [90, 91], {"suffix": "（空白表在系網）"}),
    ("國立高雄科技大學", [93], {"is_required": 1, "suffix": "（建工校區；空白表在系網）"}),
    ("國立高雄科技大學", [262], {"is_required": 0}),
    ("宏國德霖科技大學", [*range(263, 271), 322], {"label": "學習計畫" + REF}),
    ("建國科技大學", [278, 279], {"kind": "admin", "is_required": 0, "prospectus_page": 6}),
    ("德育護理健康學院", range(98, 103), {"check_label": "書面審查表", "suffix": REF}),
    ("明新科技大學", range(292, 298), {"is_required": 0, "prospectus_page": 11}),
    ("東海大學", [127], {"suffix": "（空白表在學校報名網頁）"}),
    ("正修科技大學", range(298, 314), {"is_required": 0, "filled_by": "recommender"}),
    ("義守大學", range(129, 186, 2), {"label": "書面審查資料-特殊表現項目填寫表", "prospectus_page": 15}),
    ("育達科技大學", range(186, 192), {"form_pages": "18-20", "prospectus_page": 6}),
    ("長庚大學", range(194, 219, 3), {"prospectus_page": 13}),
    ("長庚科技大學", [320], {"prospectus_page": 8}),
    ("中原大學", [1], {"download_url": ICARE + "10668"}), ("中原大學", [3], {"download_url": ICARE + "10669"}),
    ("中原大學", [2, 4], {"download_url": ICARE + "10665", "suffix": "（這是二年級用的；三年級到學校最新消息下載）"}),
]
FINGERPRINT = "5b8e8336d2e559fd"
OFFICIAL = "https://recruit.cute.edu.tw/115_{}_two-years-technical_application-guide/"
COLUMNS = ("prospectus_page", "download_url", "form_pages", "is_required", "kind", "filled_by", "label", "note")


def main(path, apply, approve_open):
    if not Path(path).is_file():
        raise SystemExit(f"找不到資料庫：{path}")
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    rows = {row["id"]: dict(row) for row in db.execute(
        "select f.*, p.program_code, p.school_name, p.department_name, p.status program_status from admission_required_forms f "
        "join admission_rule_versions p on p.id = f.rule_version_id")}
    # 編號是照 2026-12-28 的資料庫寫的。展示站重建過，編號會移動，會改到別的科系：對不上就整支不跑
    numbers = sorted({number for _, group, _ in FIXES for number in group})
    print_ = hashlib.sha256("|".join(f"{n}:{rows[n]['program_code']}" if n in rows else f"{n}:-" for n in numbers).encode()).hexdigest()[:16]
    if print_ != FINGERPRINT:
        raise SystemExit(f"這個資料庫的表件編號和 2026-12-28 核對時不同（{print_}），沒有做任何更改。種子檔已經是更正過的，重建過就不用再跑。")
    done = {"改": 0, "退回": 0, "補": 0, "核准": 0, "跳過": 0}
    for school, numbers, change in FIXES:
        for number in numbers:
            row = rows.get(number)
            if not row or row["school_name"] != school or change.get("check_label", row["label"]) not in row["label"]:
                print("跳過", number, school, row and (row["school_name"], row["label"]))
                done["跳過"] += 1
                continue
            new = {key: change[key] for key in COLUMNS if key in change}
            if "copy_url_from" in change:
                new["download_url"] = rows[change["copy_url_from"]]["download_url"]
            if "suffix" in change and change["suffix"] not in new.get("label", row["label"]):
                new["label"] = new.get("label", row["label"]) + change["suffix"]
            new = {key: value for key, value in new.items() if row[key] != value}
            if new:
                db.execute(f"update admission_required_forms set {', '.join(key + '=?' for key in new)} where id=?", (*new.values(), number))
                row.update(new)
                done["改"] += 1
    for school, numbers in REJECT.items():
        for number in numbers:
            row = rows.get(number)
            if row and row["school_name"] == school and row["status"] == "pending":
                print("退回", number, school, row["department_name"], row["label"])
                db.execute("delete from admission_required_forms where id=?", (number,))
                # 留下和管理員按「退回」一樣的紀錄，Agent 下次重查才不會又加回來
                db.execute("insert into audit_logs (action, target_type, target_id, detail_json, created_at) values (?,?,?,?,?)",
                           ("program.required_forms.reject", "admission_program", row["rule_version_id"],
                            json.dumps({"labels": [row["label"]], "reason": "2026-12-28 對簡章核對"}, ensure_ascii=False),
                            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")))
                done["退回"] += 1

    def add(program, label, page, **values):
        if db.execute("select 1 from admission_required_forms where rule_version_id=? and label=?", (program, label)).fetchone():
            return
        data = {"rule_version_id": program, "label": label, "prospectus_page": page, "filled_by": "student", "is_required": 1,
                "kind": "portfolio", "sort_order": 0, "status": "pending", "data_origin": "agent", **values}
        db.execute(f"insert into admission_required_forms ({', '.join(data)}) values ({', '.join('?' * len(data))})", tuple(data.values()))
        done["補"] += 1

    # 北商資管的表 A、表 B（技優甄審、日間部申請入學）程式已經內建，這裡不補也不核准，避免動到線上填表
    # 漏抓：中華科大進修部附表 7（規定第 8 頁、空白表第 21-22 頁）
    for program in db.execute("select id from admission_rule_versions where school_name='中華科技大學' and admission_year=115 "
                              "and admission_category like '%進修%'").fetchall():
        add(program["id"], "書面資料（基本資料、自傳、讀書計劃）", 8, appendix_ref="附表7", form_pages="21-22",
            download_url="https://aca.cust.edu.tw/register//Brochure/115/06.pdf")
    # 中國科大的簡章放在 Google 雲端硬碟，記下是從哪個官方網頁連過去的，系統才會收（12-28 已確認兩頁都連到這兩個檔）
    for campus, file_id in (("tpe", "1566ZblDMy5tkji7weqIyja_z93zdhw3z"), ("hsh", "13bfpr2BtJhoufggiAZ1XrJuySNdyyR-H")):
        done["改"] += db.execute("update admission_required_forms set official_page_url=? where official_page_url is null and download_url like ?",
                                (OFFICIAL.format(campus), f"%id={file_id}%")).rowcount
    if approve_open:
        for row in db.execute("select f.id, p.school_name, p.department_name, f.label from admission_required_forms f join admission_rule_versions p "
                              "on p.id=f.rule_version_id where f.status='pending' and p.status='published' and p.school_name<>'國立臺北商業大學'").fetchall():
            print("核准", row["school_name"], row["department_name"], row["label"])
            db.execute("update admission_required_forms set status='confirmed' where id=?", (row["id"],))
            done["核准"] += 1
    print(done, "已寫入" if apply else "只是試算，沒有寫入")
    db.commit() if apply else db.rollback()


if __name__ == "__main__":
    main(sys.argv[1], "--apply" in sys.argv, "--approve-open" in sys.argv)
