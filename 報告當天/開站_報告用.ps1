# 報告用展示站：分支 preview/student-v2、埠號 5021、SQLite 假資料。不需要 XAMPP、不需要 MySQL。
$ErrorActionPreference = 'Stop'
$Project = 'D:\democase\_worktrees\ai-wt-v2-preview'
$Python = 'D:\democase\ai\.venv\Scripts\python.exe'
$Port = 5021
$Url = "http://127.0.0.1:$Port/login"

if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "展示站已經在執行，直接打開瀏覽器：$Url"
    Start-Process $Url
    exit 0
}
Write-Host "啟動展示站（分支 preview/student-v2，埠號 $Port）。黑色視窗不要關。"
Write-Host "學生 113534901、密碼 demo1234；導師 teacher01；科辦 staff01；主任 chief01；管理者 admin（密碼都是 demo1234）。"
Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile', '-Command', "Start-Sleep -Seconds 8; Start-Process '$Url'"
Set-Location $Project
& $Python -c "import os, runpy; from dotenv import load_dotenv; load_dotenv(r'D:\democase\ai\.env'); os.environ['DEMO_PORT']='$Port'; runpy.run_path(r'$Project\scripts\run_demo.py', run_name='__main__')"
