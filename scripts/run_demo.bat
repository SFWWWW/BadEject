@echo off
chcp 65001 >nul
cd /d "%~dp0.."
if "%BADEJECT_HTTP_PORT%"=="" set BADEJECT_HTTP_PORT=8000
echo ============================================================
echo   BadEject 智能羽毛球发球与四端协同中控正在启动...
echo   浏览器打开: http://localhost:%BADEJECT_HTTP_PORT%
echo   按 Ctrl+C 停止服务
echo ============================================================
python -m uvicorn backend.app:app --host 0.0.0.0 --port %BADEJECT_HTTP_PORT% --ws wsproto
pause
