"""Agent 組織圖的「派去查」：管理員勾一個、幾個或全部 Agent，系統排成一列，一個查完再換下一個。

這裡不寫任何「怎麼查」，只呼叫每個 Agent 原本就有的啟動程式；查到的結果也照原本的規則，存成候選等管理員核准。
一次只查一個：避免好幾個同時用 AI，把額度一下子用完。

要多一個能派的 Agent：在 AGENTS 加一列（名稱、要不要用 AI、查完去哪一頁看），再寫一個 _run_xxx 放進 RUNNERS。
"""

import threading
from datetime import datetime, timedelta, timezone

from flask import current_app

from app.extensions import db
from app.models import AgentTask, User
from app.services import admission_channel_agents as channel_agents
from app.services import admission_forms_agent as forms_agent
from app.services import ai_gateway, audit_service

TASK_TYPE = "agent_dispatch"
WAITING, RUNNING, DONE, FAILED, SKIPPED = "waiting", "running", "done", "failed", "skipped"
STATE_LABELS = {WAITING: "排隊中", RUNNING: "正在查", DONE: "查完了", FAILED: "沒查成", SKIPPED: "這次沒查"}

# 可以派的 Agent。ai：會不會用到 AI 額度；endpoint、anchor：查完去哪一頁看結果
AGENTS = {
    **{config["skill"]: {"label": config["label"], "ai": True, "endpoint": "admin.agent_home", "anchor": "channel-agents", "channel": key}
       for key, config in channel_agents.CHANNELS.items()},
    "required-forms-agent": {"label": "找指定表件", "ai": True, "endpoint": "admin.agent_home", "anchor": "school-forms"},
    "agent-patrol": {"label": "官方來源巡查", "ai": True, "endpoint": "admin.agent_home", "anchor": None},
    "curriculum-agent": {"label": "修業科目表", "ai": False, "endpoint": "admin.curriculum_home", "anchor": None},
    "form-source-agent": {"label": "學校表單", "ai": False, "endpoint": None, "anchor": None},
}

_stop = set()  # 管理員按了「查完這個就停」的派工編號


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


def _run_channel(key, admin, year):
    channel = AGENTS[key]["channel"]
    task = channel_agents.start(admin, channel, year)
    if task is None:
        raise NotRun("這個 Agent 已經在別的地方查了，等它做完")
    task_id = task.id
    _wait_for(f"admission-{channel}-{task_id}")
    result = _finished(task_id)
    if result.get("stopped"):
        raise OutOfCredit(f"查了一部分就停了：{result['stopped']}")
    return f"查了 {result.get('done', 0)} 所學校，找到 {result.get('programs', 0)} 個科系，新增 {result.get('added', 0)} 個候選"


def _run_forms(_key, admin, year):
    if year not in forms_agent.available_years():
        raise NotRun(f"系統裡還沒有 {year} 學年度的校系，要先查招生管道")
    task = forms_agent.start(admin, year)
    if task is None:
        raise NotRun("這個 Agent 已經在別的地方查了，等它做完")
    task_id = task.id
    _wait_for(f"admission-forms-{task_id}")
    result = _finished(task_id)
    if result.get("stopped"):
        raise OutOfCredit(f"查了一部分就停了：{result['stopped']}")
    added = sum(row.get("added", 0) for row in result.get("brochures") or [])
    return f"讀了 {result.get('done', 0)} 本簡章，新增 {added} 張待核准的表件"


def _run_patrol(_key, admin, _year):
    from app.services.agent_patrol import run_patrol
    return run_patrol(admin)["summary"]


def _run_curriculum(_key, admin, _year):
    from app.services import curriculum_agent_service
    outcome = curriculum_agent_service.check_updates(admin)
    text = f"新的候選版本 {len(outcome['created'])} 份、沒有變動 {len(outcome['unchanged'])} 份"
    problems = len(outcome["failed"]) + len(outcome["errors"])
    return text + (f"、有問題 {problems} 份" if problems else "")


def _run_form_source(_key, admin, _year):
    from app.services import form_source_agent
    result = form_source_agent.sync(admin)
    audit_service.record(admin, "form.agent_sync", detail={"new": len(result["new"]), "updated": len(result["updated"]),
                                                            "errors": len(result["errors"])})
    db.session.commit()
    text = f"新表單 {len(result['new'])} 張（等科辦核准）、有更新 {len(result['updated'])} 張、沒有變動 {result['unchanged']} 張"
    return text + (f"、有問題 {len(result['errors'])} 張" if result["errors"] else "")


class OutOfCredit(Exception):
    """AI 額度用完：後面要用 AI 的都不再跑，不要一直試。"""


RUNNERS = {**{config["skill"]: _run_channel for config in channel_agents.CHANNELS.values()},
           "required-forms-agent": _run_forms, "agent-patrol": _run_patrol,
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
def view(task):
    """給畫面用：每個 Agent 現在的狀態。"""
    if task is None:
        return None
    data = task.result_json or {}
    items = [{**item, "label": AGENTS[item["key"]]["label"], "state_label": STATE_LABELS[item["state"]]}
             for item in data.get("items", []) if item["key"] in AGENTS]
    return {"id": task.id, "running": task.status == "running", "stopping": task.id in _stop, "year": data.get("year"),
            "items": items, "finished": sum(1 for item in items if item["state"] not in (WAITING, RUNNING)), "total": len(items)}


def stop(task):
    """正在查的那一個會做完（中途切斷會留下半套資料），後面的不再查。"""
    _stop.add(task.id)


def _work(task_id, admin_id, year):
    broke = ""

    def update(key, state, note=""):
        task = db.session.get(AgentTask, task_id)
        task.result_json = {**task.result_json, "items": [
            {**item, "state": state, "note": note} if item["key"] == key else item for item in task.result_json["items"]]}
        db.session.commit()

    for key in [item["key"] for item in db.session.get(AgentTask, task_id).result_json["items"]]:
        uses_ai = AGENTS[key]["ai"]
        if task_id in _stop:
            update(key, SKIPPED, "你按了停止")
            continue
        if uses_ai and broke:
            update(key, SKIPPED, "AI 額度用完，沒有再查")
            continue
        if uses_ai and not ai_gateway.ready("admission_agent"):
            update(key, SKIPPED, "AI 沒有開啟，請先到「AI 設定」啟用")
            continue
        update(key, RUNNING)
        try:
            note = RUNNERS[key](key, db.session.get(User, admin_id), year)
            update(key, DONE, note)
        except NotRun as reason:
            db.session.rollback()
            update(key, SKIPPED, str(reason))
        except OutOfCredit as reason:
            db.session.rollback()
            broke = str(reason)
            update(key, FAILED, broke[:300])
        except Exception as exc:  # 一個 Agent 壞掉，不能連累後面的；原因留給管理員看
            db.session.rollback()
            current_app.logger.exception("派工失敗：%s", key)
            update(key, FAILED, str(exc)[:300] or type(exc).__name__)
    task = db.session.get(AgentTask, task_id)
    task.status, task.finished_at = "succeeded", datetime.now(timezone.utc)
    db.session.commit()
    _stop.discard(task_id)


_lock = threading.Lock()


# 讀寫的資料表：AI 代理工作、操作稽核紀錄
# 功能 A-07｜共用程式
def start(admin, keys, year):
    """把勾到的 Agent 排成一列，在背景一個一個查。已經有一批在跑就回傳 None。"""
    chosen = [key for key in AGENTS if key in set(keys)]  # 照 AGENTS 的順序：先查校系，才找得到指定表件
    if not chosen:
        raise ValueError("還沒有勾選 Agent")
    with _lock:
        if running():
            return None
        task = AgentTask(task_type=TASK_TYPE, requester_id=admin.id, target_id=year, status="running",
                         started_at=datetime.now(timezone.utc),
                         result_json={"year": year, "items": [{"key": key, "state": WAITING, "note": ""} for key in chosen]})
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
