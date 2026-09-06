@echo off
chcp 65001 >nul
cd /d "%~dp0"
title amzrank 安装
echo ==========================================
echo    amzrank 安装程序
echo    第一次运行，大约需要 5 分钟
echo ==========================================
echo.
set PY=
where py >/dev/null 2>&1 && set PY=py -3
if defined PY goto GOTPY
where python >/dev/null 2>&1 && set PY=python
:GOTPY
if not defined PY goto NOPY
echo [1/3] 检查 Python ...
%PY% --version
if errorlevel 1 goto NOPY
echo.
echo [2/3] 安装依赖包 ...
%PY% -m pip install --upgrade pip
%PY% -m pip install playwright openpyxl
if errorlevel 1 goto FAIL
echo.
echo [3/3] 下载浏览器内核（约 150MB，请耐心等）...
%PY% -m playwright install chromium
if errorlevel 1 goto FAIL
echo.
echo ==========================================
echo    安装完成
echo.
echo    下一步：用记事本打开 .env 文件
echo    把 Secret key 填进去并保存
echo    然后双击  2-抓取一次.bat
echo ==========================================
pause
exit /b 0
:NOPY
echo.
echo [错误] 没找到 Python
echo.
echo 请先安装：https://www.python.org/downloads/
echo 安装时必须勾选 "Add python.exe to PATH"
echo 装完重新双击本文件
echo.
pause
exit /b 1
:FAIL
echo.
echo [错误] 安装失败，把上面的报错截图发给 Claude
pause
exit /b 1
