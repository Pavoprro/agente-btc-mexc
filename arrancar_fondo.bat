@echo off
rem Arranca el backend del agente en segundo plano (sin navegador, sin recompilar el panel) y deja la salida en backend\datos\agente.log.
rem Lo usa arrancar_fondo.vbs (ventana oculta) y, por medio de instalar_autoarranque.bat, el inicio de sesion de Windows.
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set AGENTE_SIN_NAVEGADOR=1
cd /d "%~dp0"
curl -s -m 2 http://127.0.0.1:8765/api/salud >nul 2>nul && exit /b 0
if not exist backend\.venv\Scripts\python.exe exit /b 1
if not exist backend\.env exit /b 1
if not exist frontend\dist\index.html (
  if exist frontend\node_modules (pushd frontend & call npm run build --silent >nul 2>nul & popd)
)
pushd backend
echo [%date% %time%] arrancar_fondo: backend en http://localhost:8765>> datos\agente.log
.venv\Scripts\python -m uvicorn app.main:crear_app --factory --port 8765 --log-level warning >> datos\agente.log 2>&1
popd
