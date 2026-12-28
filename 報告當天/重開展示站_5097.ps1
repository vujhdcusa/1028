# 重開展示站 5097（2026-12-28）：只關 5097 的展示站程式，備份資料庫，再呼叫 Start-ReportDay.ps1 開回來。
# ngrok、Ollama、MySQL 都不動；資料沿用 D:\democase\ai\instance，不會重建。
$ErrorActionPreference = 'Stop'
$inst = 'D:\democase\ai\instance'
$found = @(Get-NetTCPConnection -LocalPort 5097 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
foreach ($id in $found) {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$id"
    if ($p.CommandLine -notlike '*run_demo.py*') {
        Write-Host "5097 上的程式不是展示站，沒有關閉：$($p.Name)" -ForegroundColor Red
        exit 1
    }
    Write-Host "關閉舊的展示站（程序 $id）"
    Stop-Process -Id $id -Force
}
$end = (Get-Date).AddSeconds(20)
while ((Get-NetTCPConnection -LocalPort 5097 -State Listen -ErrorAction SilentlyContinue) -and (Get-Date) -lt $end) { Start-Sleep 1 }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir = Join-Path $inst "backups\before-restart-$stamp"
New-Item -ItemType Directory -Force $dir | Out-Null
Get-ChildItem $inst -File -Filter 'demo-5097.db*' | Copy-Item -Destination $dir
Write-Host "資料庫已備份：$dir"
& (Join-Path $PSScriptRoot 'Start-ReportDay.ps1')
