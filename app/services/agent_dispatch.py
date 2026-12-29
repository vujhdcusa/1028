"""Agent 組織圖的「派去查」：管理員勾一個、幾個或全部 Agent，系統排成一列，一個查完再換下一個。

這裡不寫任何「怎麼查」，只呼叫每個 Agent 原本就有的啟動程式；查到的結果也照原本的規則，存成候選等管理員核准。
一次只查一個：避免好幾個同時用 AI，把額度一下子用完。

要多一個能派的 Agent：在 AGENTS 加一列（名稱、要不要用 AI、查完去哪一頁看），再寫一個 _run_xxx 放進 RUNNERS。
"""

import json
import re
import threading
from datetime import datetime, timedelta, timezone

from flask import current_app, has_request_context, url_for

from app.extensions import db
from app.models import AdmissionProgram, AgentTask, SystemSetting, User
from app.services import admission_channel_agents as channel_agents
from app.services import admission_forms_agent as forms_agent
from app.services import agent_trial, ai_gateway, audit_service

TASK_TYPE = "agent_dispatch"
WAITING, RUNNING, DONE, FAILED, SKIPPED = "waiting", "running", "done", "failed", "skipped"
STATE_LABELS = {WAITING: "排隊中", RUNNING: "正在查", DONE: "查完了", FAILED: "沒查成", SKIPPED: "這次沒查"}
TRIAL_LABELS = {WAITING: "排隊中", RUNNING: "正在試做", DONE: "試做成功", FAILED: "沒做成", SKIPPED: "這次沒做"}

# 可以派的 Agent。ai：會不會用到 AI 額度；endpoint、anchor：查完去哪一頁看結果
AGENTS = {
    **{config["skill"]: {"label": config["label"], "ai": True, "endpoint": "admin.agent_home", "anchor": "channel-agents", "channel": key,
                         "fields": ("year", "schools")}
       for key, config in channel_agents.CHANNELS.items()},
    "required-forms-agent": {"label": "找指定表件", "ai": True, "endpoint": "admin.agent_home", "anchor": "school-forms",
                             "fields": ("year", "channel")},
    # 12-17 使用者：截圖和備審提醒也要能一鍵更新。排在校系後面：要先有校系才知道截哪一頁
    "prospectus-pages-agent": {"label": "簡章截圖、備審提醒與報名限制", "ai": False, "endpoint": "admin.year_data_page", "anchor": "school-year",
                               "fields": ("year",)},
    "agent-patrol": {"label": "官方來源巡查", "ai": True, "endpoint": "admin.agent_home", "anchor": None, "fields": ()},
    "curriculum-agent": {"label": "修業科目表", "ai": False, "endpoint": "admin.curriculum_home", "anchor": None, "fields": ("years",)},
    "form-source-agent": {"label": "學校表單", "ai": False, "endpoint": None, "anchor": None, "fields": ("sources",)},
}



# 功能 A-07｜共用程式
def agent(key):
    """一個可以派的 Agent 的設定；沒有這個代號回傳 None。上面 AGENTS 是去官方網站查資料的，
    其他三排的小助手在 agent_trial.TRIALS：派出去是用假資料試做一次。"""
    return AGENTS.get(key) or agent_trial.TRIALS.get(key)


def feature_of(key):
    """這個 Agent 看「AI 總覽」的哪一個開關。"""
    return key if key in agent_trial.TRIALS else "admission_agent"


# ---------- 查詢條件：每個 Agent 自己一份，存在系統設定，下次派工照用 ----------
CONDITION_PREFIX = "agent_condition_"   # system_settings 的鍵；值是一小段 JSON，空的代表「全部都查」
MAX_SCHOOLS = 8


def school_years(newest):
    """學年度選單：跟著日期自動往後長（newest 是下一屆招生的學年度），不寫死。"""
    from app.services import admission_year
    return sorted({*range(newest + 1, newest - 6, -1), *admission_year.extra_years()}, reverse=True)


OLDEST_YEAR = 100       # 民國學年度，再早的簡章學校網站多半沒有；要改可以填的範圍就改這裡


def year_range(newest):
    """組織圖上學年度可以填的範圍（最早, 最晚）；最晚是下一屆的再下一年，更後面的簡章還沒公布。"""
    from app.services import admission_year
    return OLDEST_YEAR, max(newest + 1, *admission_year.extra_years(), 0)


def year_problem(year, newest):
    """填的學年度不能用時，回傳給管理員看的說明；可以用回傳 None。"""
    low, high = year_range(newest)
    return None if year is not None and low <= year <= high else f"學年度請填 {low}～{high} 的民國年"


def entry_years(newest):
    """修業科目表的入學年度：從目前在學最早的一屆到今年入學的這一屆。"""
    from app.services.curriculum_agent_service import MIN_YEAR
    return list(range(MIN_YEAR, newest))


def form_sources():
    from app.services.form_source_agent import SOURCES
    return [(source.key, f"{source.office}「{source.category}」") for source in SOURCES]


def known_schools():
    """填學校時的提示清單：系統裡已經有的學校；清單外的也可以填，Agent 會去官方名單比對。"""
    return sorted({name for (name,) in db.session.query(AdmissionProgram.school_name).distinct() if name})


# 讀寫的資料表：系統設定
# 功能 A-07｜共用程式
def condition(key):
    row = SystemSetting.query.filter_by(key=CONDITION_PREFIX + key).first()
    try:
        value = json.loads(row.value) if row else {}
    except ValueError:
        return {}
    return {name: value[name] for name in agent(key)["fields"] if value.get(name)} if isinstance(value, dict) else {}


def clean_condition(key, form, newest):
    """把畫面送來的條件檢查過；不合的丟 ValueError，文字直接給管理員看。"""
    fields, result = AGENTS[key]["fields"], {}
    if "year" in fields and form.get("year"):
        year = form.get("year", type=int)
        if year_problem(year, newest):
            raise ValueError(year_problem(year, newest))
        result["year"] = year
    if "schools" in fields:
        names = list(dict.fromkeys(name.strip() for name in re.split(r"[、，,;；\n]+", form.get("schools") or "") if name.strip()))
        if len(names) > MAX_SCHOOLS or any(len(name) > 25 for name in names):
            raise ValueError(f"學校最多填 {MAX_SCHOOLS} 間，每間寫完整校名，用頓號隔開；要查更多就留空白查全部")
        if names:
            result["schools"] = names
    if "channel" in fields and form.get("channel"):
        if form["channel"] not in channel_agents.CHANNELS:
            raise ValueError("請從清單選招生管道")
        result["channel"] = form["channel"]
    if "years" in fields:
        options = entry_years(newest)
        years = sorted({year for year in form.getlist("years", type=int) if year in options})
        if years and years != options:      # 全勾和全不勾一樣，都是「全部」；這樣明年多一屆時會自動包含
            result["years"] = years
    if "sources" in fields:
        options = [name for name, _label in form_sources()]
        chosen = [name for name in options if name in form.getlist("sources")]
        if chosen and chosen != options:
            result["sources"] = chosen
    return result


# 讀寫的資料表：系統設定、操作稽核紀錄
# 功能 A-07｜共用程式
def save_condition(key, value, admin):
    """存這個 Agent 的條件；呼叫端負責 commit。"""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(text) > 255:
        raise ValueError("條件太長了，請少填幾間學校")
    row = SystemSetting.query.filter_by(key=CONDITION_PREFIX + key).first()
    if row:
        row.value, row.updated_by_id = text, admin.id
    else:
        db.session.add(SystemSetting(key=CONDITION_PREFIX + key, value=text, updated_by_id=admin.id))
    audit_service.record(admin, "agent.condition", "system_setting", detail={"agent": key, "condition": value})


def describe(key, value, year=None):
    """一句話說這次查什麼，例如「115 學年度、只查國立臺北商業大學」。year：沒有自己設年度時用的那一年。"""
    if key in agent_trial.TRIALS:
        return "用假資料試做" if "假資料" in agent_trial.TRIALS[key]["does"] else "試做一次"
    fields, parts = AGENTS[key]["fields"], []
    if "year" in fields and (value.get("year") or year):
        parts.append(f"{value.get('year') or year} 學年度")
    if "schools" in fields:
        parts.append(f"只查{'、'.join(value['schools'])}" if value.get("schools") else "全部學校")
    if "channel" in fields:
        parts.append(f"只查{channel_agents.CHANNELS[value['channel']]['label']}" if value.get("channel") else "全部招生管道")
    if "years" in fields:
        parts.append(f"只查 {'、'.join(map(str, value['years']))} 入學" if value.get("years") else "全部入學年度")
    if "sources" in fields:
        labels = dict(form_sources())
        parts.append(f"只查{'、'.join(labels.get(name, name) for name in value['sources'])}" if value.get("sources") else "全部來源網頁")
    return "、".join(parts)


_stop = set()  # 管理員按了「查完這個就停」的派工編號
_live = []     # 正在查的那一個 Agent 目前做到哪（一次只查一個，所以一份就夠）；查完存進派工紀錄
KEEP_LINES = 12


def say(text):
    """Agent 每做一步就寫一行，畫面每 3 秒來拿，管理員才知道沒有當掉。"""
    _live.append(str(text)[:120])
    del _live[:-40]


class NotRun(Exception):
    """這個 Agent 這次不能查（不是查壞了），原因寫給管理員看。"""


def _wait_for(thread_name):
    """原本的啟動程式會自己開一條背景執行緒；等它做完，下一個 Agent 才開始。"""
    for thread in threading.enumerate():
        if thread.name == thread_name:
            thread.join()


def _finished(task_id):
    db.session.expire_all()
    task = db.session.get(AgentTask, task_id)
    if task.status != "succeeded":
        raise RuntimeError(task.error_message or "執行中斷")
    return task.result_json or {}


def _one_channel(channel, admin, year, school):
    task = channel_agents.start(admin, channel, year, school)
    if task is None:
        raise NotRun("這個 Agent 已經在別的地方查了，等它做完")
    task_id = task.id
    _wait_for(f"admission-{channel}-{task_id}")
    result = _finished(task_id)
    if result.get("stopped"):
        raise OutOfCredit(f"查了一部分就停了：{result['stopped']}")
    return result


def _run_channel(key, admin, year, value):
    channel, total, problems = AGENTS[key]["channel"], {"done": 0, "programs": 0, "added": 0}, []
    admin_id = admin.id
    for school in value.get("schools") or [None]:
        channel_agents.REPORT[channel] = say
        try:
            result = _one_channel(channel, db.session.get(User, admin_id), year, school)
        except RuntimeError as exc:     # 有指定學校時，一間查不到不影響其他間
            if school is None:
                raise
            problems.append(f"{school}：{exc}")
            continue
        finally:
            channel_agents.REPORT.pop(channel, None)
        for name in total:
            total[name] += result.get(name, 0)
    if problems and not total["done"]:
        raise RuntimeError("；".join(problems))
    text = f"查了 {total['done']} 所學校，找到 {total['programs']} 個科系，新增 {total['added']} 個候選"
    return text + (f"。沒查成：{'；'.join(problems)}" if problems else "")


def _run_forms(_key, admin, year, value):
    if year not in forms_agent.available_years():
        raise NotRun(f"系統裡還沒有 {year} 學年度的校系，要先查招生管道")
    task = forms_agent.start(admin, year, value.get("channel"))
    if task is None:
        raise NotRun("這個 Agent 已經在別的地方查了，等它做完")
    task_id = task.id
    _wait_for(f"admission-forms-{task_id}")
    result = _finished(task_id)
    if result.get("stopped"):
        raise OutOfCredit(f"查了一部分就停了：{result['stopped']}")
    added = sum(row.get("added", 0) for row in result.get("brochures") or [])
    return f"讀了 {result.get('done', 0)} 本簡章，新增 {added} 張待核准的表件"


def _run_pages(_key, _admin, year, _value):
    from app.services import prospectus_pages
    if year not in forms_agent.available_years():
        raise NotRun(f"系統裡還沒有 {year} 學年度的校系，要先查招生管道")
    return prospectus_pages.summary(prospectus_pages.refresh(year, stopped=lambda: bool(_stop)))


def _run_patrol(_key, admin, _year, _value):
    from app.services.agent_patrol import run_patrol
    return run_patrol(admin)["summary"]


def _run_curriculum(_key, admin, _year, value):
    from app.services import curriculum_agent_service
    outcome = curriculum_agent_service.check_updates(admin, years=value.get("years"))
    text = f"新的候選版本 {len(outcome['created'])} 份、沒有變動 {len(outcome['unchanged'])} 份"
    problems = len(outcome["failed"]) + len(outcome["errors"])
    return text + (f"、有問題 {problems} 份" if problems else "")


def _run_form_source(_key, admin, _year, value):
    from app.services import form_source_agent
    wanted = value.get("sources")
    result = form_source_agent.sync(admin, sources=[row for row in form_source_agent.current_sources() if row.key in wanted] if wanted else None)
    audit_service.record(admin, "form.agent_sync", detail={"new": len(result["new"]), "updated": len(result["updated"]),
                                                            "errors": len(result["errors"])})
    db.session.commit()
    text = f"新表單 {len(result['new'])} 張（等科辦核准）、有更新 {len(result['updated'])} 張、沒有變動 {result['unchanged']} 張"
    return text + (f"、有問題 {len(result['errors'])} 張" if result["errors"] else "")


class OutOfCredit(Exception):
    """AI 額度用完：後面要用 AI 的都不再跑，不要一直試。"""


RUNNERS = {**{config["skill"]: _run_channel for config in channel_agents.CHANNELS.values()},
           "required-forms-agent": _run_forms, "prospectus-pages-agent": _run_pages, "agent-patrol": _run_patrol,
           "curriculum-agent": _run_curriculum, "form-source-agent": _run_form_source}


def _alive(task):
    started = task.started_at
    if started and datetime.now(timezone.utc) - started.replace(tzinfo=timezone.utc) < timedelta(seconds=10):
        return True     # 剛存好紀錄、背景執行緒還沒開起來的那一瞬間
    return any(thread.name == f"agent-dispatch-{task.id}" for thread in threading.enumerate())


# 讀寫的資料表：AI 代理工作
# 功能 A-07｜共用程式
def latest():
    """最近一次派工。系統重開過的話背景工作已經不在，改記成中斷，畫面才不會一直顯示「正在查」。"""
    task = AgentTask.query.filter_by(task_type=TASK_TYPE).order_by(AgentTask.id.desc()).first()
    if task and task.status == "running" and not _alive(task):
        db.session.refresh(task)        # 剛好在這一刻做完的，以資料庫為準
        if task.status == "running":
            items = [{**item, "state": SKIPPED if item["state"] == WAITING else FAILED, "note": "系統重新啟動，中斷了"}
                     if item["state"] in (WAITING, RUNNING) else item for item in task.result_json["items"]]
            task.result_json = {**task.result_json, "items": items}
            task.status, task.finished_at = "failed", datetime.now(timezone.utc)
            db.session.commit()
    return task


def running():
    task = latest()
    return task if task and task.status == "running" else None


# 功能 A-07｜共用程式
def _link(item, year):
    """查完去哪一頁看結果；沒有頁面可看（或不是在處理網頁請求）就是空的。"""
    info = agent(item["key"])
    if not info["endpoint"] or not has_request_context():
        return ""
    extra = {"channel": info["channel"], "channel_year": (item.get("condition") or {}).get("year") or year} if info.get("channel") else {}
    return url_for(info["endpoint"], _anchor=info["anchor"], **extra)


def view(task):
    """給畫面用：每個 Agent 現在的狀態。"""
    if task is None:
        return None
    data = task.result_json or {}
    running_now = task.status == "running"
    items = [{**item, "label": agent(item["key"])["label"], "trial": item["key"] in agent_trial.TRIALS,
              "state_label": (TRIAL_LABELS if item["key"] in agent_trial.TRIALS else STATE_LABELS)[item["state"]],
              "usage_text": usage_text(item.get("usage")), "link": _link(item, data.get("year")),
              "lines": list(_live[-KEEP_LINES:]) if running_now and item["state"] == RUNNING else item.get("lines") or []}
             for item in data.get("items", []) if agent(item["key"])]
    return {"id": task.id, "running": running_now, "stopping": task.id in _stop, "year": data.get("year"),
            "items": items, "finished": sum(1 for item in items if item["state"] not in (WAITING, RUNNING)), "total": len(items),
            "summary": None if running_now else {**summary(items, task.started_at, task.finished_at),
                                                  "link": next((item["link"] for item in items if item["state"] == DONE and item["link"] and not item["trial"]), "")}}


# 功能 A-07｜共用程式
def guide(shown):
    """「查一所學校」的四步帶路：現在在第幾步、下一步按哪裡。shown 是 view() 的結果；不是只查一所時回第一步。"""
    start = {"step": 1, "school": "", "label": "", "waiting": 0, "ready": 0, "link": ""}
    items = (shown or {}).get("items") or []
    schools = ((items[0].get("condition") or {}).get("schools") or []) if len(items) == 1 else []
    channel = agent(items[0]["key"]).get("channel") if items else None
    if len(schools) != 1 or not channel:
        return start
    school, year = schools[0], (items[0].get("condition") or {}).get("year") or shown.get("year")
    rows = [row for row in AdmissionProgram.query.filter_by(school_name=school, admission_year=year)
            if forms_agent.channel_of(row) == channel]
    waiting, ready = (sum(1 for row in rows if row.status == status) for status in ("candidate", "published"))
    link = url_for("admin.programs", year=year, channel=channel, q=school) if has_request_context() else ""
    step = 2 if shown["running"] else 3 if waiting else 4 if ready else 1
    return {"step": step, "school": school, "label": AGENTS[items[0]["key"]]["label"], "waiting": waiting, "ready": ready,
            "link": link, "empty": not shown["running"] and not rows}


# 功能 A-07｜共用程式
def summary(items, started_at=None, finished_at=None):
    """這一批派工的總結：幾個查完、幾個沒查成、花多久、哪幾個要你看。只整理已經記下來的結果，不另外查。"""
    count = {state: sum(1 for item in items if item["state"] == state) for state in (DONE, FAILED, SKIPPED)}
    parts = [f"{'試做成功' if items and all(item.get('trial') for item in items) else '完成' if any(item.get('trial') for item in items) else '查完'} {count[DONE]} 個"] + [f"{label} {count[state]} 個" for state, label in ((FAILED, "沒查成"), (SKIPPED, "這次沒查")) if count[state]]
    text = f"這一批派了 {len(items)} 個：" + "、".join(parts)
    if started_at and finished_at:
        seconds = max(0, int((finished_at - started_at).total_seconds()))
        text += f"，花了 {seconds // 60} 分 {seconds % 60} 秒" if seconds >= 60 else f"，花了 {seconds} 秒"
    attention = [{"label": item["label"], "state_label": item["state_label"], "note": item.get("note") or "沒有留下原因"}
                 for item in items if item["state"] in (FAILED, SKIPPED)]
    total = {"calls": 0, "failed": 0, "chars": 0, "seconds": 0.0, "providers": {}}
    for use in (item.get("usage") for item in items):
        if not use:
            continue
        for name in ("calls", "failed", "chars", "seconds"):
            total[name] += use.get(name, 0)
        for provider, number in (use.get("providers") or {}).items():
            total["providers"][provider] = total["providers"].get(provider, 0) + number
    return {"text": text + "。", "attention": attention, "usage_text": usage_text(total), "done": count[DONE], "failed": count[FAILED], "skipped": count[SKIPPED],
            "reminder": "".join((
                "查到的都只是候選，要你核准後學生才看得到。" if any(item["state"] == DONE and not item.get("trial") for item in items) else "",
                "試做的結果只顯示在這裡，沒有存進任何學生的資料。" if any(item["state"] == DONE and item.get("trial") for item in items) else ""))}


def stop(task):
    """正在查的那一個會做完（中途切斷會留下半套資料），後面的不再查。"""
    _stop.add(task.id)


USAGE_FEATURES = ("admission_agent", "agent_patrol")     # 能派的 Agent 用到的 AI 功能代號


def usage_text(use):
    """用量寫成一句話。記的是送出去的字數，不是 token。"""
    if not use or not use.get("calls"):
        return ""
    labels = "、".join(f"{ai_gateway.PROVIDERS.get(name, {}).get('label', name)} {count} 次" for name, count in use["providers"].items())
    failed = f"，其中 {use['failed']} 次沒成功" if use.get("failed") else ""
    return f"AI 呼叫 {use['calls']} 次（{labels}）{failed}，送出約 {use['chars']:,} 字，等 AI 共 {round(use['seconds'])} 秒"


def _work(task_id, admin_id, year):
    broke = ""

    def update(key, state, note="", use=None):
        task = db.session.get(AgentTask, task_id)
        task.result_json = {**task.result_json, "items": [
            {**item, "state": state, "note": note, **({"usage": use} if use and use["calls"] else {}),
             **({"lines": _live[-KEEP_LINES:]} if state != RUNNING and _live else {})} if item["key"] == key else item
            for item in task.result_json["items"]]}
        db.session.commit()
        if state != RUNNING:
            del _live[:]     # 這個 Agent 結束了，下一個從空的開始記

    for key, value in [(item["key"], item.get("condition") or {}) for item in db.session.get(AgentTask, task_id).result_json["items"]]:
        uses_ai, trial, feature = agent(key)["ai"], key in agent_trial.TRIALS, feature_of(key)
        features = (feature,) if trial else USAGE_FEATURES
        if task_id in _stop:
            update(key, SKIPPED, "你按了停止")
            continue
        if uses_ai and broke:
            update(key, SKIPPED, "AI 額度用完，沒有再查")
            continue
        if uses_ai and not ai_gateway.ready(feature):
            update(key, SKIPPED, "AI 沒有開啟，請先到「AI 設定」啟用" if not ai_gateway.ready() else "這項功能在「AI 總覽」關掉了")
            continue
        del _live[:]
        update(key, RUNNING)
        say(f"開始{'試做' if trial else '查'}「{agent(key)['label']}」")
        before = ai_gateway.usage(features)       # 一次只查一個，前後相減就是這個 Agent 用掉的

        def used(before=before, features=features, uses_ai=uses_ai):
            return ai_gateway.usage_since(before, features) if uses_ai else None
        try:
            note = (agent_trial.run(key, say) if trial
                    else RUNNERS[key](key, db.session.get(User, admin_id), value.get("year") or year, value))
            update(key, DONE, note, used())
        except NotRun as reason:
            db.session.rollback()
            update(key, SKIPPED, str(reason), used())
        except OutOfCredit as reason:
            db.session.rollback()
            broke = str(reason)
            update(key, FAILED, broke[:300], used())
        except Exception as exc:  # 一個 Agent 壞掉，不能連累後面的；原因留給管理員看
            db.session.rollback()
            current_app.logger.exception("派工失敗：%s", key)
            update(key, FAILED, str(exc)[:300] or type(exc).__name__, used())
    task = db.session.get(AgentTask, task_id)
    task.status, task.finished_at = "succeeded", datetime.now(timezone.utc)
    db.session.commit()
    del _live[:]
    _stop.discard(task_id)


_lock = threading.Lock()


# 「一鍵更新這一年」要派的 Agent：五個招生管道、各校指定表件、簡章截圖、備審提醒與報名限制
YEAR_KEYS = tuple(key for key, agent in AGENTS.items() if "year" in agent["fields"])


# 讀寫的資料表：AI 代理工作、操作稽核紀錄
# 功能 A-07｜共用程式
def start(admin, keys, year, use_conditions=True, once=None):
    """把勾到的 Agent 排成一列，在背景一個一個查。已經有一批在跑就回傳 None。
    use_conditions=False：不套用每個 Agent 自己存的條件（一鍵更新整年時，不能被之前存的年度或學校蓋掉）。
    once：{Agent 代號: 條件}，只有這一次用，不存起來（「查這一所」用；已存的條件不會被改掉）。"""
    once = once or {}
    chosen = [key for key in (*AGENTS, *agent_trial.TRIALS) if key in set(keys)]  # 照 AGENTS 的順序：先查校系，才找得到指定表件
    if not chosen:
        raise ValueError("還沒有勾選 Agent")
    with _lock:
        if running():
            return None
        task = AgentTask(task_type=TASK_TYPE, requester_id=admin.id, target_id=year, status="running",
                         started_at=datetime.now(timezone.utc),
                         result_json={"year": year, "items": [
                             {"key": key, "state": WAITING, "note": "", "condition": value, "what": describe(key, value, year)}
                             for key, value in ((key, once[key] if key in once else condition(key) if use_conditions else {}) for key in chosen)]})
        db.session.add(task)
        db.session.flush()
        audit_service.record(admin, "agent.dispatch", "admission_year", year, detail={"agents": chosen})
        db.session.commit()
        app, task_id, admin_id = current_app._get_current_object(), task.id, admin.id

        def work():
            with app.app_context():
                try:
                    _work(task_id, admin_id, year)
                finally:
                    db.session.remove()

        threading.Thread(target=work, name=f"agent-dispatch-{task_id}", daemon=True).start()
    return task
