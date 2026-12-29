@echo off
chcp 65001 >nul
title 公開展示站（含 Google，整合版）
rem 整合版＋全新示範資料，在 127.0.0.1:5097 開站，並用 ngrok 固定網址對外：https://anthem-wand-romp.ngrok-free.dev
rem Google 用戶端與密鑰讀這個資料夾的 .env（本檔不含任何金鑰）；回呼網址改成 ngrok 固定網址（Google Cloud 已登記）。
cd /d "D:\democase\ai\.worktrees\integration-1126"
findstr /R /C:"^GOOGLE_OAUTH_CLIENT_SECRET=..*" .env >nul || (
  echo [注意] .env 還沒有 Google 密鑰，請先貼好再執行。
  pause
  exit /b
)
netstat -ano | findstr /R /C:"127.0.0.1:5097 .*LISTENING" >nul && (
  echo [注意] 5097 已經有網站在跑，請先關掉那個視窗再執行。
  pause
  exit /b
)
set "BASE=https://anthem-wand-romp.ngrok-free.dev"
set "GOOGLE_LOGIN_REDIRECT_URI=%BASE%/auth/google/callback"
set "GOOGLE_STORAGE_REDIRECT_URI=%BASE%/admin/storage/google/callback"
set "GOOGLE_OAUTH_REDIRECT_URI=%BASE%/student/google/callback"
set "GOOGLE_CALENDAR_REDIRECT_URI=%BASE%/student/calendar/google/callback"
set "TRUST_PROXY=1"
rem 本機 AI（Ollama，11-26）：作品連結分析等會用到。沒開就幫忙開；模型在 D:\AI\OllamaModels，用 qwen3.5:9b（顯示卡 8 GB 放得下，不會吃滿 CPU）
set "AI_ENABLED=true"
set "AI_PROVIDER=ollama"
set "AI_OLLAMA_MODEL=qwen3.5:9b"
set "OLLAMA_MODELS=D:\AI\OllamaModels"
netstat -ano | findstr /R /C:"127.0.0.1:11434 .*LISTENING" >nul || (
  if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    start "本機 AI Ollama（不要關）" /min "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" serve
  ) else (
    echo [注意] 找不到 Ollama，作品連結分析會顯示「還沒有開啟 AI」，其他功能照常。
  )
)
set "DEMO_PORT=5097"
set "OCR_DEVICE=dml"
set "OCR_DML_DEVICE_ID=1"
start "網站 5097（不要關）" cmd /k ""D:\democase\ai\.venv\Scripts\python.exe" scripts\run_demo.py"
echo 等網站啟動（約 20 秒）...
timeout /t 20 /nobreak >nul
start "對外網址 ngrok（不要關）" cmd /k ""D:\democase\ai\tools\ngrok\ngrok.exe" http 5097 --url=anthem-wand-romp.ngrok-free.dev"
timeout /t 5 /nobreak >nul
start "" "https://anthem-wand-romp.ngrok-free.dev/login"
echo.
echo  對外網址（老師用手機連）：https://anthem-wand-romp.ngrok-free.dev
echo  Google 登入只在這個網址有效；在本機請也用這個網址，不要用 127.0.0.1:5097。
echo  兩個黑色視窗都不要關。
pause
