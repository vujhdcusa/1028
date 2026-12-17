@echo off
chcp 65001 >nul
title Google 展示站 5021（整合版）
rem 用整合版程式＋全新示範資料（instance\demo-5021.db，每次重建），在 127.0.0.1:5021 開站。
rem Google 設定在執行時才從你自己的 D:\democase\ai-wt-story\.env 讀進來（這個檔案裡沒有任何金鑰）。
rem 只用 5021，是因為你在 Google Cloud 登記的回呼網址是 127.0.0.1:5021；不會動到 ai-wt-story 原本的資料。
cd /d "D:\democase\ai\.worktrees\integration-1126"
netstat -ano | findstr /R /C:"127.0.0.1:5021 .*LISTENING" >nul && (
  echo [注意] 5021 已經有網站在跑，請先關掉那個視窗再執行。
  pause
  exit /b
)
findstr /R /C:"^GOOGLE_OAUTH_CLIENT_SECRET=..*" .env >nul || (
  echo [注意] 還沒在 .env 貼上 Google 密鑰，請先照說明貼好再執行。
  notepad .env
  pause
  exit /b
)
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
set "DEMO_PORT=5021"
set "OCR_DEVICE=dml"
set "OCR_DML_DEVICE_ID=1"
echo 正在開站（約 20 秒），請一定用 http://127.0.0.1:5021 打開，不要打 localhost。
start "" cmd /c "timeout /t 20 /nobreak >nul & start http://127.0.0.1:5021/login"
"D:\democase\ai\.venv\Scripts\python.exe" scripts\run_demo.py
pause
