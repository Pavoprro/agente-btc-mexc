@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
title Agente BTC/USDT - MEXC Paper

echo.
echo  ===== Agente BTC/USDT =====
echo.

rem Si el backend ya corre en segundo plano (arrancar_fondo / autoarranque), solo abrir el panel con la clave.
if exist backend\.env for /f "tokens=1,* delims==" %%a in ('findstr /b "API_KEY=" backend\.env') do set CLAVE=%%b
curl -s -m 2 http://127.0.0.1:8765/api/salud >nul 2>nul && (
  echo  El agente ya esta corriendo en segundo plano. Abro el panel en http://localhost:8765
  if not defined AGENTE_SIN_NAVEGADOR start "" "http://localhost:8765/#clave=%CLAVE%"
  timeout /t 5 >nul
  exit /b 0
)

where python >nul 2>nul || (echo  Falta Python. Instala Python 3.11 o mas nuevo y vuelve a correr esto. & pause & exit /b 1)
where npm >nul 2>nul || (echo  Falta Node.js. Instala Node 20 o mas nuevo y vuelve a correr esto. & pause & exit /b 1)

if not exist backend\.venv\Scripts\python.exe (
  echo  [1/4] Preparando el entorno de Python ^(solo la primera vez^)...
  python -m venv backend\.venv || (pause & exit /b 1)
  backend\.venv\Scripts\python -m pip install -q -r backend\requirements.txt || (pause & exit /b 1)
) else (
  echo  [1/4] Entorno de Python listo.
)

if not exist backend\modelo\v1\modelo.json (
  echo        Exportando el modelo v1...
  pushd backend
  .venv\Scripts\python modelo\exportar.py || (popd & pause & exit /b 1)
  popd
)

if not exist backend\.env (
  echo  [2/4] Creando backend\.env con una clave nueva...
  backend\.venv\Scripts\python -c "import secrets; open('backend/.env','w',encoding='utf-8').write('# Generado por arrancar.bat. Este archivo NO se sube al repo.\nAPI_KEY=' + secrets.token_urlsafe(24) + '\n')" || (pause & exit /b 1)
) else (
  echo  [2/4] backend\.env ya existe.
)
for /f "tokens=1,* delims==" %%a in ('findstr /b "API_KEY=" backend\.env') do set CLAVE=%%b

if not exist frontend\node_modules (
  echo  [3/4] Instalando el panel ^(npm install, solo la primera vez^)...
  pushd frontend
  call npm install --silent || (popd & pause & exit /b 1)
  popd
) else (
  echo  [3/4] Panel instalado.
)
echo        Compilando el panel...
pushd frontend
call npm run build --silent >nul || (popd & echo  Fallo al compilar el panel. & pause & exit /b 1)
popd

curl -s -m 2 http://127.0.0.1:11434/api/version >nul 2>nul && (echo        Ollama responde en 127.0.0.1:11434.) || (echo        AVISO: Ollama no responde. Abre la app Ollama ^(o corre "ollama serve"^); mientras, el agente decide con la regla.)
echo  [4/4] Backend en http://localhost:8765 ^(API en /api, docs en /docs^)
echo.
echo  Clave de la API: %CLAVE%
echo  El navegador se abre ya con la clave puesta. Cierra esta ventana para apagar el agente.
echo  Para dejarlo prendido sin ventana: instalar_autoarranque.bat ^(o doble clic en arrancar_fondo.vbs^).
echo.
if not defined AGENTE_SIN_NAVEGADOR start "" "http://localhost:8765/#clave=%CLAVE%"
pushd backend
.venv\Scripts\python -m uvicorn app.main:crear_app --factory --port 8765 --log-level warning
popd
pause
