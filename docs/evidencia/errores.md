# Evidencia · los nueve escenarios de error del §15

Salida real de `backend/demostrar_errores.py` generada el 2026-11-29T01:06:18+00:00 (UTC). Sin red: MEXC y el LLM se simulan con `httpx.MockTransport`, "Ollama detenido" apunta a un puerto cerrado de localhost y cada escenario usa su propia base SQLite (memoria o archivo temporal). Velas reales de la serie auditada (`modelo/datos_entrenamiento/btcusdt_1d_auditado.csv`, última fila 2026-11-08). Cómo se detecta cada uno y dónde vive en el código: `docs/ERRORES.md`.

**Resultado: 9 de 9 escenarios OK.**

| N.º | Escenario | Cómo se provocó | Respuesta del agente | Registro en SQLite | Prueba automatizada que lo cubre | Veredicto |
|---|---|---|---|---|---|---|
| 1 | API de MEXC sin respuesta o con límite (429) | MEXC simulada responde HTTP 429 a GET https://mexc.simulada.local/api/v3/klines (descargar() reintenta 3 veces con espera creciente).<br>MEXC simulada rechaza la conexión (ConnectError) y se pide POST /api/ciclo con la clave correcta. | ciclo() levantó ErrorDatos: "MEXC sin respuesta válida tras 3 intentos (MEXC respondió 429)". No se calculó pronóstico ni se tocó la cuenta.<br>POST /api/ciclo → HTTP 503 sin dato válido: MEXC sin respuesta válida tras 3 intentos (ConnectError: [WinError 10061] No se puede establecer una conexión ya que el equipo de des; GET /api/pronostico → HTTP 503. | errores: tipo "datos", vela None, detalle "MEXC sin respuesta válida tras 3 intentos (MEXC respondió 429)"<br>errores: tipo "datos", vela None, detalle "MEXC sin respuesta válida tras 3 intentos (ConnectError: [WinError 10061] No se puede establecer una conexión ya que el equipo de destino denegó expresamente di" | tests/test_mexc.py::test_reintenta_y_luego_falla_si_mexc_no_responde; tests/test_api.py::test_503_sin_dato; tests/test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores | **OK** |
| 2 | Dato atrasado | MEXC simulada entrega velas correctas pero viejas: la última cerrada es 2026-11-08 y el reloj está 3 días y medio después (≈ 84 h > 36 h).<br>capa 2: velas ya validadas, se pide comprar a propósito y el reloj del agente está 72 h después del cierre. | capa 1 (mexc.validar): ciclo() levantó ErrorDatos "dato atrasado: la última vela cerrada (2026-11-08) tiene 84.0 h; el máximo es 36 h"; no hubo pronóstico ni decisión.<br>riesgo.evaluar() regla 1: propuesta "comprar" → acción final "mantener" (fuente demo); motivo: "dato atrasado (84.0 h > 36 h): no se opera". | errores: tipo "datos", vela None, detalle "dato atrasado: la última vela cerrada (2026-11-08) tiene 84.0 h; el máximo es 36 h"<br>ciclos: vela 2026-11-08, accion "mantener", bloqueos ['dato_atrasado'], sin orden; errores: 0 filas. | tests/test_mexc.py::test_detecta_dato_atrasado; tests/test_riesgo.py (dato atrasado); tests/test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores | **OK** |
| 3 | Ollama detenido | ProponenteOllama real con OLLAMA_URL=http://127.0.0.1:1 (puerto cerrado: la conexión se rechaza), modelo llama3.2:3b. | disponible()=False, version()=None. Llamada directa → ErrorLlm "Ollama sin respuesta en http://127.0.0.1:1 (ConnectError): [WinError 10061] No connection could be made because the target machine actively ".<br>ciclo(): fuente "regla (respaldo)", propuesta "mantener", acción final "mantener"; justificación: "Ollama sin respuesta (ConnectError); regla del Avance 5: estimado -0.047 % ≤ umbral 0.10 %: efectivo"; llm=ollama:llama3.2:3b, llm_ms=2043.5, respuesta_llm=None. | errores: tipo "llm", vela 2026-11-08, detalle "ErrorLlm: Ollama sin respuesta en http://127.0.0.1:1 (ConnectError): [WinError 10061] No connection could be made because the target machine actively refused it"<br>ciclos: 1 fila con fuente "regla (respaldo)" (la regla del Avance 5 decidió). | tests/test_llm.py::test_ollama_detenido_cae_a_la_regla_y_registra_error_llm; tests/test_llm.py::test_tiempo_agotado_es_error_llm | **OK** |
| 4 | JSON inválido del LLM | texto que no es JSON: Ollama simulado (httpx.MockTransport) devuelve message.content = 'Creo que conviene comprar porque el mercado {sube'.<br>JSON con acción fuera del esquema: Ollama simulado (httpx.MockTransport) devuelve message.content = '{"accion": "apalancar", "simbolo": "BTCUSDT", "fecha_vela": "2026-11-08", "justificacion":'. | texto que no es JSON: fuente "regla (respaldo)", propuesta "mantener", acción "mantener"; justificación "propuesta del LLM inválida (ValueError); regla del Avance 5: estimado -0.047 % ≤ umbral 0.10 %: efectivo".<br>JSON con acción fuera del esquema: fuente "regla (respaldo)", propuesta "mantener", acción "mantener"; justificación "propuesta del LLM inválida (ValidationError); regla del Avance 5: estimado -0.047 % ≤ umbral 0.10 %: efectivo". | errores: tipo "propuesta_invalida", vela 2026-11-08, detalle "ValueError: JSON inválido: Expecting value: line 1 column 1 (char 0); texto: 'Creo que conviene comprar porque el mercado {sube'"<br>errores: tipo "propuesta_invalida", vela 2026-11-08, detalle "ValidationError: 1 validation error for Propuesta accion   Input should be 'comprar', 'mantener' or 'vender' [type=literal_error, input_value='apalancar', input" | tests/test_llm.py::test_respuesta_fuera_de_esquema_es_propuesta_invalida (6 casos); tests/test_ciclo.py::test_propuesta_externa_invalida_cae_a_la_regla | **OK** |
| 5 | Clave de API incorrecta | GET /api/estado sin cabecera; GET /api/estado, POST /api/ciclo y POST /api/agente/iniciar con X-API-Key='clave-equivocada-xyz-987'; GET /api/salud sin clave; GET /api/estado con la clave correcta. | sin clave → 401 'falta la cabecera X-API-Key'; clave mala → 401 'clave incorrecta'; POST /api/ciclo con clave mala → 401; iniciar con clave mala → 401; /api/salud (pública) → 200; clave correcta → 200. | eventos: 4 filas tipo "acceso_rechazado" (p. ej. "clave ausente o incorrecta en /api/agente/iniciar"); ciclos: 0; modo: detenido. | tests/test_api.py::test_todo_lo_privado_exige_clave; tests/test_llm.py::test_401_deja_evento_acceso_rechazado | **OK** |
| 6 | Saldo insuficiente | (a) cuenta con 0.50 USDT y se pide comprar a 74,842.71 (nominal mínimo 1.0 USDT).<br>(b) cuenta con 1.00 USDT: pasa la regla 6 del riesgo, pero floor(1.00/74,842.71, 6 decimales) × precio < 1.0 USDT. | (a) riesgo: propuesta "comprar" → acción "mantener"; motivo "saldo insuficiente: 0.50 USDT no cubre el nominal mínimo de 1.0 USDT".<br>(b) Paper rechazó la orden: acción "mantener"; motivo "orden rechazada por el simulador: saldo insuficiente: con 1.00 USDT no se cubre el nominal mínimo de 1.0 USDT a 74,842.71". | (a) ciclos: vela 2026-11-08, accion "mantener", bloqueos ['saldo_insuficiente'], sin orden; errores: 0 filas (el riesgo frenó antes del Paper).<br>errores: tipo "paper", vela 2026-11-08, detalle "saldo insuficiente: con 1.00 USDT no se cubre el nominal mínimo de 1.0 USDT a 74,842.71"; ciclos: accion "mantener", bloqueos ['paper'], sin orden. | tests/test_ciclo.py::test_saldo_insuficiente_queda_registrado; tests/test_paper.py (saldo insuficiente); tests/test_riesgo.py (saldo) | **OK** |
| 7 | Evento duplicado (misma vela dos veces) | ciclo() tres veces con la misma vela 2026-11-08 (la segunda normal, la tercera con forzar=True), y luego registro.guardar_ciclo() directo con la misma fila. | 1.º: duplicado=False, acción "comprar", orden sí; 2.º: duplicado=True ("la vela 2026-11-08 ya se procesó; no se repite"); 3.º (forzado): duplicado=True; guardar_ciclo() directo devolvió False. | ciclos: 1 fila; ordenes: 1; cuenta tras el 1.º = cuenta tras el 3.º: True; tras el INSERT directo: ciclos 1, ordenes 1. | tests/test_ciclo.py::test_la_misma_vela_no_se_procesa_dos_veces; tests/test_api.py::test_ciclo_y_control_por_api | **OK** |
| 8 | Reinicio del backend | base SQLite en archivo temporal; ciclo con compra en la vela 2026-11-07; se cierra la base y se crea otro Agente sobre el mismo archivo; se repite la vela 2026-11-07 y luego llega la vela 2026-11-08. | antes del reinicio: unidades 0.659061, efectivo 0.03; al arrancar de nuevo: unidades 0.659061, efectivo 0.03, modo "activo"; vela repetida → duplicado=True; vela nueva → acción "vender", patrimonio 49,325.94 = efectivo + unidades × cierre. | eventos: 2 filas tipo "arranque" ("backend arriba; cuenta restaurada de SQLite (modo activo, 1 ciclos previos)"); ciclos: 1 antes, 1 tras repetir, 2 tras la vela nueva; ordenes: 2. | tests/test_ciclo.py::test_reinicio_del_backend_restaura_la_cuenta_y_no_duplica | **OK** |
| 9 | Botón de detención | se procesa la vela 2026-11-07; llega la vela 2026-11-08; se llama detener() (el botón del panel); se llama ciclo() y se deja correr el hilo Programador 0.4 s con revisión cada 0.05 s; después iniciar() y ciclo(). | modo tras detener: "detenido"; ciclo() → omitido=True ("agente detenido: no se procesan velas"); el hilo llamó a ciclo() 6 veces y su último resultado fue omitido=True; tras iniciar(): la vela 2026-11-08 se procesó (duplicado=False, acción "mantener"). | eventos: "detenido" ("detener: botón de detención; el ciclo no corre hasta volver a iniciar"); ciclos: 1 mientras estuvo detenido, 2 tras iniciar de nuevo. | tests/test_ciclo.py::test_pausar_detener_e_iniciar; tests/test_api.py::test_ciclo_y_control_por_api | **OK** |

## Comprobaciones de cada escenario

### 1. API de MEXC sin respuesta o con límite (429) — OK (492.6 ms)

- [x] descargar() hizo exactamente 3 intentos antes de rendirse
- [x] ErrorDatos dice '3 intentos' y '429'
- [x] quedó una fila en errores con tipo 'datos'
- [x] ningún ciclo ni orden registrados (no se decidió con dato inválido)
- [x] la API responde 503 (sin dato válido), no 200 con un dato inventado
- [x] segunda fila en errores tipo 'datos' con 'ConnectError'
- [x] sigue sin haber ciclos ni órdenes
- [x] cuenta intacta (50,000 USDT, sin posición)

### 2. Dato atrasado — OK (13.9 ms)

- [x] validar() rechaza la serie con 'dato atrasado'
- [x] fila en errores tipo 'datos' con 'atrasado'
- [x] sin ciclos ni órdenes en la capa 1
- [x] la acción final es mantener con bloqueo 'dato_atrasado' aunque la propuesta fue comprar
- [x] no se ejecutó ninguna orden
- [x] la cuenta no cambió

### 3. Ollama detenido — OK (6408.5 ms)

- [x] disponible() es False y version() es None (no hay Ollama escuchando)
- [x] la llamada directa levanta ErrorLlm con 'sin respuesta'
- [x] el ciclo NO se detuvo: decidió la regla con fuente 'regla (respaldo)'
- [x] la justificación dice 'Ollama sin respuesta (ConnectError)' y cita la regla del Avance 5
- [x] fila en errores tipo 'llm' con 'ConnectError' y la fecha de la vela
- [x] se registró el modelo y cuánto se esperó (llm_ms), sin respuesta cruda

### 4. JSON inválido del LLM — OK (23.0 ms)

- [x] [texto que no es JSON] el ciclo decidió con la regla (fuente 'regla (respaldo)') y no se detuvo
- [x] [texto que no es JSON] fila en errores tipo 'propuesta_invalida' con el motivo
- [x] [texto que no es JSON] la justificación dice 'propuesta del LLM inválida'
- [x] [texto que no es JSON] la acción final es una de las tres permitidas
- [x] [JSON con acción fuera del esquema] el ciclo decidió con la regla (fuente 'regla (respaldo)') y no se detuvo
- [x] [JSON con acción fuera del esquema] fila en errores tipo 'propuesta_invalida' con el motivo
- [x] [JSON con acción fuera del esquema] la justificación dice 'propuesta del LLM inválida'
- [x] [JSON con acción fuera del esquema] la acción final es una de las tres permitidas

### 5. Clave de API incorrecta — OK (2505.9 ms)

- [x] sin clave y con clave mala → 401 en todas las rutas privadas probadas
- [x] el 401 no filtra la clave buena ni repite la mala
- [x] cada rechazo quedó como evento 'acceso_rechazado' (4) sin la clave recibida
- [x] con la clave mala no se corrió ningún ciclo ni cambió el modo
- [x] /api/salud es pública y no revela la clave
- [x] con la clave correcta la misma ruta responde 200

### 6. Saldo insuficiente — OK (17.0 ms)

- [x] (a) acción final mantener con bloqueo 'saldo_insuficiente'
- [x] (a) la cuenta sigue con 0.50 USDT y sin posición
- [x] (b) ErrorPaper 'saldo insuficiente' → acción mantener con bloqueo 'paper'
- [x] (b) fila en errores tipo 'paper' con la fecha de la vela
- [x] (b) la cuenta no cambió

### 7. Evento duplicado (misma vela dos veces) — OK (8.1 ms)

- [x] el primer ciclo se procesó y ejecutó una compra
- [x] el segundo y el tercero devuelven duplicado=True con la misma vela
- [x] sigue habiendo 1 ciclo y 1 orden; la cuenta no cambió
- [x] la clave única (fecha_vela PRIMARY KEY) rechaza el INSERT repetido: guardar_ciclo() → False y nada cambia

### 8. Reinicio del backend — OK (112.5 ms)

- [x] antes del reinicio había una compra ejecutada (posición abierta)
- [x] la cuenta restaurada desde SQLite es idéntica (efectivo, unidades, costos, base de compra, operaciones)
- [x] el modo 'activo' se conservó y el arranque quedó en eventos (2 arranques)
- [x] la vela ya procesada no se repite tras el reinicio: duplicado=True, 1 ciclo, 1 orden
- [x] la vela siguiente sí se procesa y el patrimonio se encadena con la posición restaurada

### 9. Botón de detención — OK (413.7 ms)

- [x] detener() deja el modo 'detenido' en SQLite y lo registra en eventos
- [x] ciclo() con vela nueva devuelve omitido=True y no escribe nada
- [x] el hilo Programador revisó varias veces y nunca procesó la vela
- [x] la cuenta no cambió mientras estuvo detenido
- [x] al iniciar de nuevo la vela pendiente se procesa una sola vez

