<#
gpt_watch.ps1　橋接看門狗：收件匣有新任務就自動「複製、貼到 ChatGPT 聊天、按 Enter」；你把 ChatGPT 的回覆複製起來，
它偵測到 diff 就存成修補檔、先用 git apply --check 檢查並跳通知。它不會套用修補檔、不會提交、不會推送。
用法：
  前景測試（不真的貼）：powershell -NoProfile -ExecutionPolicy Bypass -File scripts\gpt_bridge\gpt_watch.ps1 -DryRun -Once
  背景執行：Start-Process powershell.exe -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','<專案>\scripts\gpt_bridge\gpt_watch.ps1' -WindowStyle Hidden
停止：在 <記錄資料夾>\gpt-bridge 放一個叫 stop.flag 的檔案，或結束 watch.pid 裡的程序。
前提：ChatGPT 桌面版（視窗標題含「ChatGPT」）已登入，停在「新的聊天」輸入框。貼上前會確認前景視窗真的是 ChatGPT，不是就取消並通知；
也要你的電腦閒置 IdleSeconds 秒以上（避免你正在打字時被插入）。
注意：貼出去的內容會傳到 ChatGPT（外部服務）；ai_pack.ps1 已排除 .env 與金鑰，仍請只打包測試用、沒有個資的內容。
#>
param(
    [int]$IdleSeconds = 10,
    [int]$PollSeconds = 3,
    [string]$WindowLike = "*ChatGPT*",
    [string]$Root = "",
    [switch]$DryRun,
    [switch]$Once
)
# ---------- 設定區 ----------
$bridge = "D:\democase\ai\logs\gpt-bridge"
# -----------------------------
if (-not $Root) { $Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot) }
New-Item -ItemType Directory -Force -Path "$bridge\inbox", "$bridge\sent", "$bridge\outbox" | Out-Null
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class Win32Bridge {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [StructLayout(LayoutKind.Sequential)] public struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
  [DllImport("user32.dll")] public static extern bool GetLastInputInfo(ref LASTINPUTINFO p);
  public static uint IdleMs() { LASTINPUTINFO i = new LASTINPUTINFO(); i.cbSize = (uint)Marshal.SizeOf(i); GetLastInputInfo(ref i); return (uint)Environment.TickCount - i.dwTime; }
}
"@
$log = "$bridge\bridge.log"
function Write-Log([string]$t) { "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $t | Add-Content -Encoding UTF8 $log }
function Show-Notice([string]$title, [string]$msg) {
    try {
        $i = New-Object System.Windows.Forms.NotifyIcon
        $i.Icon = [System.Drawing.SystemIcons]::Information
        $i.Visible = $true
        $i.ShowBalloonTip(10000, $title, $msg, [System.Windows.Forms.ToolTipIcon]::Info)
        Start-Sleep -Seconds 11
        $i.Dispose()
    } catch { }
}

function Send-ToChatGpt([string]$text) {
    $win = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -like $WindowLike } | Select-Object -First 1
    if (-not $win) { return "找不到標題含 ChatGPT 的視窗" }
    if ($DryRun) { return "DRYRUN 會貼到視窗：$($win.MainWindowTitle)" }
    [Win32Bridge]::ShowWindow($win.MainWindowHandle, 9) | Out-Null
    [Win32Bridge]::SetForegroundWindow($win.MainWindowHandle) | Out-Null
    Start-Sleep -Seconds 1
    if ([Win32Bridge]::GetForegroundWindow() -ne $win.MainWindowHandle) { return "無法把 ChatGPT 切到最前面，已取消（不亂貼）" }
    Set-Clipboard -Value $text
    Start-Sleep -Milliseconds 400
    [System.Windows.Forms.SendKeys]::SendWait("^v")
    Start-Sleep -Seconds 2
    [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
    return "OK"
}

$PID | Set-Content "$bridge\watch.pid"
Write-Log "橋接看門狗啟動（DryRun=$DryRun，閒置門檻 $IdleSeconds 秒）"
$currentId = ""
if (Test-Path "$bridge\current.txt") { $currentId = (Get-Content "$bridge\current.txt" -Raw).Trim() }
$lastClip = ""
while ($true) {
    if (Test-Path "$bridge\stop.flag") { Remove-Item "$bridge\stop.flag"; Write-Log "收到 stop.flag，結束"; break }

    # 1) 收件匣有新任務 → 貼到 ChatGPT（你正在用電腦時先等）
    $next = Get-ChildItem "$bridge\inbox\*.md" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -First 1
    $busy = (([Win32Bridge]::IdleMs() / 1000) -lt $IdleSeconds) -and (-not $DryRun)
    if ($next -and -not $busy) {
        $text = [IO.File]::ReadAllText($next.FullName, [Text.Encoding]::UTF8)
        $r = Send-ToChatGpt $text
        if ($r -eq "OK" -or $r -like "DRYRUN*") {
            Write-Log "已送出 $($next.Name)：$r"
            if (-not $DryRun) {
                Move-Item $next.FullName "$bridge\sent\$($next.Name)" -Force
                $currentId = $next.BaseName
                $currentId | Set-Content "$bridge\current.txt"
            }
            $lastClip = $text
        } else {
            Write-Log "未送出 $($next.Name)：$r"
            Show-Notice "橋接：沒有貼出去" $r
            Start-Sleep -Seconds 30
        }
    }

    # 2) 剪貼簿出現 diff（你複製了 ChatGPT 的回覆）→ 存修補檔並檢查
    $clip = ""
    try { $clip = Get-Clipboard -Raw -ErrorAction Stop } catch { }
    # 2a) 網站的 AI 請求（編號 req- 開頭）：你複製了 ChatGPT 的 JSON 回覆 → 存成 reply.txt 給網站讀
    if ($clip -and $clip -ne $lastClip -and $currentId -like 'req-*' -and $clip -notmatch '^# 任務' -and $clip -match '\{[\s\S]*\}') {
        $lastClip = $clip
        $rf = "$bridge\outbox\$currentId.reply.txt"
        [IO.File]::WriteAllText($rf, $clip, (New-Object Text.UTF8Encoding($false)))
        Write-Log "收到網站請求 $currentId 的回覆（$($clip.Length) 字）"
        $currentId = ""
    }
    if ($clip -and $clip -ne $lastClip -and $clip -match '(?m)^diff --git ' -and $currentId) {
        $lastClip = $clip
        $m = [regex]::Match($clip, '(?ms)^diff --git .*')
        $patch = $m.Value -replace '(?ms)\r?\n```.*$', ''
        $pf = "$bridge\outbox\$currentId.patch"
        [IO.File]::WriteAllText($pf, ($patch.TrimEnd() + "`n"), (New-Object Text.UTF8Encoding($false)))
        $chk = & git -C $Root apply --check $pf 2>&1 | Out-String
        $ok = ($LASTEXITCODE -eq 0)
        $label = "套用檢查失敗"
        if ($ok) { $label = "可以套用" }
        ("{0}`n{1}" -f $label, $chk) | Set-Content -Encoding UTF8 "$bridge\outbox\$currentId.check.txt"
        Write-Log "收到修補檔 ${currentId}：$label"
        Show-Notice "橋接：收到 ChatGPT 的修補檔" "$currentId　$label"
    }
    if ($Once) { break }
    Start-Sleep -Seconds $PollSeconds
}
Remove-Item "$bridge\watch.pid" -ErrorAction SilentlyContinue
