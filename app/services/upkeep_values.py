"""管理員可以在網頁上改的網址、統測日期與證照門檻（2026-12-17 使用者）。

- 存在 system_settings（鍵 upkeep:…）；沒有改過就用這裡的預設值，也就是原本寫在程式裡的值。
- 網址只收康寧官網（*.ukn.edu.tw）的 https 網址，系統會去下載，不能填別的網站。
- 證照門檻分入學年度：新規定只影響那一年以後入學的學生，舊生照原本的算。
"""
import json
import re
from datetime import date

from flask import has_app_context
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import AuditLog, SystemSetting
from app.services import read_once

PREFIX = "upkeep:"
URLS = {   # 代號：(名稱, 說明, 預設網址)
    "curriculum-index": ("修業科目表頁面", "修業科目表 Agent 從這一頁找各入學年度的 PDF",
                         "https://im.ukn.edu.tw/p/405-1028-609,c82-1.php"),
    "certificate-policy": ("證照畢業規定 PDF", "學生小助手的「畢業規定」摘要讀這一份",
                           "https://im.ukn.edu.tw/var/file/28/1028/img/1218/381478996.pdf"),
    "form-im-internship": ("資管科實習表單頁", "學校表單 Agent", "https://im.ukn.edu.tw/p/412-1028-1193.php?Lang=zh-tw"),
    "form-im-project": ("資管科專題表單頁", "學校表單 Agent", "https://im.ukn.edu.tw/p/412-1028-1194.php?Lang=zh-tw"),
    "form-im-rules": ("資管科相關法規頁", "學校表單 Agent", "https://im.ukn.edu.tw/p/412-1028-1209.php?Lang=zh-tw"),
    "form-sa-life": ("學務處常用表格頁", "學校表單 Agent", "https://ukn05.ukn.edu.tw/p/412-1003-3494.php?Lang=zh-tw"),
}
DATE_FIELDS = ("start", "end", "exam")
# 116 學年度：二技統測簡章第 I 頁、四技二專統測重要日程表（2026-12-02 核對）
DATES = {
    "two": {"year": 116, "start": "2026-11-30", "end": "2026-12-07", "exam": "2027-04-25"},
    "four": {"year": 116, "start": "2026-12-09", "end": "2026-12-21", "exam": "2027-04-24"},
}
DATE_LABELS = {"two": "二技統測（五專生考的）", "four": "四技二專統測（升學路線說明用）"}
CERTIFICATE_DEFAULT = {"from": 109, "minimum": 3, "input_limit": 1,
                       "basis": "資訊管理科學生畢業門檻實施要點（113.03.27 修訂）第五點"}


class ValueProblem(ValueError):
    """填的內容不合格；訊息直接給管理員看。"""


def _raw(key):
    if not has_app_context():
        return None
    try:
        with db.session.no_autoflush:
            row = SystemSetting.query.filter_by(key=PREFIX + key).first()
        return row.value if row else None
    except SQLAlchemyError:                 # 舊資料庫還沒有這張表：用預設值
        return None


def _store(key, value, actor, detail):
    if len(value) > 255:
        raise ValueProblem("內容太長，請縮短")
    row = SystemSetting.query.filter_by(key=PREFIX + key).first()
    if row is None:
        row = SystemSetting(key=PREFIX + key)
        db.session.add(row)
    row.value, row.updated_by_id = value, actor.id
    db.session.add(AuditLog(user_id=actor.id, action="upkeep.value", target_type="system_setting",
                            detail_json={"item": key, **detail}))


# ---------- 網址 ----------

def url(key):
    return _raw(f"url:{key}") or URLS[key][2]


def urls():
    return [{"key": key, "label": label, "use": use, "url": url(key), "changed": url(key) != default}
            for key, (label, use, default) in URLS.items()]


def save_url(key, value, actor):
    """value 空白就是改回預設。"""
    if key not in URLS:
        raise LookupError(key)
    value = (value or "").strip() or URLS[key][2]
    if not re.fullmatch(r"https://(?:[A-Za-z0-9-]+\.)*ukn\.edu\.tw/[^\s<>\"']*", value):
        raise ValueProblem("只能填康寧官網的網址，開頭要是 https://，網域結尾是 ukn.edu.tw")
    if key == "certificate-policy" and not value.lower().split("?")[0].endswith(".pdf"):
        raise ValueProblem("這一項要填 PDF 檔的網址")
    _store(f"url:{key}", value, actor, {"url": value})


# ---------- 統測日期 ----------

def exam_dates(kind="two"):
    """{"year": 學年度, "start": date, "end": date, "exam": date}"""
    try:
        data = json.loads(_raw(f"dates:{kind}") or "null") or DATES[kind]
        return {"year": int(data["year"]), **{field: date.fromisoformat(data[field]) for field in DATE_FIELDS}}
    except (ValueError, KeyError, TypeError):
        data = DATES[kind]
        return {"year": data["year"], **{field: date.fromisoformat(data[field]) for field in DATE_FIELDS}}


def save_dates(kind, form, actor):
    if kind not in DATES:
        raise LookupError(kind)
    try:
        days = {field: date.fromisoformat((form.get(field) or "").strip()) for field in DATE_FIELDS}
    except ValueError:
        raise ValueProblem("三個日期都要填") from None
    if not days["start"] <= days["end"] < days["exam"]:
        raise ValueProblem("順序要是：報名開始、報名截止、考試")
    if (days["exam"] - days["start"]).days > 300:
        raise ValueProblem("報名和考試差超過 300 天，請檢查年份")
    year = days["exam"].year - 1911          # 2027 年 4 月考的是 116 學年度入學
    _store(f"dates:{kind}", json.dumps({"year": year, **{k: v.isoformat() for k, v in days.items()}}), actor,
           {"year": year})
    return year


# ---------- 證照畢業門檻 ----------

def certificate_rules():
    """依入學年度由新到舊；預設那一列一定在。"""
    return read_once.get("certificate_rules", _read_certificate_rules)


def _read_certificate_rules():
    rules = {CERTIFICATE_DEFAULT["from"]: CERTIFICATE_DEFAULT}
    if has_app_context():
        try:
            with db.session.no_autoflush:
                rows = SystemSetting.query.filter(SystemSetting.key.like(PREFIX + "certificate:%")).all()
        except SQLAlchemyError:
            rows = []
        for row in rows:
            try:
                data = json.loads(row.value)
            except ValueError:
                continue
            if data:                         # 空的代表這一列已經拿掉
                rules[data["from"]] = data
    return [rules[year] for year in sorted(rules, reverse=True)]


# 畢業門檻、導師與科辦總覽都用這個，改這裡會影響畢業判定
def certificate_rule(admission_year):
    """這個入學年度適用的門檻；沒有入學年度就用最早那一條（原本的規定）。"""
    rules = certificate_rules()
    return next((rule for rule in rules if admission_year and rule["from"] <= admission_year), rules[-1])


def save_certificate_rule(form, actor):
    try:
        data = {"from": int(form.get("from", "")), "minimum": int(form.get("minimum", "")),
                "input_limit": int(form.get("input_limit", ""))}
    except ValueError:
        raise ValueProblem("入學年度和張數都要填數字") from None
    data["basis"] = (form.get("basis") or "").strip()[:80]
    if not 109 <= data["from"] <= 199:
        raise ValueProblem("入學年度要填民國學年度，從 109 開始")
    if not 0 <= data["minimum"] <= 10 or not 0 <= data["input_limit"] <= data["minimum"]:
        raise ValueProblem("至少張數要在 0～10，輸入類上限不能比它多")
    if not data["basis"]:
        raise ValueProblem("要填依據的規定名稱和修訂日期，學生頁會顯示")
    _store(f"certificate:{data['from']}", json.dumps(data, ensure_ascii=False), actor,
           {k: data[k] for k in ("from", "minimum", "input_limit")})
    return data


def remove_certificate_rule(year, actor):
    if _raw(f"certificate:{year}") in (None, "null"):
        raise LookupError(year)
    _store(f"certificate:{year}", "null", actor, {"from": year, "removed": True})
