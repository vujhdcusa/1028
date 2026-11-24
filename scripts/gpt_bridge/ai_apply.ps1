<#
ai_apply.ps1　把 ChatGPT 回傳的修補檔套到「新的工作目錄與新分支」，再驗證。不提交、不推送、不合併，不動原本的工作目錄。
用法：powershell -NoProfile -ExecutionPolicy Bypass -File scripts\gpt_bridge\ai_apply.ps1 -Id 20261121-190000 [-Quick]
-Quick：只跑畫面檢查（約 3 分鐘）；不加則跑完整驗證（約 30 分鐘）。
#>
param([Parameter(Mandatory = $true)][string]$Id, [string]$Root = "", [switch]$Quick)
# ---------- 設定區 ----------
$bridge = "D:\democase\ai\logs\gpt-bridge"
# -----------------------------
$ErrorActionPreference = "Stop"
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
$patch = "$bridge\outbox\$Id.patch"
if (-not (Test-Path $patch)) { throw "找不到修補檔：$patch" }
$wt = Join-Path (Split-Path -Parent $Root) "ai-wt-gpt-$Id"
$branch = "gpt/$Id"
if (Test-Path $wt) { throw "工作目錄已存在，請換編號或自己清掉：$wt" }
git -C $Root worktree add -b $branch $wt HEAD | Out-Null
git -C $wt apply --check --whitespace=nowarn $patch
if ($LASTEXITCODE -ne 0) { throw "套用檢查失敗，沒有任何修改（可以自己刪掉 $wt 與分支 $branch）" }
git -C $wt apply --whitespace=nowarn $patch
"已套用到 $wt（分支 $branch），尚未提交。修改摘要："
git -C $wt diff --stat
$verify = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "$wt\scripts\verify_all.ps1", "-Name", "gpt-$Id", "-ProjectRoot", $wt)
if ($Quick) { $verify += "-SkipTests" }
& powershell @verify
"完成。結果看 D:\democase\ai\logs\verify\gpt-$Id\summary.md；要採用就自己審 diff、提交；不要的話刪掉工作目錄 $wt。"
