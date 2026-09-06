@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=
where py >/dev/null 2>&1 && set PY=py -3
if defined PY goto GO
where python >/dev/null 2>&1 && set PY=python
:GO
%PY% amzrank.py --site jp -c electronics --push --no-xlsx --profile "%~dp0profile" >> "%~dp0daily.log" 2>&1
