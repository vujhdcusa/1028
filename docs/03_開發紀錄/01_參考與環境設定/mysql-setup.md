# MySQL 設定筆記

> **2026-12-23 註記：這是 2026-09-15 的設定筆記，內容已過時，不要照做。**
> - 本機現在用 XAMPP 的 3306 連接埠（見 `.env.example`），不是下面寫的 3307。
> - `scripts/init_db.py` 現在會建出全部 81 張資料表，不是 6 張；而且它不會標記資料庫遷移版本，之後再執行 `flask db upgrade` 會因為資料表已存在而失敗。
> - 最新的結構版本是 `k20261216a01`；下面寫的 `52b9ba9ea108` 是 66 個版本裡的第一個。
> - 第一次安裝請照 `docs/05_交接與專案管理/安裝說明_給接手學校_2026-11-26.md`；既有資料庫升級請照 `docs/05_交接與專案管理/正式MySQL資料庫遷移步驟_2026-11-30.md`（先看它最上面的註記）。

日期：2026-09-15

## 目前系統設定狀態 (已完成)

已成功完成 MySQL Server 8.0 資料庫環境設定與初始化：

- **服務連接埠**：`127.0.0.1:3307`
- **資料庫名稱**：`smart_learning_portfolio`
- **專用帳號**：`smart_learning_app`
- **驗證方式**：`mysql_native_password`
- **連線測試**：使用 `scripts/check_db.py` 通過驗證。
- **資料表建置**：已透過 `scripts/init_db.py` 建立 `users`, `student_profiles`, `portfolios`, `portfolio_evidence`, `agent_tasks`, `audit_logs` 資料表與預設管理者帳號 (`admin`)。

`.env` 設定範例：

```env
DB_HOST=127.0.0.1
DB_PORT=3307
DB_NAME=smart_learning_portfolio
DB_USER=smart_learning_app
DB_PASSWORD=change-this-password
```

---

## 新環境建立指南與初始化步驟

新環境開發生效步驟：

1. 先確認你知道 MySQL root 密碼，開啟 PowerShell：

```powershell
& "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -h 127.0.0.1 -P 3307 -u root -p
```

2. 建立專案資料庫與專用帳號：

```sql
CREATE DATABASE IF NOT EXISTS smart_learning_portfolio
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'smart_learning_app'@'localhost'
  IDENTIFIED BY 'change-this-password';

GRANT ALL PRIVILEGES ON smart_learning_portfolio.*
  TO 'smart_learning_app'@'localhost';

FLUSH PRIVILEGES;
exit;
```

3. 執行 Python 初始化腳本建立資料表及初始化預設帳號：

```powershell
python scripts/init_db.py
```

> **注意**：預設管理者帳號之密碼可於 `.env` 中設定 `ADMIN_DEFAULT_PASSWORD`，初次初始化後請務必修改密碼。

---

## 歷史紀錄與問題排查 (Troubleshooting)

### 偵測到的 MySQL 環境
```text
MySQL Server 8.0: C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe
MySQL Server 8.4: C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe
XAMPP MariaDB: D:\xampp\mysql\bin\mysql.exe
```

### 常見連線錯誤與判斷方式

1. **`Access denied for user 'root'@'localhost'`**
   - 代表 MySQL 服務正常，但 `root` 無密碼或密碼錯誤。建議不要讓 Flask 直接用 `root`，改用專用帳號 `smart_learning_app`。

2. **`Can't connect to MySQL server`**
   - 請檢查 MySQL 服務 (`MySQL80`) 是否執行，以及 Port 是否設定為 `3307`。

3. **`caching_sha2_password` 驗證錯誤**
   - 若連線提示缺少 `cryptography` 套件，可將專案帳號驗證方式改為 `mysql_native_password`。

---

## 資料庫版本更新（Migration）

本專案已啟用 Flask-Migrate。新增教師審查意見功能後，須將 migration 套用到既有資料庫，才會建立 `teacher_review_feedback` 資料表。

執行前請確認：

- `.env` 的 `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER`、`DB_PASSWORD` 指向正確的開發資料庫。
- 原有核心資料表已完成初始化，特別是 `users` 與 `portfolio_submissions`。
- 先備份資料庫，避免在錯誤環境執行更新。

在 `D:\democase\ai` 執行：

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app db current
.\.venv\Scripts\python.exe -m flask --app app:create_app db upgrade
.\.venv\Scripts\python.exe -m flask --app app:create_app db current
```

目前版本 `52b9ba9ea108` 只會新增 `teacher_review_feedback` 與兩個查詢索引，不會修改既有送件資料。

若必須回復上一版，且確認不需要保留已輸入的教師意見，才可執行：

```powershell
.\.venv\Scripts\python.exe -m flask --app app:create_app db downgrade -1
```

> `downgrade` 會移除教師意見資料表與其中內容；正式環境請先備份再操作。
