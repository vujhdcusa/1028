"""校系簡章指定、由學生另行填寫的官方表單。

資料來源有兩個，先看資料表、沒有才用內建：
1. 資料表 admission_required_forms（2026-12-12 起）：一列一份表件，新增學校只要加資料、不用改程式。
2. 內建的北商資管 116 表 A、表 B（下面的 NTUB_FORMS）：資料表還沒有這個志願的資料時當備援，原本的功能不變。

回傳格式固定（匯出、準備清單、學生頁三個地方共用，不能改）：
{"items": [{"label", "url", ...}], "official_page": 網址, "prospectus": 簡章網址}
"""

NTUB_FORMS_PAGE = "https://imd.ntub.edu.tw/p/405-1043-94127,c1512.php?Lang=zh-tw"
# 北商資管技優甄審指定表 A、表 B 的簡章：{學年度: (PDF 檔頁數, 紙本頁碼, 網址)}
NTUB_PROSPECTUS = {
    115: (78, 70, "https://www.jctv.ntut.edu.tw/downloads/115/enter/115enter_general.pdf#page=78"),
    116: (77, 69, "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf#page=77"),
}

_DOWNLOAD = "https://imd.ntub.edu.tw/app/index.php?Action=downloadfile"
NTUB_FORMS = (
    {
        "label": "表 A 自我推薦摘要表",
        "images": ("img/school_forms/ntub_a_1.webp",),   # 學校原檔轉成的圖（2026-12-17 下載）
        "url": (_DOWNLOAD
                + "&file=Y2dsZThDYTAyWmxrOEc0TjRvRmFURTBRTGFOajVQK1Q4dVRkNmxheGxuOW8xZGUxTUFYdUp6N0wyMjNmQm9kaGdnajRnZlNKQWpPQ2M3SWZmVktDNGZuUmYwYXBHVU1TcWFmYmRqelBkY1k9"
                + "&fname=WGQ4eUxHSXVjV1R6WkpVdXdzRzE4dmoyZ0VWblhUNEY3YTFkNWsrNFA1R1RpOFlDQTlJNVYyWGZiSDMxbVA5dyttK2QyS1FZYlRYZDVxdUlMTFVXOU8vViszTDl1NWlTYjZqYVdoYm5BNkorNmVJZmkxMWc3SUd3MzdxOUJoSTV4Y1pWR3QzTnRNdzE0UHdGb3BBR2dDbFVIK0lUWVhBNlpQSnhBSEgxWkJrPQ==&cg=1512"),
    },
    {
        "label": "表 B 課程學習成果工作內容與貢獻度表",
        "images": ("img/school_forms/ntub_b_1.webp",),
        "url": (_DOWNLOAD
                + "&file=Y2dsZThDYTAyWmxrOEc0TjRvRmFURTBRTGFOajVQK1Q4dVRkNmxheGxuK0t5T3U5WnhZazMyNytTVzUxeVhUcmdnajRnZlNKQWpPQ2M3SWZmVktDNGZuUmYwYXBHVU1TcWFmYmRqelBkY1k9"
                + "&fname=WS95bXk3QkFIU0ZVakJsaCtRU0JzMjN3R1ROSU1OUm1mNVBrd25lcnc3c2xFcGthc2JibFN2YTdhdEcyMTlLbXhSMHZuVzEvZTBVNDBtVGxmejVZMFE1YnEzRS9XU3Q4eWZUelRvUFhYYzZrNFA1MkttOXNNRU1LNTFJdlo3NUlkdkt2M1gwVUI0R2FBUFVsSmtoUGNiWGtqSmdZTXdvL2NhYmYyeDhKWUFBMUhjM01wNy9uTFhEK2dNRWsrMmdKY0d0eUk5Sm1NNCtQNVFCaXlUaWQ2QT09&cg=1512"),
    },
)


NTUB_PROGRAM = ("208003", "國立臺北商業大學")
# 北商資管 115 日間部申請入學也指定同一份表 A、表 B（該校簡章紙本第 25 頁「應繳資料」第 1、7 點）。
# 值：(簡章 PDF 檔頁數, 紙本頁碼, 簡章出處網址)。只帶表件，不套用技優甄審的章節順序（兩個管道配分不同）。
NTUB_SAME_FORMS = {
    (115, "DAY-NTUB-11507", "國立臺北商業大學"): (34, 25, "https://admis.ntub.edu.tw/p/406-1028-116119"),
}
# 北商資管 116 技優甄審的章節順序（簡章指定）；其他學校還沒有資料時用系統預設順序。
NTUB_CHAPTER_ORDER = ("02", "08", "07", "06", "03", "resume", "04", "05", "09", "10")

FILLED_BY_LABELS = {"student": "學生自己填", "recommender": "推薦人填", "school": "學校或師長核章"}


def _is_ntub(program):
    return program.admission_year in NTUB_PROSPECTUS and (program.program_code, program.school_name) == NTUB_PROGRAM


def _page_link(url, page):
    """簡章網址加上頁碼錨點（PDF 用 #page=N 可以直接跳到那一頁）。"""
    if not url:
        return None
    return f"{url.split('#')[0]}#page={page}" if page else url


def _builtin_form(program, label):
    """這個志願有內建表件、而且名稱對得上時，回傳內建那一份。

    12-13 實測：簡章沒印下載網址，Agent 擷取的北商兩張表一核准就蓋掉內建網址，備審壓縮檔的學校表件全部不見。"""
    key = (program.admission_year, program.program_code, program.school_name)
    if not (_is_ntub(program) or key in NTUB_SAME_FORMS):
        return {}
    return next((form for form in NTUB_FORMS if form["label"].split(" ", 2)[-1] in (label or "")), {})


def row_item(program, row):
    """資料表的一筆表件 → 畫面、打包、直接看空白表共用的格式。"""
    return {
        "label": row.label,
        "url": (_page_link(row.download_url, row.form_pages.split("-")[0]) if row.download_url and row.form_pages
                else row.download_url or _builtin_form(program, row.label).get("url")),
        "images": _builtin_form(program, row.label).get("images", ()),
        "form_pages": row.form_pages,           # 空白表印在簡章裡：打包時只切這幾頁
        "linked_from": row.official_page_url,   # 這個檔案是從哪個官方網頁連過去的
        "appendix": row.appendix_ref or _builtin_form(program, row.label).get("label", "")[:3],
        "page": row.prospectus_page,
        "filled_by": row.filled_by,
        "filled_by_label": FILLED_BY_LABELS.get(row.filled_by, row.filled_by),
        "is_required": bool(row.is_required),
        "note": row.note or "",
    }


def _from_table(program):
    # 招生 Agent 擷取、還沒經管理員核准的（pending）不給學生看，也不進匯出
    rows = [row for row in (getattr(program, "required_form_rows", None) or [])
            if (row.status or "confirmed") == "confirmed" and (row.kind or "portfolio") == "portfolio"]
    if not rows:
        return None
    items = [row_item(program, row) for row in rows]
    for item in items:
        item["page_label"] = page_label(_with_printed(program, item))
    first_page = next((row.prospectus_page for row in rows if row.prospectus_page), None)
    return {
        "items": tuple(items),
        "official_page": (next((row.official_page_url for row in rows if row.official_page_url), None)
                          or (NTUB_FORMS_PAGE if any(_builtin_form(program, row.label) for row in rows) else None)),
        "prospectus": _page_link(program.source_url, first_page),
        "source": "table",
    }


# 簡章 PDF 檔的頁數比紙本印的頁碼多幾頁（封面、目錄不編頁碼）。只登記實際核對過的簡章。
# 116 技優甄審簡章：12-14 核對 PDF 第 10、12、15、17、19、24、25、40、64、72、77、100 頁，頁首印的頁碼都少 8。
PRINTED_PAGE_OFFSETS = {f"https://www.jctv.ntut.edu.tw/downloads/{year}/enter/{year}enter_general.pdf": 8 for year in (115, 116)}


def _with_printed(program, item):
    offset = PRINTED_PAGE_OFFSETS.get(program.source_url or "")
    if offset and item.get("page") and not item.get("printed_page") and item["page"] > offset:
        item["printed_page"] = item["page"] - offset
    return item


# 功能 S-59、S-60｜共用程式
def note_page_label(program, page):
    """重點提醒存的是紙本頁碼（例如「第64頁」）；有登記頁差的簡章補上 PDF 檔頁數，和指定表件的寫法一致。"""
    import re
    offset = PRINTED_PAGE_OFFSETS.get(program.source_url or "")
    match = re.fullmatch(r"第\s*(\d+)\s*頁", str(page or "").strip())
    if not (offset and match):
        return str(page or "")
    return page_label({"page": int(match.group(1)) + offset, "printed_page": int(match.group(1))})


# 頁碼要給學生看的寫法：系統存的是 PDF 檔的第幾頁（連結才能直接跳過去），和紙本印的頁碼不一樣，所以要寫清楚
# 功能 S-57、S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def page_label(item):
    page, printed = item.get("page"), item.get("printed_page")
    if printed and page:
        return f"第 {printed} 頁（PDF 檔第 {page} 頁）"
    if printed:
        return f"第 {printed} 頁"
    return f"PDF 檔第 {page} 頁" if page else ""


# 列出這個校系簡章要求學生另外準備的表件（例如推薦函、切結書）
# 功能 S-57、S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def required_forms(program):
    from_table = _from_table(program)
    if from_table:
        return from_table
    key = (program.admission_year, program.program_code, program.school_name)
    if _is_ntub(program):
        page, printed, prospectus = NTUB_PROSPECTUS[program.admission_year]
    elif key in NTUB_SAME_FORMS:
        page, printed, prospectus = NTUB_SAME_FORMS[key]
    else:
        return None
    items = tuple({**item, "appendix": item["label"][:3], "page": page, "printed_page": printed, "filled_by": "student",
                   "filled_by_label": FILLED_BY_LABELS["student"], "is_required": True, "note": ""}
                  for item in NTUB_FORMS)
    for item in items:
        item["page_label"] = page_label(item)
    return {"items": items, "official_page": NTUB_FORMS_PAGE, "prospectus": prospectus, "source": "builtin"}


# 簡章規定要繳、但沒有指定格式的文件（歷年成績單、學歷證明……）；只列管理員核准過的
# 讀寫的資料表：簡章指定表件
# 功能 S-57、S-59、S-60｜共用程式
def required_documents(program):
    """2026-12-12 指導老師：「先查要繳哪些檔案，再去找附件有沒有對應的格式」，漏一份學校就不收。"""
    items = [{"label": row.label, "is_required": bool(row.is_required), "page": row.prospectus_page, "note": row.note or ""}
             for row in (getattr(program, "required_form_rows", None) or [])
             if row.kind == "document" and row.status == "confirmed"]
    return [{**item, "page_label": page_label(_with_printed(program, item))} for item in items]


# 這個校系的備審章節順序；簡章沒有指定就回傳 None，用系統預設順序
# 功能 S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def chapter_order_for(program):
    return NTUB_CHAPTER_ORDER if _is_ntub(program) else None


CSV_COLUMNS = ("學校", "系所", "志願代碼", "學年度", "表件名稱", "附錄編號", "簡章頁碼", "由誰填寫", "必繳或選繳",
               "官方下載網址", "備註")
_FILLED_BY_CODES = {"學生": "student", "學生自己填": "student", "推薦人": "recommender", "推薦人填": "recommender",
                    "學校": "school", "師長": "school", "學校或師長核章": "school"}


# 從 CSV 匯入簡章指定表件（scripts/import_required_forms.py 用）；同一個志願重匯會整批換掉，可以重複執行
# 讀寫的資料表：簡章指定表件
def import_forms_csv(path):
    """回傳 {"imported": 匯入幾列, "programs": 幾個志願, "skipped": [略過的原因]}。

    規則：
    - 志願代碼＋學年度在系統裡找不到 → 整列略過並說明，不會自己新增志願。
    - 表件名稱空白、簡章頁碼不是數字 → 略過並說明（頁碼空白可以）。
    - 簡章頁碼填 PDF 檔的第幾頁（從 1 開始數），不是紙本印的頁碼；和招生 Agent 的寫法一致，連結才跳得到。
    - 「由誰填寫」只收：學生、推薦人、學校（或師長）；看不懂的一律略過，不猜。
    - 「必繳或選繳」寫「選繳」才算選繳，其他都當必繳。
    """
    import csv
    from pathlib import Path

    from app.extensions import db
    from app.models import AdmissionProgram, AdmissionRequiredForm

    with open(Path(path), encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    grouped, skipped = {}, []
    for line, row in enumerate(rows, start=2):
        row = {key: (value or "").strip() for key, value in row.items() if key}
        where = f"第 {line} 列"
        code, year, label = row.get("志願代碼", ""), row.get("學年度", ""), row.get("表件名稱", "")
        if not label:
            skipped.append(f"{where}：表件名稱空白")
            continue
        if not year.isdigit():
            skipped.append(f"{where}：學年度「{year}」不是數字")
            continue
        program = AdmissionProgram.query.filter_by(program_code=code, admission_year=int(year)).first()
        if program is None:
            skipped.append(f"{where}：系統裡沒有志願 {code}（{year} 學年度），請先建立志願")
            continue
        page = row.get("簡章頁碼", "")
        if page and not page.isdigit():
            skipped.append(f"{where}：簡章頁碼「{page}」不是數字")
            continue
        filled_by = _FILLED_BY_CODES.get(row.get("由誰填寫", "") or "學生")
        if filled_by is None:
            skipped.append(f"{where}：由誰填寫「{row.get('由誰填寫')}」看不懂（只收：學生、推薦人、學校）")
            continue
        grouped.setdefault(program.id, (program, []))[1].append(AdmissionRequiredForm(
            label=label[:100],
            appendix_ref=row.get("附錄編號") or None,
            prospectus_page=int(page) if page else None,
            filled_by=filled_by,
            is_required=row.get("必繳或選繳") != "選繳",
            download_url=row.get("官方下載網址") or None,
            note=(row.get("備註") or None),
        ))

    imported = 0
    for program, forms in grouped.values():
        for order, form in enumerate(forms):
            form.sort_order = order
        program.required_form_rows = forms   # 整批換掉舊的（cascade 會刪掉被換下來的列）
        imported += len(forms)
    db.session.commit()
    return {"imported": imported, "programs": len(grouped), "skipped": skipped}
