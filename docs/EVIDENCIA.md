# Índice de la evidencia (§16 "Demostración y entregables")

Estado al 1-dic-2026. Todo lo que está en `docs/evidencia/` se generó con el código del repo; lo que es **replay** (datos históricos de la
serie auditada, sin red) está separado de lo que es **en vivo** (ciclos reales contra MEXC). Ningún archivo contiene claves: la bitácora
registra los 401 sin guardar la clave recibida y los JSON del LLM no incluyen cabeceras.

## 1. Pruebas automatizadas (sin red)

| Qué | Dónde | Qué demuestra |
|---|---|---|
| 94 pruebas en verde | `backend/tests/` · correr `cd backend && python -m pytest` | contrato de variables y modelos (7), velas de MEXC (8), Paper con comisión, deslizamiento y niveles (9), riesgo con stop loss y take profit (11), ciclo (9), API (5), LLM con Ollama y Local IA simulados (25), replay y comparación (6), stop loss, take profit y fricciones de punta a punta (7: `test_sl_tp.py`: ciclo con fricción y niveles en la orden, migración del esquema viejo, `/api/salud` y `/api/estado` con SL/TP, replay que dispara el stop loss, comprar y mantener con comisión, `comparar.py --stop-loss`, `/api/comparacion` con un JSON viejo), los nueve escenarios de corrido (1: `test_errores.py`), el guion de la prueba de Local IA (2: `test_probar_localia.py`), robustez para días prendido (4: `test_robustez.py`). Ollama y Local IA se simulan con `httpx.MockTransport`, así que las pruebas no dependen de que estén instalados |
| Listado de pruebas por archivo | `docs/INFORME.md`, anexo A | mapa de cada escenario del §15 a su prueba |

## 2. Comparación de estrategias (§16) — replay

| Archivo | Qué demuestra |
|---|---|
| `docs/evidencia/comparacion.json` (copia de `backend/datos/comparacion.json`, que está fuera del repo) | la corrida del 1-dic-2026 con fricciones (`comparar.py --dias 120 --figura`, Ollama `llama3.2:3b`): las tres estrategias (sin LLM, con LLM Ollama, comprar y mantener) sobre la misma ventana de 120 días (2026-07-12 → 2026-11-08, dentro de la partición TE), mismo Paper y mismo riesgo; bloque `parametros` con capital 50,000 USDT, comisión 0.10 %, deslizamiento 0.05 %, stop loss 5 %, take profit 10 %, exposición 100 %, umbral 0.10 % y filtro SMA20. Resultado: sin LLM +3.53 % (patrimonio 51,767.14, 17 operaciones, win rate 47.1 %, drawdown −8.49 %, comisiones 1,797.98 USDT, 0 salidas por SL y 0 por TP, 0.3 ms, 11 rechazadas por el filtro SMA20); con LLM +1.98 % (50,989.65, 20 operaciones, win rate 30.0 %, drawdown −8.84 %, comisiones 2,019.76 USDT, 0 salidas por SL y 1 por TP, 2,226 ms, 17 rechazadas, 1 respaldo, coincide con la regla 64.2 %); comprar y mantener +16.99 % (58,495.00, drawdown −13.73 %, comisiones 108.50 USDT). Por estrategia: rendimiento neto, patrimonio final, operaciones, win rate, drawdown máximo, costos totales, salidas por stop loss y take profit, latencia media, propuestas por acción, rechazadas por motivo, respaldos, coincidencia con la regla y la curva diaria de patrimonio; bloque `llm` con proveedor, modelo, versión de Ollama (0.40.19) y hardware; párrafo de lectura; `generado_utc` |
| `docs/evidencia/comparacion.csv` | la tabla de métricas de esa corrida, una fila por estrategia (con columnas `costos_totales`, `salidas_stop_loss`, `salidas_take_profit`) |
| `docs/evidencia/comparacion_curvas.csv` | patrimonio diario de las tres curvas de esa corrida (fecha, sin_llm, con_llm, comprar_y_mantener) |
| `docs/evidencia/comparacion_sin_fricciones.json`, `.csv`, `_curvas.csv` | la corrida anterior del 28-nov con Ollama `llama3.2:3b`, **sin fricciones ni SL/TP** (costo 0 %, deslizamiento 0; antes se llamaba `comparacion.*`): sin LLM +8.95 % (17 operaciones, win rate 47.1 %, drawdown −6.69 %, 0.3 ms, 11 rechazadas), con LLM −2.46 % (25 operaciones, win rate 36.0 %, drawdown −10.34 %, 6,011 ms, 18 rechazadas, 0 respaldos, coincide 75.8 %), comprar y mantener +17.34 %. Queda como referencia; no es comparable una a una con la corrida nueva porque cambió el Paper (costos) y el riesgo (SL/TP) |
| `docs/evidencia/comparacion_localia.json`, `.csv`, `_curvas.csv` | la misma comparación con la estrategia con LLM corrida contra Local IA (`qwen2.5-coder:14b`), desde la red de la Ibero el 30-nov (`comparar.py --proveedor localia`, 120 ciclos en 531 s), también **sin fricciones ni SL/TP**: −1.24 %, 19 operaciones, win rate 42.1 %, drawdown −14.05 %, 4,416 ms por ciclo, 41 bloqueadas por el riesgo, 0 respaldos, coincide con la regla 53.3 %; las otras dos filas son idénticas a la corrida del 28-nov. No se pudo repetir con fricciones el 1-dic porque el gateway solo responde desde la red de la Ibero |
| `docs/evidencia/diagrama_arquitectura.png` | diagrama de la arquitectura (los siete pasos del ciclo con su módulo, la API privada, el panel y la evidencia), generado el 3-dic desde HTML con Edge; se incrusta en el README y en el informe §3 |
| `docs/evidencia/fig_comparacion.png` | la figura de las tres curvas con el rendimiento final anotado (la genera `comparar.py --figura`); regenerada el 1-dic con la corrida con fricciones |
| Panel, sección "Comparación de estrategias" | lo mismo leído por `GET /api/comparacion` (tabla con comisiones y salidas por SL/TP + curvas SVG + lectura); captura en `capturas/seccion_05_comparacion_de_estrategias.png` |

Se regenera con `cd backend && python comparar.py --dias 120 --figura` (≈ 12 min con Ollama en esta laptop: 120 llamadas al LLM).

## 3. Los nueve errores del §15

| Archivo | Qué demuestra |
|---|---|
| `docs/ERRORES.md` | qué hace el agente en cada uno de los nueve escenarios (mensaje, registro, qué operación se evita), con la prueba y el código que lo cubre |
| `docs/evidencia/errores.md` y `errores.json` | salida de `backend/demostrar_errores.py`: cada escenario provocado uno por uno (sin red: MEXC, Ollama y Local IA simulados) con la respuesta del agente y lo que quedó en las tablas `errores` y `eventos` |
| Panel, sección "Errores controlados" | los nueve escenarios con el conteo observado en la bitácora cargada |
| Pruebas | ver `docs/RUBRICA.md`, fila "Nueve escenarios" |

## 4. LLM local y segundo proveedor

| Archivo | Qué demuestra |
|---|---|
| `docs/evidencia/prueba_ollama_en_vivo.json` | `GET /api/llm?probar=true` con Ollama real: proveedor `ollama`, modelo `llama3.2:3b`, versión 0.40.19, hardware (AMD Ryzen 7 7445HS, 15.2 GB RAM, RTX 4050 Laptop 6 GB), modelos instalados, y una propuesta de prueba real (acción, justificación, latencia 6,459.8 ms) sin tocar la cuenta |
| `docs/evidencia/prueba_localia_desde_casa.json` | el mismo endpoint con `proveedor=localia` desde fuera de la Ibero: `disponible: false` y `ErrorLlm … ConnectTimeout` tras 21,029.7 ms. Demuestra que el segundo proveedor está configurado y que el fallo se maneja; la respuesta real de Local IA está en la fila siguiente |
| `docs/evidencia/prueba_localia_ibero.json` | salida de `backend/probar_localia.py` el 30-nov-2026 (18:58 UTC) desde la red de la Ibero: gateway `https://192.168.4.59:8443` (`nginx/1.30.6`) `disponible: true`, modelos `qwen2.5-coder:14b` y `qwen2.5-coder:14b-openclaw`, TLS verificado con la CA del kit y clave aceptada (sin 401); 2 de 2 propuestas reales con el pronóstico de la vela del 29-nov (*comprar* en 5,322.7 ms y en 8,662.7 ms, con su justificación: el 14B también razona mal el signo del estimado); cambio del proveedor activo a `localia` (HTTP 200), ciclo devuelto como duplicado porque la vela del 29-nov ya la había procesado Ollama (idempotencia por vela) y vuelta a `ollama` |
| `backend/certs/localia-root-ca.crt`, `HUELLA-SHA256.txt`, `LEEME.md` | CA pública del kit del profesor con su huella; la validación TLS nunca se apaga |
| Capturas `capturas/panel_llm.png` | ficha del LLM en el panel: los dos proveedores, pestañas, hardware y resultado de "Probar el LLM ahora" |

## 5. Ciclos en vivo (conexión real con MEXC; no es replay)

| Archivo | Qué demuestra |
|---|---|
| `docs/evidencia/ciclo_en_vivo.json` | respuesta de `POST /api/ciclo` del 28-nov-2026 (vela del 2026-11-28, cerrada 2026-11-29T00:00Z, cierre 59,376.18): las 22 variables, estimado −0.254 %, propuesta del LLM (`vender`, fuente `llm`, `ollama:llama3.2:3b`, 4,592.3 ms, respuesta cruda), veredicto del riesgo (`mantener`, bloqueo `sin_posicion`), cuenta y latencia total 5,783.6 ms |
| `docs/evidencia/estado_en_vivo.json` | `GET /api/estado` el 30-nov: modo activo, cuenta en 50,000 USDT, último ciclo (vela del 29-nov), conteos, límites vigentes y `programador` (hilo vivo, última revisión) |
| `docs/evidencia/bitacora_en_vivo.json` | `GET /api/bitacora` el 30-nov: los ciclos del 28 y 29-nov, cero órdenes, un error real tipo `datos` (30-nov 00:31 UTC, `MEXC sin respuesta válida tras 3 intentos (ConnectTimeout…)`: el escenario 1 del §15 ocurrido en vivo, sin decisión y con reintento en la siguiente revisión) y los eventos `arranque`, `llm` (proveedores, versión y hardware al arrancar), `activo`, `acceso_rechazado` (401 provocado a propósito) y los cambios de proveedor de la prueba de Local IA |
| `docs/evidencia/agente_export.json` | volcado completo de `agente.db` (estado, ciclos, órdenes, errores, eventos) al 30-nov; se vuelve a exportar antes de subir la entrega |
| `docs/evidencia/prueba_localia_ibero.json` (campo `ciclo.resultado.ciclo`) | el ciclo en vivo del 29-nov-2026 tal como lo devolvió el backend al pedirlo de nuevo (duplicado): vela del 2026-11-29 (cerrada 2026-11-30T00:00Z), cierre 60,015.69, estimado −0.319 %, Ollama propuso *comprar* en 13,338.6 ms, riesgo *mantener* por `filtro_sma20`, patrimonio 50,000 sin cambio, latencia total 14,933.1 ms; creado 2026-11-30T00:05:22Z por el backend en segundo plano |
| `docs/BITACORA.md` | el ciclo en vivo del 24-nov-2026 (escalón 2, solo regla: estimado −0.27 %, mantener, 556 ms; repetir → duplicado; sin clave → 401); ya no está en `agente.db` porque la base se recreó el 28-nov. También el del 30-nov-2026 (vela del 30-nov, cierre 59,607.11, estimado −0.006 %, Ollama propuso *comprar* en 8,615 ms, riesgo *mantener* por `filtro_sma20`, ciclo 9,281 ms, patrimonio 50,000 sin cambio), procesado solo por el backend a las 19:40 UTC del 1-dic porque la laptop estuvo apagada en la noche |

Los ciclos en vivo son pocos porque la vela es diaria y no se acelera la frecuencia; los ≥ 20 ciclos válidos que pide el §16 están en el
replay (120 por estrategia, más las pruebas de 25 y 30 velas), identificado como tal. Se siguen acumulando ciclos en vivo hasta la entrega.

## 6. Capturas del panel (`docs/evidencia/capturas/`)

Las del 1-dic-2026 se tomaron con Playwright sobre Edge, con el backend sirviendo `frontend/dist` y Ollama corriendo, después del rediseño del panel (la decisión de hoy arriba y el ciclo de siete pasos); son las que incrusta el `README.md`:

| Archivo | Qué muestra |
|---|---|
| `panel_01_arriba.png` | la parte alta del panel: última vela cerrada, pronóstico del modelo, decisión final del agente, botones, cuenta Paper y el ciclo de siete pasos |
| `panel_1280_completo.png` | la página completa a 1280 px tras el rediseño |
| `panel_420_celular.png` | la página completa en ancho de celular (420 px) |
| `seccion_01_el_agente_en_paper.png` | la ficha del agente: modo, cuenta, último ciclo y los siete pasos (observar, validar, pronosticar, proponer, riesgo, ejecutar, registrar) con el dato real de cada uno y la justificación del LLM |
| `seccion_02_los_20_dias_que_ve_el_modelo.png` | la tira de los 20 rendimientos que entran al modelo, la barra del estimado y la marca del umbral |
| `seccion_03_bitacora__una_linea_por_vela_procesada.png` | la bitácora: una línea por vela (propuesta, fuente, acción, motivo), la tabla de órdenes con entrada, stop loss y take profit, y los últimos errores |
| `seccion_04_errores_controlados__los_nueve_escenario.png` | los nueve escenarios del §15 con el conteo observado en la base |
| `seccion_05_comparacion_de_estrategias.png` | la comparación del §16 con la corrida con fricciones: tabla (comisiones, salidas por SL/TP), curvas y lectura |
| `seccion_06_modelo.png` | la ficha del modelo versionado (v2, contrato de variables, métricas) |
| `seccion_07_paper_y_riesgo.png` | la ficha de Paper y riesgo: capital, comisión, deslizamiento, stop loss, take profit y los siete límites |
| `seccion_08_llm__ollama_local_y_local_ia.png` | la ficha del LLM: Ollama local y Local IA, pestañas, hardware, latencias y "Probar el LLM ahora" |

Las del 28-nov las generó el orquestador con el panel anterior al rediseño; se conservan como evidencia de ese día:

| Archivo | Qué muestra |
|---|---|
| `panel_1280.png` | el panel completo a 1280 px: pronóstico, ficha del agente con el último ciclo (chip de fuente LLM y justificación), bitácora, errores controlados, comparación |
| `panel_500.png` | el mismo panel en ancho de celular (las tablas se desplazan en horizontal sin romper la página) |
| `panel_llm.png` | la ficha del LLM: Ollama local y Local IA con punto verde/rojo, pestañas, hardware, "Probar el LLM ahora" |
| `panel_comparacion.png` | el último ciclo con la propuesta del LLM, los errores controlados y la sección "Comparación de estrategias" (tabla, curvas y lectura); es la captura que incrusta `docs/INFORME.md` |

## 7. Modelo y datos de la práctica

| Archivo | Qué demuestra |
|---|---|
| `backend/modelo/v2/modelo.json` (y `v1/`) | modelo y escalador versionados: coeficientes, intercepto, medias y desviaciones de X y de y, contrato de variables, sha256 de los datos, RMSE de TR/VA/TE y los del pronóstico cero, nota de que TE se evaluó una sola vez |
| `backend/modelo/exportar.py` | reajusta y verifica contra la práctica (RMSE VA v1 0.024277, v2 0.024243) |
| `backend/modelo/datos_entrenamiento/` | serie auditada (3,000 velas diarias hasta 2026-11-08), ventanas, particiones TR/VA/TE del Avance 1, reglas del Avance 5, versión final |
| Evidencia de entrenamiento en T4 | en la entrega de la práctica (Avance 2, en equipo con Luis Enrique López Salazar); aquí solo se reutiliza el modelo aprobado |

## 8. Documentos

`README.md` (instalación y uso) · `docs/INFORME.md` (informe breve de entrega) · `docs/RUBRICA.md` (cada subcriterio y dónde está) ·
`docs/BITACORA.md` (qué se hizo cada día) · `docs/ERRORES.md` (los nueve errores) · `frontend/README.md` (el panel) · `backend/.env.example` (configuración sin valores).
