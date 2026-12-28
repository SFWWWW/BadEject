@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "BASE_URL=https://raw.githubusercontent.com/SFWWWW/BadEject/main/hardware/easyeda"
set "TARGET=D:\AI\PCB1\BadEject"
set "STD_DIR=%TARGET%\std_edition"
set "FAIL_COUNT=0"

echo ============================================================
echo   BadEject 立创EDA (EasyEDA Pro + Standard) 一键下载脚本
echo   目标目录: %TARGET%
echo ============================================================
echo.

if not exist "%TARGET%" mkdir "%TARGET%"
if not exist "%STD_DIR%" mkdir "%STD_DIR%"
if not exist "%STD_DIR%" (
    echo [错误] 无法创建目标目录: %STD_DIR%
    pause
    exit /b 1
)

call :download_one "%BASE_URL%/BadEject_Carrier_v1.epro" "%TARGET%\BadEject_Carrier_v1.epro"
call :download_one "%BASE_URL%/bom_jlcpcb.csv" "%TARGET%\bom_jlcpcb.csv"
call :download_one "%BASE_URL%/cpl_jlcpcb.csv" "%TARGET%\cpl_jlcpcb.csv"
call :download_one "%BASE_URL%/badeject_easyeda_schematic.png" "%TARGET%\badeject_easyeda_schematic.png"
call :download_one "%BASE_URL%/badeject_easyeda_pcb.png" "%TARGET%\badeject_easyeda_pcb.png"
call :download_one "%BASE_URL%/README.md" "%TARGET%\README.md"
call :download_one "%BASE_URL%/std_edition/BadEject_Carrier_v1_SCH_Std.json" "%STD_DIR%\BadEject_Carrier_v1_SCH_Std.json"
call :download_one "%BASE_URL%/std_edition/BadEject_Carrier_v1_PCB_Std.json" "%STD_DIR%\BadEject_Carrier_v1_PCB_Std.json"
call :download_one "%BASE_URL%/std_edition/BadEject_Carrier_v1_EasyEDA_Std.zip" "%STD_DIR%\BadEject_Carrier_v1_EasyEDA_Std.zip"

echo.
echo ============================================================
if "%FAIL_COUNT%"=="0" (
    echo [完成] 全部 9 个文件已下载并校验通过！
    echo        专业版工程: %TARGET%\BadEject_Carrier_v1.epro
    echo        打开后请在 PCB 视图按 Shift+B 重建 BOT_GND 铺铜并执行 DRC。
    echo        标准版文件: %STD_DIR%
    echo ============================================================
    explorer.exe "%TARGET%"
    pause
    exit /b 0
) else (
    echo [警告] 有 %FAIL_COUNT% 个文件下载或校验失败，请检查网络/代理后重试。
    echo ============================================================
    pause
    exit /b 1
)

:download_one
set "URL=%~1"
set "OUT=%~2"
echo [下载] %OUT%
where curl.exe >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    curl.exe -fL --retry 3 --connect-timeout 15 -sS -o "%OUT%" "%URL%"
    if %ERRORLEVEL% NEQ 0 (
        echo [重试] curl.exe 失败，尝试使用 PowerShell Invoke-WebRequest...
        powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 -Uri '%URL%' -OutFile '%OUT%'"
    )
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 -Uri '%URL%' -OutFile '%OUT%'"
)

if not exist "%OUT%" (
    echo [失败] 文件未生成: %OUT%
    set /a FAIL_COUNT+=1
    exit /b 1
)
for %%A in ("%OUT%") do (
    if %%~zA LEQ 0 (
        echo [失败] 文件大小为 0: %OUT%
        set /a FAIL_COUNT+=1
        exit /b 1
    ) else (
        echo [校验] OK ^(%%~zA bytes^)
    )
)
exit /b 0
