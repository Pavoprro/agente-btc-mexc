@echo off
rem Apaga el backend que corre en segundo plano (el proceso que escucha en el puerto 8765). La cuenta Paper queda en SQLite y se restaura al volver a arrancar.
setlocal
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /r /c:":8765 .*LISTENING"') do (
  taskkill /pid %%p /f >nul 2>nul && echo  Backend apagado ^(pid %%p^).
)
echo  Si no decia nada arriba, no habia nada corriendo en el puerto 8765.
timeout /t 5 >nul
