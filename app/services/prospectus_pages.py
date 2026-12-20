"""簡章截圖與備審提醒：一鍵更新（2026-12-17 使用者：「截圖和備審提醒也要能一鍵更新」）。

- 對象：這一年已核准和待核准的校系。已經人工核對、附在程式裡的不重做，也不會被蓋掉。
- 截圖、頁碼、招生名額：scripts/build_prospectus_scoring.py 在簡章裡找出配分那一頁再裁下來。
- 報名限制（2026-12-20）：scripts/build_application_limits.py 找「最多報幾個系」「要有統測成績」的原文，標明還沒有人核對。
- 備審提醒：scripts/build_portfolio_tips.py 從聯招會技優甄審簡章整理；其他管道的簡章格式各校不同，不自動寫提醒。
- 不用 AI，照簡章原文。系名、評分項目、配分沒有全部對上的不給學生看，只列給管理員。
- 結果放在 instance/upkeep/prospectus/，不改程式附的檔案；更新系統不會蓋掉。
"""
import hashlib
import json
import re
import subprocess
import sys
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from app.extensions import db
from app.models import AdmissionProgram
from app.services import admission_forms_agent as forms_agent
from app.services import application_limits, upkeep_files

WORKER = Path(__file__).resolve().parents[2] / "scripts" / "build_prospectus_scoring.py"
LIMIT_WORKER = WORKER.with_name("build_application_limits.py")
IMAGE_NAME = re.compile(r"[0-9A-Za-z_-]+\.webp")
JOB_SECONDS = 1800                      # 一本簡章最多做多久；掃描檔要逐頁辨識，比較慢
_cache = {}


# ---------- 讀 ----------

def folder():
    base = upkeep_files.base_folder()
    return base / "prospectus" if base else None


def _read(name):
    """讀一個結果檔；檔案沒變就用上次讀的。"""
    base = folder()
    if base is None:
        return {}
    path = base / name
    try:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        if _cache.get(path, (None,))[0] != stamp:
            _cache[path] = (stamp, json.loads(path.read_text(encoding="utf-8")))
        return _cache[path][1]
    except (OSError, ValueError):
        return {}


def scoring(key):
    """「志願代碼|學年度」的截圖與頁碼；沒有就是 {}。"""
    year = key.rpartition("|")[2]
    return _read(f"scoring_{year}.json").get(key) or {}


def tips():
    """{學年度: {對應鍵: 備審提醒}}，格式和 portfolio_tips_<年>_skill.json 相同。"""
    base = folder()
    if base is None or not base.is_dir():
        return {}
    return {int(path.stem.split("_")[1]): _read(path.name) for path in base.glob("tips_*.json")}


def limits(year):
    """{簡章網址: {"pdf_url", "found": [原文]}}；自動找到、還沒有人核對的報名限制。"""
    return _read(f"limits_{year}.json")


def image_path(name):
    base = folder()
    path = base / "img" / name if base and IMAGE_NAME.fullmatch(name) else None
    return path if path and path.is_file() else None


def image_url(source):
    """截圖的網址：程式附的在 static，一鍵更新做的從 instance 送出。source 是 official_scoring() 的結果。"""
    from flask import url_for
    if source.get("generated"):
        return url_for("main.prospectus_image", name=source["image"])
    return url_for("static", filename=source["image"])


# ---------- 寫 ----------

def _save(name, data):
    path = folder() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    draft.replace(path)                 # 寫到一半中斷，舊的檔案還是好的


def _job_row(program):
    return {"code": program.program_code, "year": program.admission_year, "school": program.school_name,
            "department": program.department_name, "category": program.admission_category or "",
            "url": forms_agent.brochure_url(program) or "", "note": program.source_note or "", "extra": "",
            "items": [[item.source_item_name, int(item.weight_percent)] for item in program.items
                      if item.weight_percent is not None]}


def _run_worker(job, worker=WORKER):
    """讀 PDF 的元件不能好幾條執行緒同時用（會卡死），所以放到獨立的小程序裡做。"""
    path = Path(job["images"]).parent / "job.json"
    path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, "-X", "utf8", "-W", "ignore", str(worker), "--job", str(path)],
                          capture_output=True, timeout=JOB_SECONDS, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise ValueError("簡章讀不出來（檔案損壞或格式不支援）")
    return json.loads(path.with_suffix(".out.json").read_text(encoding="utf-8"))


def _needs_work(program, done):
    """程式附的已經有截圖就不重做；自動做過、簡章網址也沒變的不重做。"""
    from app.services import prospectus_scoring
    key = f"{program.program_code}|{program.admission_year}"
    if (prospectus_scoring.bundled(key) or {}).get("image"):
        return False
    return not (done.get(key) and done[key].get("asked_url") == forms_agent.brochure_url(program))


def _skill_tips(year, brochure, rows):
    """聯招會技優甄審簡章 → 各校系的備審提醒；「要交什麼」「配分」優先用系統裡核准過的內容。"""
    from scripts import build_portfolio_tips as builder
    text = "".join(f"\n===== 第 {number} 頁 =====\n{page}" for number, page in enumerate(brochure["pages"], 1))
    checked = {}
    for program in rows:
        notes = [note for note in program.highlights or [] if not note.get("pending")]
        checked[builder.key_of(program.school_name, program.department_name, program.admission_category)] = builder.checked_entry(
            [f"{item.source_item_name} {item.weight_percent}%" for item in program.items], notes)
    title = f"{year} 學年度科技校院二年制技優保送及甄審入學招生簡章（聯招會）"
    found = builder.build(text.replace("\r\n", "\n").replace("\r", "\n"), checked,
                          (title, brochure["url"], datetime.now().date().isoformat()))
    return {key: entry for key, entry in found.items() if key in checked and entry["tips"]}


def refresh(year, fetch=None, stopped=lambda: False):
    """做一整年。每做完一本簡章就存一次，中途停掉前面的還在。回傳給管理員看的統計。"""
    if folder() is None:
        raise ValueError("沒有設定存檔的資料夾")
    fetch = fetch or forms_agent.base.fetch_url
    groups = OrderedDict()
    # 已核准的先做：學生現在就看得到
    for program in sorted(AdmissionProgram.query.filter_by(admission_year=year).filter(
            AdmissionProgram.status.in_(["published", "candidate"])).all(), key=lambda row: (row.status != "published", row.id)):
        groups.setdefault(forms_agent.brochure_url(program), []).append(program.id)
    done = dict(_read(f"scoring_{year}.json"))
    result = {"images": 0, "kept": 0, "tips": 0, "limits": 0, "unsure": [], "failed": [], "no_url": len(groups.pop(None, []))}
    for url, ids in groups.items():
        if stopped():
            break
        rows = [program for program in (db.session.get(AdmissionProgram, number) for number in ids) if program]
        todo = [program for program in rows if _needs_work(program, done)]
        skill = [program for program in rows if forms_agent.channel_of(program) == "skill"]
        tips_todo = bool(skill) and year not in _bundled_tip_years()
        limits_todo = url not in limits(year) and not application_limits.already_read(url, year) and any(
            not application_limits.checked(program) for program in rows)
        result["kept"] += len(rows) - len(todo)
        if not todo and not tips_todo and not limits_todo:
            continue
        schools = "、".join(sorted({program.school_name for program in rows})[:3])
        try:
            brochure = forms_agent.load_brochure(url, year, fetch)
            if limits_todo:
                result["limits"] += _find_limits(year, url, brochure)
            if todo:
                _screenshots(year, url, brochure, todo, done, result)
            if tips_todo:
                found = _skill_tips(year, brochure, skill)
                if found:
                    _save(f"tips_{year}.json", {**_read(f"tips_{year}.json"), **found})
                    result["tips"] += len(found)
        except Exception as exc:        # 一本簡章打不開，不影響其他學校；原因列給管理員看
            db.session.rollback()
            result["failed"].append(f"{schools}：{str(exc)[:80] or type(exc).__name__}")
        db.session.expunge_all()        # 一整年有兩千多筆，做完一本就放掉
    return result


def _bundled_tip_years():
    from app.content import portfolio_tips
    return set(portfolio_tips.bundled_years())


def _find_limits(year, url, brochure):
    """報名限制的原文與截圖；回傳找到幾條。"""
    base = folder()
    (base / "img").mkdir(parents=True, exist_ok=True)
    (base / "pdf").mkdir(exist_ok=True)
    name = hashlib.sha256(f"{url}|{year}".encode()).hexdigest()[:12]
    pdf = base / "pdf" / f"limit_{name}.pdf"
    pdf.write_bytes(brochure["content"])
    try:
        found = _run_worker({"pdf": str(pdf), "images": str(base / "img"), "name": name}, LIMIT_WORKER)
    finally:
        pdf.unlink(missing_ok=True)     # 自己剛下載的暫存檔
    _save(f"limits_{year}.json", {**limits(year), url: {"pdf_url": brochure["url"], "found": found,
                                                       "checked_at": datetime.now().date().isoformat()}})
    return len(found)


def _screenshots(year, url, brochure, todo, done, result):
    base = folder()
    (base / "img").mkdir(parents=True, exist_ok=True)
    (base / "pdf").mkdir(exist_ok=True)
    pdf = base / "pdf" / f"{hashlib.sha256(brochure['content']).hexdigest()[:16]}.pdf"
    pdf.write_bytes(brochure["content"])
    jobs = [_job_row(program) for program in todo]
    entries = _run_worker({"pdf": str(pdf), "cache": str(base / "pdf"), "images": str(base / "img"), "programs": jobs})
    today = datetime.now().date().isoformat()
    for key, entry in entries.items():
        # 12-17 抽看實際結果：「medium」常截到別的系或名額表，不能用；技優簡章那一頁印著志願代碼（才讀得到名額）就可靠
        sure = entry["image"] and (entry["confidence"] == "high" or (entry["confidence"] == "medium" and entry.get("quota")))
        if sure:
            result["images"] += 1
        else:
            result["unsure"].append(f"{entry['school']}{entry['department']}")
            if entry["image"]:          # 剛做出來但對不準的圖不留
                (base / "img" / Path(entry["image"]).name).unlink(missing_ok=True)
        done[key] = {"school": entry["school"], "department": entry["department"], "pdf_url": brochure["url"], "asked_url": url,
                     "page": entry["page"] if sure else None, "printed_page": entry["printed_page"] if sure else "",
                     "image": Path(entry["image"]).name if sure else None, "confidence": entry["confidence"],
                     "weights_match": entry["weights_match"] if sure else None, "note": "", "check_note": entry["note"],
                     "quota": entry.get("quota") if sure else None, "checked_at": today, "generated": True}
    _save(f"scoring_{year}.json", done)
    pdf.unlink(missing_ok=True)         # 自己剛下載的暫存檔；文字位置另外留著，重做不用再辨識


def summary(result):
    text = f"新做 {result['images']} 張截圖、{result['tips']} 個校系的備審提醒；原本就有的 {result['kept']} 個沒有重做"
    if result["limits"]:
        text += f"。找到 {result['limits']} 條報名限制的原文，請對照簡章"
    if result["unsure"]:
        text += f"。{len(result['unsure'])} 個對不準，沒有顯示給學生，請對照簡章：{'、'.join(result['unsure'][:5])}" + (
            "等" if len(result["unsure"]) > 5 else "")
    if result["failed"]:
        text += f"。{len(result['failed'])} 本簡章打不開：{'；'.join(result['failed'][:3])}"
    if result["no_url"]:
        text += f"。{result['no_url']} 個校系沒有簡章網址"
    return text
