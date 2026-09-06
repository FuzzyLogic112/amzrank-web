@echo off
chcp 65001 >nul
cd /d "%~dp0"
title amzrank 抓取
set PY=
where py >/dev/null 2>&1 && set PY=py -3
if defined PY goto GO
where python >/dev/null 2>&1 && set PY=python
:GO
echo 会弹出一个浏览器窗口，别关它，让它自己跑。
echo 如果出现验证码，手动过一次即可（以后就不会再弹了）。
echo.
%PY% amzrank.py --site jp -c electronics --push --headful --profile "%~dp0profile"
echo.
echo 跑完了。去网页刷新看看：
echo https://fuzzylogic112.github.io/amzrank-web/
pause
