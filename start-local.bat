@echo off
setlocal
set "KLIP_ROOT=%~dp0"
set "KLIP_PYTHON=%~dp0backend\venv\Scripts\python.exe"
set "PATH=%~dp0tools\ffmpeg\bin;%PATH%"
if not exist "%~dp0tmp" mkdir "%~dp0tmp"
set "MPLCONFIGDIR=%~dp0tmp\matplotlib"
if /i "%~1"=="redis" goto redis
if /i "%~1"=="backend" goto backend
if /i "%~1"=="worker" goto worker
if /i "%~1"=="frontend" goto frontend

title KlipShort AI - Local Launcher
cd /d "%KLIP_ROOT%"
if not exist "%KLIP_PYTHON%" (
  echo [ERROR] backend\venv is missing. See docs\LOCAL-SETUP.txt.
  goto failed
)
if not exist "C:\Redis5\redis-server.exe" (
  echo [ERROR] Redis 5 is missing from C:\Redis5.
  goto failed
)
if not exist "%KLIP_ROOT%frontend\node_modules\next\package.json" (
  echo [ERROR] Frontend dependencies are missing. Run npm install in frontend.
  goto failed
)
"%KLIP_PYTHON%" "%KLIP_ROOT%backend\scripts\check_local.py"
if errorlevel 1 goto failed
if /i "%~1"=="--check" (
  echo [OK] Four named service windows are configured: Redis, FastAPI, Celery, Next.js.
  exit /b 0
)
start "KlipShort Redis 5" cmd /d /k call "%~f0" redis
start "KlipShort FastAPI" cmd /d /k call "%~f0" backend
start "KlipShort Celery Worker" cmd /d /k call "%~f0" worker
start "KlipShort Frontend" cmd /d /k call "%~f0" frontend
echo.
echo Four service windows opened. Wait for the frontend Ready message.
echo Open http://localhost:3000 to upload your first video.
echo Keep the service windows open while processing. Close them to stop.
exit /b 0

:redis
title KlipShort Redis 5
"%KLIP_PYTHON%" -c "import redis,sys; r=redis.Redis(host='127.0.0.1',port=6380,socket_connect_timeout=1,socket_timeout=1); sys.exit(0 if r.ping() else 1)" >nul 2>&1
if not errorlevel 1 (
  echo Redis is already available on port 6380. Reusing it.
  exit /b 0
)
"C:\Redis5\redis-server.exe" --bind 127.0.0.1 --port 6380
exit /b %errorlevel%

:backend
title KlipShort FastAPI
cd /d "%KLIP_ROOT%backend"
call venv\Scripts\activate.bat
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
exit /b %errorlevel%

:worker
title KlipShort Celery Worker
cd /d "%KLIP_ROOT%backend"
call venv\Scripts\activate.bat
python -m celery -A tasks.celery_app worker --loglevel=info --pool=solo -Q video_processing,celery --logfile "%KLIP_ROOT%tmp\celery-worker.log"
exit /b %errorlevel%

:frontend
title KlipShort Frontend
cd /d "%KLIP_ROOT%frontend"
call npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
exit /b %errorlevel%

:failed
echo.
echo Setup check failed. Resolve the error above, then double-click this file again.
if /i not "%~1"=="--check" pause
exit /b 1
