@echo off
rem Quita el lanzador de la carpeta Inicio (el agente deja de arrancar solo). No apaga el proceso actual: para eso, detener_fondo.bat.
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Agente BTC MEXC Paper.vbs" 2>nul
echo  Listo: el agente ya no arranca solo al iniciar sesion.
timeout /t 5 >nul
