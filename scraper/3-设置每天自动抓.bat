@echo off
chcp 65001 >nul
cd /d "%~dp0"
title amzrank 定时任务
echo ==========================================
echo    设置每天早上 9:00 自动抓取
echo ==========================================
echo.
schtasks /create /tn "amzrank每日抓取" /tr "\"%~dp0_每日任务.bat\"" /sc daily /st 09:00 /f
if errorlevel 1 goto FAIL
echo.
echo 设置成功。以后每天 9:00 自动跑（电脑需开机）。
echo 运行记录写在 daily.log 里。
echo.
echo 想取消：在"任务计划程序"里删掉 amzrank每日抓取
pause
exit /b 0
:FAIL
echo 设置失败。试试右键本文件 -^> 以管理员身份运行
pause
