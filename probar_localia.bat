@echo off
rem Prueba Local IA (el servidor del profesor) dos veces y deja la evidencia y la bitacora. Correr conectado a la red de la Ibero.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0backend"
.venv\Scripts\python -X utf8 probar_localia.py %*
echo.
pause
