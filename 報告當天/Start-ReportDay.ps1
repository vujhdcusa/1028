# 報告當天一鍵開站（2026-12-24 Claude 改寫給複評筆電；桌面「報告當天一鍵開站.bat」會呼叫這支）
# 展示站（scripts\run_demo.py）：有 Demo 快速登入，沿用 D:\democase\ai\instance 的展示資料，重開會保留，缺檔就不開站；本機 5097，ngrok 固定網址對外。
# phpMyAdmin 看到的 smart_learning_portfolio 是 12-24 的內容，只供查看，展示站不使用。更早的版本留在分支 backup/laptop-before-sync-1224。
$ErrorActionPreference = 'Continue'
$ai     = 'D:\democase\ai'
$python = Join-Path $ai '.venv\Scripts\python.exe'
$xampp  = 'D:\xampp'
$ngrok  = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages\Ngrok.Ngrok_Microsoft.Winget.Source_8wekyb3d8bbwe\ngrok.exe'
$ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$public = 'https://anthem-wand-romp.ngrok-free.dev'
$port   = 5097
$local  = "http://127.0.0.1:$port"
$keep   = 'D:\democase\ai\instance'   # 12-28 使用者決定沿用這台現在的展示資料：demo-5097.db 和 demo-uploads
$logDir = Join-Path $ai 'instance\report-day-logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

function Test-Port([int]$P) { [bool](Get-NetTCPConnection -LocalPort $P -State Listen -ErrorAction SilentlyContinue) }
function Get-Code([string]$Url) { "$(& curl.exe --silent --output NUL --max-time 8 --header 'ngrok-skip-browser-warning: true' --write-out '%{http_code}' $Url)" }
function Wait-Until([scriptblock]$Check, [int]$Seconds) {
    $end = (Get-Date).AddSeconds($Seconds)
    do { if (& $Check) { return $true }; Start-Sleep 1 } while ((Get-Date) -lt $end)
    return $false
}
function Say([string]$T) { Write-Host $T -ForegroundColor Cyan }
$results = [ordered]@{}

Write-Host '==== 報告當天一鍵開站（複評筆電）====' -ForegroundColor Yellow

# 12-28：XAMPP 內附的 MariaDB 10.4.27 在這台 Windows 會自己當掉，改用官方 MySQL 8.0 的程式開一份獨立資料（instance\mysql80-pma）。
# 只給 phpMyAdmin 看，展示站不使用；XAMPP 原本的資料夾沒有動。這一步失敗不影響展示站。
Say '[1/5] 資料庫（MySQL 8.0，3306，給 phpMyAdmin 看）'
$mysqld8  = 'C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqld.exe'
$mysqlIni = Join-Path $ai 'instance\mysql80-pma.ini'
$xamppDb  = { [bool](Get-Process mysqld -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$xampp\*" }) }
if (Test-Port 3306) {
    if (& $xamppDb) { Write-Host '  XAMPP 的 MySQL 占用了 3306（這台會當掉）。請在 XAMPP 控制台按 MySQL 的 Stop，再重跑這支' -ForegroundColor Red }
    else { Write-Host '  已在執行，略過' }
} elseif ((Test-Path $mysqld8) -and (Test-Path $mysqlIni)) {
    Start-Process $mysqld8 -ArgumentList "--defaults-file=$mysqlIni" -WindowStyle Hidden
    [void](Wait-Until { Test-Port 3306 } 30)
} else { Write-Host '  找不到 MySQL 8.0 或 instance\mysql80-pma.ini' -ForegroundColor Red }
$results['資料庫 3306'] = (Test-Port 3306) -and -not (& $xamppDb)

Say '[2/5] 本機 Ollama'
$ollamaUp = { (Get-Code 'http://127.0.0.1:11434/api/tags') -eq '200' }
if (-not (& $ollamaUp) -and (Test-Path $ollama)) {
    Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden
    [void](Wait-Until $ollamaUp 20)
}
$results['Ollama'] = (& $ollamaUp)

Say "[3/5] 系統（本機 $port）"
$siteUp = { (Get-Code "$local/login") -eq '200' }
if (& $siteUp) { Write-Host '  已在執行，略過（若 Google 登入失敗，關掉後重跑這支）' }
else {
    $env:GOOGLE_LOGIN_REDIRECT_URI    = "$public/auth/google/callback"
    $env:GOOGLE_STORAGE_REDIRECT_URI  = "$public/admin/storage/google/callback"
    $env:GOOGLE_OAUTH_REDIRECT_URI    = "$public/student/google/callback"
    $env:GOOGLE_CALENDAR_REDIRECT_URI = "$public/student/calendar/google/callback"
    $env:DEMO_PORT = "$port"; $env:PYTHONUTF8 = '1'; $env:TRUST_PROXY = '1'; $env:AI_ENABLED = 'true'; $env:AI_PROVIDER = 'ollama'; $env:AI_OLLAMA_MODEL = 'qwen3.5:9b'
    $env:DEMO_EXISTING_INSTANCE = $null
    $keepBroken = $false
    if (Test-Path $keep) {
        if ((Test-Path "$keep\demo-$port.db" -PathType Leaf) -and (Test-Path "$keep\demo-uploads" -PathType Container)) {
            $env:DEMO_EXISTING_INSTANCE = $keep
            Write-Host "  沿用 $keep 的資料，不重建" -ForegroundColor Green
        } else {
            $keepBroken = $true
            Write-Host "  $keep 裡缺 demo-$port.db 或 demo-uploads，先不開站，以免資料被重建。" -ForegroundColor Red
        }
    }
    if (-not $keepBroken) {
    Start-Process $python -ArgumentList 'scripts\run_demo.py' -WorkingDirectory $ai -WindowStyle Hidden `
        -RedirectStandardOutput "$logDir\site-$stamp.out" -RedirectStandardError "$logDir\site-$stamp.err"
    Write-Host '  啟動中，約 1～3 分鐘…'
    [void](Wait-Until $siteUp 300)
    }
}
$results["系統 $port"] = (& $siteUp)

Say '[4/5] ngrok 公開網址'
$publicUp = { (Get-Code "$public/login") -eq '200' }
if (& $publicUp) { Write-Host '  已在執行，略過' }
elseif (Test-Path $ngrok) {
    Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Process $ngrok -ArgumentList 'http', "$port", '--log=stdout' -WindowStyle Hidden `
        -RedirectStandardOutput "$logDir\ngrok-$stamp.out" -RedirectStandardError "$logDir\ngrok-$stamp.err"
    [void](Wait-Until $publicUp 30)
} else { Write-Host "  找不到 ngrok：$ngrok" -ForegroundColor Red }
$results['公開網址'] = (& $publicUp)

# 12-28 使用者要求一起開 phpMyAdmin。放最後一步：就算開不起來，也不影響前面的展示站
Say '[5/5] phpMyAdmin（Apache，只有這台電腦開得到）'
$pma   = 'http://localhost/phpmyadmin/'
$pmaUp = { (Get-Code $pma) -eq '200' }
if (& $pmaUp) { Write-Host '  已在執行，略過' }
elseif (Test-Port 80) { Write-Host '  80 埠被別的程式占用，Apache 沒有啟動' -ForegroundColor Red }
elseif (Test-Path "$xampp\apache\bin\httpd.exe") {
    Start-Process "$xampp\apache\bin\httpd.exe" -ArgumentList '-d', "$xampp/apache" -WorkingDirectory $xampp -WindowStyle Hidden
    [void](Wait-Until $pmaUp 20)
} else { Write-Host "  找不到 Apache：$xampp\apache\bin\httpd.exe" -ForegroundColor Red }
$results['phpMyAdmin'] = (& $pmaUp)

Write-Host ''
foreach ($k in $results.Keys) {
    if ($results[$k]) { Write-Host "  [OK]   $k" -ForegroundColor Green } else { Write-Host "  [失敗] $k" -ForegroundColor Red }
}
Write-Host ''
Write-Host "本機：$local"
Write-Host "公開：$public"
Write-Host "資料庫畫面：$pma"
Write-Host "紀錄：$logDir"
if ($results['公開網址']) { Start-Process $public }
