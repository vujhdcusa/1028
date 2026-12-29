"""管理員批次新增學生（2026-11-24）：上傳 CSV 或 Excel → 預覽並標出每一列的錯誤 → 確認後才建立。

流程分三步，沒有任何一步會在「預覽」時寫入資料庫：
1. read_rows：讀檔（CSV 試 UTF-8、Big5；Excel 讀第一個工作表），欄位名稱對得上才往下。
2. validate：逐列檢查，錯誤寫成中文說明；資料庫已有的學號、檔內重複的學號、信箱網域都會標出來。
3. create_students：只建立「確認當下仍然正確」的列（會再檢查一次資料庫），錯誤列略過，整批只留一筆操作紀錄。

預覽結果存成暫存檔（UPLOAD_FOLDER/_student_batch/<代碼>.json），只放學號、姓名、班級、入學學年度、信箱；
不放密碼。密碼在按「確認」時才填，不填就只能用學校 Google 登入。代碼只能用一次，只有建立它的管理員能用，30 分鐘後失效。
操作紀錄只記人數，不記姓名與學號。
"""

import csv
import io
import json
import re
import secrets
import time
from pathlib import Path

import openpyxl
from flask import current_app

from app.extensions import db
from app.models import AuditLog, StudentProfile, User
from app.services import password_policy
from app.services.transfer_student_service import SCHOOL_DOMAIN, STUDENT_NO

COLUMNS = ("學號", "姓名", "班級", "入學學年度", "學校信箱")
REQUIRED = ("學號", "姓名", "班級", "入學學年度")
SAMPLE_ROWS = (
    ("113534901", "測試生甲（僅為測試資料）", "資管科三甲", 113, ""),
    ("113534902", "測試生乙（僅為測試資料）", "資管科三甲", 113, ""),
    ("114534903", "測試生丙（僅為測試資料）", "資管科二乙", 114, "114534903@stu.ukn.edu.tw"),
)
MAX_ROWS = 500
TOKEN_LIFETIME = 30 * 60
ALLOWED_EXTENSIONS = (".csv", ".xlsx")


# 功能 A-20｜共用程式
class BatchFileError(ValueError):
    """檔案本身有問題（格式、缺欄位、沒有資料）；訊息直接給管理員看。"""


# ---------- 讀檔 ----------

def _decode(data):
    for encoding in ("utf-8-sig", "big5"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BatchFileError("讀不出檔案文字，請另存成 UTF-8 的 CSV 或直接用 Excel（.xlsx）。")


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _table_from_file(filename, data):
    name = (filename or "").lower()
    if name.endswith(".csv"):
        return [[_cell(c) for c in row] for row in csv.reader(io.StringIO(_decode(data)))]
    if name.endswith(".xlsx"):
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as error:  # 壞檔、加密檔
            raise BatchFileError("這個 Excel 檔打不開，請確認不是加密或損毀的檔案。") from error
        return [[_cell(c) for c in row] for row in book.worksheets[0].iter_rows(values_only=True)]
    raise BatchFileError("不支援這種檔案，請上傳 .csv 或 .xlsx。")


# 功能 A-20｜共用程式
def read_text(text):
    """直接貼上的名單（2026-11-28 使用者要求）：從 Excel 複製的幾列（以 Tab 分隔），或用逗號分隔。
    第一列有「學號」就當欄位名稱；沒有的話照「學號、姓名、班級、入學學年度、學校信箱」的順序讀。"""
    lines = [line for line in (text or "").splitlines() if line.strip()]
    if not lines:
        raise BatchFileError("請貼上學生名單。")

    def split(line):
        if "\t" in line:
            return [_cell(cell) for cell in line.split("\t")]
        if "," in line or "，" in line:
            return [_cell(cell) for cell in re.split(r"[,，]", line)]
        return [_cell(cell) for cell in line.split()]
    table = [split(line) for line in lines]
    if "學號" not in table[0]:
        table.insert(0, list(COLUMNS))
    return _rows_from_table(table)


# 功能 A-20｜共用程式
def read_rows(filename, data):
    """回傳 [{"line": 試算表列號, 學號, 姓名, 班級, 入學學年度, 學校信箱}]；檔案有問題丟 BatchFileError。"""
    return _rows_from_table([row for row in _table_from_file(filename, data)])


def _rows_from_table(table):
    while table and not any(table[0]):
        table.pop(0)
    if not table:
        raise BatchFileError("檔案裡沒有資料。")
    header = table[0]
    index = {name: header.index(name) for name in COLUMNS if name in header}
    missing = [name for name in REQUIRED if name not in index]
    if missing:
        raise BatchFileError("缺少欄位：" + "、".join(missing) + "。第一列必須是欄位名稱，可以下載範例檔照著填。")
    rows = []
    for number, cells in enumerate(table[1:], start=2):
        if not any(cells):
            continue
        row = {name: (cells[index[name]] if name in index and index[name] < len(cells) else "") for name in COLUMNS}
        row["line"] = number
        rows.append(row)
    if not rows:
        raise BatchFileError("檔案裡沒有資料（只有欄位名稱）。")
    if len(rows) > MAX_ROWS:
        raise BatchFileError(f"一次最多 {MAX_ROWS} 位，這個檔有 {len(rows)} 列，請分成幾個檔上傳。")
    return rows


# ---------- 檢查 ----------

def _row_problems(row, seen_numbers, taken_numbers, taken_emails):
    problems = []
    number = row["學號"]
    if not number:
        problems.append("缺少學號")
    elif not STUDENT_NO.fullmatch(number):
        problems.append("學號請填 9 碼數字")
    elif not number.strip("0"):  # 12-28 大測試 A-20：000000000 也能建帳號
        problems.append("學號不能全部是 0")
    elif number in seen_numbers:
        problems.append(f"學號重複（第 {seen_numbers[number]} 列已經有了）")
    elif number in taken_numbers:
        problems.append("這個學號已經有帳號了")
    if not row["姓名"]:
        problems.append("缺少姓名")
    elif len(row["姓名"]) > 100:
        problems.append("姓名最多 100 個字")
    if not row["班級"]:
        problems.append("缺少班級")
    elif len(row["班級"]) > 50:
        problems.append("班級最多 50 個字")
    elif re.search(r"\s|[<>\"'&]", row["班級"]):
        # 12-02 第二輪走查（N-1）：「資管科三 甲」（多一個空白）、「<b>測試班</b>」都被當成新班級建立；批次匯入是唯一能開新班的地方
        problems.append("班級名稱不能有空白或 < > \" ' & 等符號")
    year = row["入學學年度"]
    if not year:
        problems.append("缺少入學學年度")
    elif not year.isdigit() or not 90 <= int(year) <= latest_admission_year():
        problems.append(f"入學學年度請填 90～{latest_admission_year()} 的數字（例如 113）")
    email = row["學校信箱"].lower()
    if email:
        if not email.endswith(SCHOOL_DOMAIN) or not re.fullmatch(r"[a-z0-9._-]+", email[:-len(SCHOOL_DOMAIN)], re.ASCII):
            problems.append(f"學校信箱須為 {SCHOOL_DOMAIN}，@ 前面只能打英文字母、數字和 . _ -")  # 12-02：以前中文也收
        elif email in taken_emails:
            problems.append("此學校信箱已綁定其他帳號")
        else:
            # 12-28 大測試 A-09：「學號@學校網域」是那個學號的人的信箱；有些既有帳號沒把它存進信箱欄，
            # 以前可以把別人的學號信箱登記到新帳號上（Google 登入是用信箱比對帳號）。
            owner = email[:-len(SCHOOL_DOMAIN)]
            if owner != number.lower() and (owner in taken_numbers or owner in seen_numbers or STUDENT_NO.fullmatch(owner)):
                problems.append("這個信箱是別的學號的學校信箱，不能登記在這位學生身上")
    return problems


# 功能 A-03、A-20｜共用程式
def latest_admission_year():
    """12-02 夜間走查（CHF-04）：以前上限 200（民國 200 年）也收。最晚只到下一學年度（預先建新生）。"""
    from datetime import date
    from app.services.journey_service import academic_year_of
    return academic_year_of(date.today()) + 1


# 讀寫的資料表：學生基本資料
# 功能 A-03、A-10、F-18｜共用程式
def existing_class_names():
    """系統裡已有學生的班級名稱（新增單一學生、指派導師都只能從這裡挑）。"""
    return {name for (name,) in db.session.query(StudentProfile.class_name).distinct() if name}


def _taken():
    numbers = {u for (u,) in db.session.query(User.username)}
    numbers |= {n for (n,) in db.session.query(StudentProfile.student_no) if n}
    emails = {e.lower() for (e,) in db.session.query(User.email) if e}
    return {n.lower() for n in numbers}, emails


# 讀寫的資料表：學生基本資料、使用者帳號
# 功能 A-03、A-20｜共用程式
def validate(rows):
    """逐列檢查，回傳新的列清單，每列多一個 "errors"（空串列代表正確）。"""
    taken_numbers, taken_emails = _taken()
    seen, seen_emails, checked = {}, set(), []
    for row in rows:
        problems = _row_problems(row, seen, taken_numbers, taken_emails)
        email = row["學校信箱"].lower()
        if email and email in seen_emails and "此學校信箱已綁定其他帳號" not in problems:
            problems.append("學校信箱在檔案裡重複")
        if row["學號"] and row["學號"] not in seen:
            seen[row["學號"]] = row["line"]
        if email:
            seen_emails.add(email)
        checked.append({**row, "errors": problems})
    return checked


# 功能 A-20｜共用程式
def error_tally(rows):
    """各種錯誤各有幾列，例如 [("學號重複", 2), ("缺少姓名", 1)]，多的在前。"""
    tally = {}
    for row in rows:
        for message in row["errors"]:
            key = message.split("（")[0]
            tally[key] = tally.get(key, 0) + 1
    return sorted(tally.items(), key=lambda item: -item[1])


# ---------- 預覽暫存 ----------

def _folder():
    folder = Path(current_app.config["UPLOAD_FOLDER"]) / "_student_batch"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _path(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token or ""):
        return None
    return _folder() / f"{token}.json"


# 暫存批次新增學生的預覽資料（確認前不寫資料庫）
# 功能 A-20｜共用程式
def save_preview(admin_id, rows):
    for old in _folder().glob("*.json"):  # 順便清掉過期的暫存檔
        if time.time() - old.stat().st_mtime > TOKEN_LIFETIME:
            old.unlink(missing_ok=True)
    token = secrets.token_urlsafe(24)
    payload = {"admin_id": admin_id, "saved_at": time.time(),
               "rows": [{k: v for k, v in row.items() if k != "errors"} for row in rows]}
    _path(token).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return token


# 功能 A-20｜共用程式
def load_preview(admin_id, token):
    """取出預覽的列；代碼不存在、過期或不是這位管理員的，回傳 None。"""
    path = _path(token)
    if path is None or not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["admin_id"] != admin_id or time.time() - payload["saved_at"] > TOKEN_LIFETIME:
        return None
    return payload["rows"]


# 丟掉批次新增學生的暫存預覽
# 功能 A-20｜共用程式
def discard_preview(token):
    path = _path(token)
    if path is not None:
        path.unlink(missing_ok=True)


# ---------- 建立 ----------

# 讀寫的資料表：操作稽核紀錄、學生基本資料、使用者帳號
# 功能 A-03、A-20｜共用程式
def create_students(actor, rows, password=""):
    """建立確認當下仍然正確的列，回傳 (建立人數, 略過的列)；密碼不合規則丟 ValueError。呼叫端 commit。"""
    checked = validate(rows)
    good = [row for row in checked if not row["errors"]]
    password = password or ""
    if password and good:
        problems = password_policy.check(password)
        if problems:
            raise ValueError("起始密碼還不能用：" + "".join(problems))
    for row in good:
        number = row["學號"]
        email = row["學校信箱"].lower() or f"{number}{SCHOOL_DOMAIN}"
        user = User(username=number, display_name=row["姓名"], role="student", email=email)
        if password:
            user.set_password(password)
        else:
            user.set_unknown_password()  # 只用學校 Google 登入；本人登入後可設備用密碼
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.id, student_no=number, class_name=row["班級"],
                                      admission_year=int(row["入學學年度"])))
    skipped = [row for row in checked if row["errors"]]
    db.session.add(AuditLog(user_id=actor.id, action="admin.student_batch.create", target_type="user",
                            detail_json={"created": len(good), "skipped": len(skipped), "total": len(checked),
                                         "password_set": bool(password)}))
    return len(good), skipped


# ---------- 範例檔 ----------

# 產生批次新增學生的範例 CSV
# 功能 A-20｜共用程式
def sample_csv():
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    writer.writerows(SAMPLE_ROWS)
    return ("﻿" + out.getvalue()).encode("utf-8")


# 產生批次新增學生的範例 Excel
# 功能 A-21｜共用程式
def sample_xlsx():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "學生名單"
    sheet.append(list(COLUMNS))
    for row in SAMPLE_ROWS:
        sheet.append([int(row[0]), *row[1:]])  # 學號故意用數字格式，確認系統也接受
    for column, width in zip("ABCDE", (14, 28, 14, 14, 30)):
        sheet.column_dimensions[column].width = width
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
