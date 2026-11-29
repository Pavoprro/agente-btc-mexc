@echo off
rem Deja el agente prendido solo: copia un lanzador a la carpeta Inicio del usuario (igual que Ollama) y lo arranca ahora mismo.
rem No pide permisos de administrador. Para quitarlo: quitar_autoarranque.bat.
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set INICIO=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
> "%INICIO%\Agente BTC MEXC Paper.vbs" (
  echo ' Lanzador del agente BTC/USDT ^(MEXC Paper^): arranca el backend oculto al iniciar sesion. Creado por instalar_autoarranque.bat.
  echo CreateObject^("WScript.Shell"^).Run "wscript.exe ""%~dp0arrancar_fondo.vbs""", 0, False
)
wscript.exe "%~dp0arrancar_fondo.vbs"
echo  Listo: el agente arranca solo al iniciar sesion ^(lanzador en la carpeta Inicio^) y ya esta corriendo en segundo plano.
echo  Panel: http://localhost:8765  ^(abre arrancar.bat para que lo abra con la clave puesta^)
echo  Bitacora del proceso: backend\datos\agente.log
echo  Para apagarlo del todo: detener_fondo.bat. Para que ya no arranque solo: quitar_autoarranque.bat
timeout /t 8 >nul
