<#
ai_pack.ps1　把一個小任務打包成可以貼到 ChatGPT 的提示詞，丟進收件匣 inbox（之後由 gpt_watch.ps1 自動貼上）。
用法：
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\gpt_bridge\ai_pack.ps1 -Task "把 X 頁的按鈕加高到 44px" -Files app\templates\x.html,app\static\css\y.css
安全：禁止打包 .env、金鑰、資料庫、instance、上傳檔、logs；內容掃到金鑰樣式就拒絕；總量上限 80 KB。
輸出：<記錄資料夾>\gpt-bridge\inbox\<編號>.md
#>
param(
    [Parameter(Mandatory = $true)][string]$Task,
    [Parameter(Mandatory = $true)][string[]]$Files,
    [string]$Name = (Get-Date -Format "yyyyMMdd-HHmmss"),
    [string]$Root = "",
    [int]$MaxKB = 80
)
# ---------- 設定區 ----------
$bridge = "D:\democase\ai\logs\gpt-bridge"
# -----------------------------
$ErrorActionPreference = "Stop"
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
New-Item -ItemType Directory -Force -Path "$bridge\inbox", "$bridge\sent", "$bridge\outbox" | Out-Null

$blockedPath = '(^|[\\/])(\.env|instance|uploads|logs|\.git|node_modules|\.venv)([\\/]|$)|\.(db|sqlite|pem|key|pfx)$|secret|credential'
$secretText = 'AIza[0-9A-Za-z_\-]{20,}|GOCSPX-|AQ\.Ab[0-9A-Za-z_\-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?i)(api[_-]?key|secret|password|token)\s*[=:]\s*[''"]?[A-Za-z0-9_\-]{16,}'

$fence = '```'
$parts = @()
$total = 0
foreach ($f in $Files) {
    $rel = $f.Replace('/', '\').TrimStart('\')
    if ($rel -match $blockedPath) { throw "拒絕打包（可能含金鑰或個資）：$rel" }
    $full = Join-Path $Root $rel
    if (-not (Test-Path $full)) { throw "找不到檔案：$rel" }
    $text = [IO.File]::ReadAllText($full, [Text.Encoding]::UTF8)
    if ($text -match $secretText) { throw "拒絕打包：$rel 的內容看起來含金鑰或密碼" }
    $total += [Text.Encoding]::UTF8.GetByteCount($text)
    $parts += "### $($rel.Replace('\','/'))`n$($fence)text`n$text`n$fence"
}
if ($total -gt ($MaxKB * 1024)) { throw "內容 $([int]($total/1024)) KB 超過上限 $MaxKB KB，請減少檔案或分批" }

$rules = @(
    "1. 全程使用正體中文（臺灣用語）；不要用表情符號。",
    "2. 只能修改下面列出的檔案，不要新增、刪除或改名其他檔案，不要新增套件。",
    "3. 字級只用 var(--fs-*)；顏色用既有 CSS 變數；可點元件至少 44px；不要用 !important 硬蓋。",
    "4. AI 功能只給建議、人按接受才生效；不得新增學生沒寫過的經歷、數字、獎項。",
    "5. 不要放寬任何檢查或測試，不要把測試刪掉或標成略過。",
    "6. 不確定就在說明裡寫「需要人確認」，不要自己猜。"
) -join "`n"

$out = @(
    "# 任務 $Name",
    "你是這個 Flask＋Jinja2 專題（資管科智慧學習歷程系統）的資深工程師。",
    "",
    "## 任務",
    $Task,
    "",
    "## 規則",
    $rules,
    "",
    "## 要修改的檔案（現況內容如下）",
    ($parts -join "`n`n"),
    "",
    "## 回覆格式（務必照做）",
    "只回傳**一個**標準 unified diff，放在一個 $($fence)diff 區塊裡；路徑用 a/ 與 b/ 加上專案根目錄的相對路徑（例如 a/app/templates/x.html）；不要貼完整檔案。",
    "diff 後面用三句話說明改了什麼、有沒有需要人確認的地方。"
) -join "`n"

$path = "$bridge\inbox\$Name.md"
[IO.File]::WriteAllText($path, $out, (New-Object Text.UTF8Encoding($false)))
"已建立：$path（$([int]([Text.Encoding]::UTF8.GetByteCount($out)/1024)) KB）"
