# 走查進度（2026-11-30）：每 10 秒更新一次，按 Ctrl+C 結束。只讀不改。
$base = "D:\democase\ai\.worktrees\p1130b-all\instance"
$log = "C:\Users\lisa2\AppData\Local\Temp\claude\81efacebf95686bb\3ad93ffc-df9e-4067-9234-4c7fa197224e\tasks\be45ztecp.output"
while ($true) {
    Clear-Host
    Write-Host "=== 走查進度  $(Get-Date -Format 'HH:mm:ss') ===" -ForegroundColor Cyan
    $feel = Test-Path "$base\feel-audit\2026-11-30\report.json"
    $ui = Test-Path "$base\ui-audit\2026-11-30-after\report.json"
    Write-Host ("1. 手機手感巡檢（iPhone、iPad、安卓手機、安卓平板）：" + $(if ($feel) { "完成" } else { "進行中" }))
    $shots = 0; if (Test-Path "$base\ui-audit\2026-11-30-after\pages") { $shots = (Get-ChildItem "$base\ui-audit\2026-11-30-after\pages" -File).Count }
    Write-Host ("2. 全站排版巡檢（216 頁 x 三種寬度）：" + $(if ($ui) { "完成" } elseif ($shots) { "進行中，已拍 $shots 張（共約 1300 張）" } else { "等第 1 項跑完" }))
    $bad = 0; if (Test-Path "$base\feel-audit\2026-11-30\shots") { $bad = (Get-ChildItem "$base\feel-audit\2026-11-30\shots" -File).Count }
    Write-Host "   鍵盤擋住輸入框的截圖：$bad 張"
    Write-Host ""
    Write-Host "--- 最近跑到的頁面（慢格＝畫面一格超過 34 毫秒）---" -ForegroundColor Yellow
    if (Test-Path $log) { Get-Content $log -Encoding utf8 -Tail 18 }
    if ($feel -and $ui) { Write-Host "`n兩項都跑完了，Claude 會整理驗收報告。" -ForegroundColor Green; break }
    Start-Sleep 10
}
