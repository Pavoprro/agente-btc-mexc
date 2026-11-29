' Corre arrancar_fondo.bat con la ventana oculta. Doble clic aqui = agente en segundo plano; el panel queda en http://localhost:8765.
Set sh = CreateObject("WScript.Shell")
carpeta = Left(WScript.ScriptFullName, Len(WScript.ScriptFullName) - Len(WScript.ScriptName))
sh.Run "cmd /c """ & carpeta & "arrancar_fondo.bat""", 0, False
