# 身分組與切換目前身分 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 管理員可替老師／科辦帳號加上身分組，本人可在身分組之間切換「目前身分」；並灌入高峰名單。

**Architecture:** 新表 `user_identities` 記可用身分；`users.role`／`users.job_title` 當作目前身分，切換就改這兩欄，現有權限檢查不動。查「別人是不是老師（導師）」的地方改看身分組。名單用可重複執行的 `flask seed-roster`。

**Tech Stack:** Flask 3、Flask-SQLAlchemy、Flask-Migrate、Jinja2、pytest。

**Spec:** `docs/superpowers/specs/2026-11-28-identity-groups-design.md`

**執行方式：** 專案規則（`AGENTS.md` 第 4 節）子代理只在使用者要求時才開，所以由 Claude 在本對話自己逐項做（Native）。

## Global Constraints

- 身分組只能是 `teacher` 或 `staff`；`admin`、`student` 帳號不能有身分組，也不能切換成 `admin`／`student`。
- 同一帳號同一種 `role` 只有一筆身分組。
- 只有一種身分的帳號行為完全不變。
- 「代理主任」權限同主任。
- 老師用官網公開真名，只放姓名與職稱；學生一律假名、標示「僅為測試資料」。
- 一律寫操作紀錄：`identity.add`、`identity.remove`、`identity.switch`。

## 與設計文件的差異

- 老師和科辦本來就共用同一個教職員登入頁（`PORTALS["staff"]` 收 teacher 與 staff），所以「從哪個登入頁進來就用哪個身分」不適用：登入時維持上次的目前身分，登入後用選單切換。

## Review Focus

1. 目前身分是科辦、但仍是某班導師時：學生的導師清單、導師範圍查詢仍要找得到他。→ 任務 2 測試。
2. 拿掉的身分剛好是目前身分：要自動切到剩下的身分，不能留下沒有對應身分組的目前身分。→ 任務 1 測試。
3. 偽造表單切換成 admin 或沒被給的身分：要擋下（403）。→ 任務 3 測試。
4. 舊帳號沒有身分組資料（遷移前建的、測試直接建 User）：視為只有目前身分，選單不顯示切換。→ 任務 1 測試。
5. 灌名單跑兩次：筆數不變、不覆蓋管理員已給的身分組。→ 任務 4 測試。

---

### Task 1: 資料表與身分組服務

**Files:**
- Create: `app/models/identity.py`、`app/services/identities.py`、`migrations/versions/h20261128a01_user_identities.py`
- Modify: `app/models/__init__.py`、`app/services/staff_roles.py`（`CHIEF_TITLES` 加「代理主任」）、`app/services/staff_accounts.py`（`STAFF_TITLES` 加「代理主任」；`create` 時寫一筆身分組）
- Test: `tests/test_identities.py`

**Interfaces（Produces）:**
- `UserIdentity`：`id, user_id, role, job_title, granted_by, created_at`；`UniqueConstraint(user_id, role)`
- `identities.GRANTABLE = ("teacher", "staff")`
- `identities.available(user) -> list[tuple[str, str|None]]`：(role, job_title)；沒有資料列時回傳 `[(user.role, user.job_title)]`（若 user.role 可授與）
- `identities.has_role(user, role) -> bool`
- `identities.grant(actor, user, role, job_title=None, other="") -> UserIdentity`（ValueError：不可授與、學生或管理員帳號、職稱不合法）；已有同 role 時更新職稱；第一次授與前先補目前身分那一筆
- `identities.revoke(actor, user, role)`（ValueError：最後一個）；目前身分被拿掉時切到剩下的
- `identities.switch(user, role) -> None`（ValueError：不在 available）
- `identities.teacher_ids_subquery()`：有老師身分組或目前身分是 teacher 的 user id

- [ ] 測試：`test_grant_staff_identity_to_teacher_keeps_teacher`、`test_cannot_grant_admin_or_student`、`test_cannot_grant_to_student_or_admin_account`、`test_switch_changes_current_role_and_title`、`test_switch_to_ungranted_role_rejected`、`test_revoke_current_identity_falls_back`、`test_revoke_last_identity_rejected`、`test_legacy_user_without_rows_has_single_identity`、`test_acting_chief_is_chief`、`test_staff_account_create_writes_identity`；每個動作檢查 AuditLog action。
- [ ] 跑測試確認失敗 → 實作 → `python -m pytest tests/test_identities.py -q` 全過 → 提交。

### Task 2: 查「別人是不是老師」改看身分組

**Files:**
- Modify: `app/services/teacher_scope.py`（`_advised_class_query`、`advisors_for_student`）、`app/services/class_assignment_service.py`（`add` 檢查與 `page_data` 老師清單）、`app/routes/main.py:816`（老師人數）
- Test: `tests/test_identities.py` 加測試

- [ ] 測試：`test_advisor_still_found_while_switched_to_staff`（指派導師後切到代理主任，`advisors_for_student` 仍含他、`students_for_teacher` 仍列學生）、`test_class_assignment_accepts_teacher_identity_while_staff`。
- [ ] 實作 → 跑 `tests/test_identities.py tests/test_class_assignment*.py tests/test_teacher*.py -q` → 提交。

### Task 3: 管理員畫面與切換選單

**Files:**
- Create: `app/routes/identity.py`（藍圖 `identity`）
- Modify: `app/__init__.py`（註冊藍圖）、`app/routes/admin.py` 帳號頁傳 `identities_by_user`、`app/templates/admin_accounts.html`（每列身分組：加科辦身分〔職稱下拉〕、加老師身分、拿掉）、`app/templates/partials/staff_shell.html` 帳號選單加「切換身分」表單、`app/services/audit_service.py` 標籤
- Test: `tests/test_identities.py` 加路由測試

路由：
- `POST /admin/accounts/<int:user_id>/identities`（admin；欄位 `role`、`job_title`、`job_title_other`）→ 回帳號頁
- `POST /admin/accounts/<int:user_id>/identities/<role>/remove`（admin）
- `POST /account/identity`（teacher／staff 本人；欄位 `role`）→ 導到該身分首頁

- [ ] 測試：`test_admin_grants_and_removes_identity`、`test_non_admin_cannot_grant`、`test_switch_route_redirects_to_role_dashboard`、`test_forged_switch_to_admin_forbidden`、`test_menu_shows_switch_only_with_two_identities`。
- [ ] 實作 → 跑測試 → 測試站實測截圖 → 提交。

### Task 4: 高峰名單灌入

**Files:**
- Create: `app/services/roster_seed.py`（名單資料與 `seed(today=None) -> dict` 回傳各類筆數）
- Modify: `app/__init__.py` 註冊 `flask seed-roster`；`scripts/run_demo.py` 建完示範資料後呼叫 `seed`
- Test: `tests/test_roster_seed.py`

內容：老師 20（帳號 `t_01`～`t_20`、真名、只有老師身分組）；科助蘇渝婷（`staff_01`、科辦：科助）；學生依條件文件（10 班 × 36、學號序號 910 起、入學年度 111～115、延畢 6 位 110 學年不掛班、轉學生 10 位插班專二專三）；假名用固定亂數種子；密碼 `demo1234`。

- [ ] 測試：`test_seed_counts`（老師 20、科辦 1、學生 376、延畢 6 無班級、轉學 10）、`test_seed_twice_no_duplicates`、`test_seed_keeps_admin_granted_identities`、`test_students_marked_test_data`。
- [ ] 實作 → 跑測試 → 提交。

### Task 5: 收尾

- [ ] 完整測試 `python -m pytest -q`（背景執行）。
- [ ] 開發日誌、現況一頁2、待辦試算表、資料庫設計說明表數（76）註記。
- [ ] 提交；不推送、不合併，回報使用者。
