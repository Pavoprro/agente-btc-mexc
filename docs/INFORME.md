# Agente de IA financiero en modo Paper: BTC/USDT en MEXC con modelo de la práctica y LLM local

**Informe breve del proyecto final** · Deep Learning para Finanzas con Agente de IA  
**Autor:** Juan Pablo Escalera Boites (proyecto individual)  
**Materia:** Ciencia de Datos Aplicada a la Economía · Universidad Iberoamericana León  
**Profesor:** Rubén Miguel Rodríguez Rangel  
**Fecha:** 1 de diciembre de 2026 (entrega en Moodle: 1 de diciembre de 2026)  
**Repositorio:** https://github.com/Pavoprro/agente-btc-mexc · rama `main`, etiqueta `entrega-1dic` (el zip entregado es `git archive entrega-1dic`; sin `.env` ni claves)  

---

## 1. Resumen

Construí un agente que, cada vez que cierra una vela diaria de BTC/USDT en MEXC, consulta el modelo de regresión de la práctica (versión final v2 del Avance 5), le pide una propuesta a un LLM que corre en mi laptop con Ollama, la valida contra un esquema cerrado, la pasa por siete controles deterministas de riesgo (con stop loss 5 % y take profit 10 % fijados al comprar), la ejecuta en un simulador propio (Paper, 50,000 USDT, comisión 0.10 % y deslizamiento 0.05 %) y deja todo en SQLite. El panel en React + TypeScript muestra la decisión, controla el agente (iniciar, pausar, detener, liquidar) y enseña la bitácora, los nueve errores del §15 y la comparación del §16. No existe ninguna ruta hacia órdenes reales.

Lo que entrego, en cifras: 94 pruebas automatizadas sin red; dos proveedores de LLM intercambiables sin reiniciar (Ollama local `llama3.2:3b`, probado en vivo, y Local IA, el servidor del profesor, probado en vivo en la Ibero el 30-nov, 2 de 2); cuatro ciclos en vivo contra MEXC (24, 28, 29 y 30 de noviembre); un replay de 120 ciclos por estrategia sobre la partición TE, con sin LLM +3.53 %, comprar y mantener +16.99 % y con LLM +1.98 %, todo neto de comisión 0.10 % y deslizamiento 0.05 % y con stop loss y take profit (el replay con el 14B de Local IA, corrido en la Ibero el 30-nov, dio −1.24 %, pero fue sin fricciones ni stop loss / take profit, así que queda como referencia y no se compara uno a uno); y los nueve errores provocados y registrados. La conclusión honesta es la misma que en la práctica: el modelo no supera al pronóstico cero en TE, así que el agente es un ejercicio de ingeniería del ciclo completo con controles, no una estrategia rentable; el LLM de 3B cumple el contrato de formato (1 respaldo en 120 ciclos) pero no aporta valor en rendimiento: coincide con la regla en 64 % de los ciclos, opera más (20 operaciones contra 17), acierta menos (win rate 30 % contra 47 %) y rinde menos (+1.98 % contra +3.53 %).

## 2. De dónde viene el modelo

El modelo es el de la práctica (Avances 1–5, capítulos 7–11), hecha en equipo con Luis Enrique López Salazar. En el Avance 2 se comparó, en Colab con Tesla T4, una regresión lineal contra MLP y LSTM sobre los 20 rendimientos diarios más recientes; ganó la lineal por menor RMSE en VA. En el Avance 5 (cap. 11) se le agregaron dos indicadores y quedó la versión final **v2**:

| | v1 (Avance 2) | **v2 (Avance 5, final)** | pronóstico cero |
|---|---|---|---|
| Entradas | `r_lag0 … r_lag19` (20) | 20 rezagos + `dist_sma20` + `vol20` (22) | — |
| RMSE VA | 0.024277 | **0.024243** | 0.024354 |
| RMSE TE (una sola evaluación) | 0.022529 | **0.022435** | **0.022378** |

Objetivo: `y = close(t+1) / close(t) − 1`. `dist_sma20 = close/SMA20 − 1`; `vol20` = desviación muestral de los 20 rendimientos, sin anualizar. En TE el modelo **no supera al cero**: eso limita todo lo que sigue y lo digo desde aquí.

Regla de señal: la estrategia **C** del Avance 5, elegida con VA: comprar (100 % del efectivo) si el estimado para t+1 supera δ = 0.10 %; si no, efectivo. El filtro de la estrategia D (comprar solo con el cierre por encima de su SMA20) entra aquí como control de riesgo, no como parte del modelo.

El modelo y el escalador están versionados en `backend/modelo/v2/modelo.json`: coeficientes, intercepto, medias y desviaciones de X y de y (el StandardScaler), contrato de variables, sha256 de los datos de entrenamiento, métricas y la nota de que TE se evaluó una sola vez. `modelo/exportar.py` los regenera y comprueba que reproducen los RMSE de la práctica; en producción pronostica numpy, sin scikit-learn. El agente no reentrena nada.

## 3. Arquitectura y ciclo (§15, pasos 1–7)

![Diagrama de la arquitectura: un ciclo por vela diaria, de MEXC al registro en SQLite, con la API privada, el panel y la evidencia](evidencia/diagrama_arquitectura.png)

```
React + TS (panel)  ──X-API-Key──▶  FastAPI (backend)
                                       ├─ mexc.py       velas públicas de MEXC, validadas            (paso 1)
                                       ├─ variables.py  22 variables con la definición del entrenamiento (paso 2)
                                       ├─ modelo.py     v2 (numpy) → rendimiento estimado
                                       ├─ llm.py        Ollama local · Local IA · selector            (paso 3)
                                       ├─ ciclo.py      propuesta validada con pydantic, respaldo     (paso 4)
                                       ├─ riesgo.py     siete límites deterministas                   (paso 5)
                                       ├─ paper.py      simulador: saldo, posición, precisión del par (paso 6)
                                       ├─ registro.py   SQLite: ciclos, órdenes, errores, eventos     (paso 7)
                                       └─ replay.py     el mismo ciclo sobre la serie auditada, sin red (§16)
```

1. **Velas cerradas y validadas.** `GET /api/v3/klines` (público, sin cuenta), 60 velas, tres intentos con espera creciente (0.5, 1, 2 s) ante caída, 429 o 5xx. Se descarta la vela abierta; se exige orden, continuidad diaria, duración de un día, precios coherentes (0 < low ≤ open, close ≤ high) y antigüedad ≤ 36 h. Si algo falla, `ErrorDatos`: el ciclo no decide.
2. **Variables y pronóstico.** `variables.py` calcula los 20 rezagos y los dos indicadores exactamente como en el entrenamiento (prueba contra las ventanas del Avance 1 y la serie auditada, diferencia < 1e-12). `modelo.py` valida el contrato al cargar y estima.
3. **Propuesta.** El `Agente` arma un contexto (activo, fecha de vela, cierre, estimado, umbral, señal de la regla, dist_sma20, vol20, si está invertido, efectivo, unidades, patrimonio) y se lo pasa al proveedor activo del LLM. Sin LLM configurado, propone la regla.
4. **Validación.** La respuesta debe ser un JSON con `accion ∈ {comprar, mantener, vender}`, `simbolo`, `fecha_vela` y `justificacion` (3–400 caracteres). pydantic rechaza cualquier otra cosa; además se verifica que símbolo y fecha coincidan con la vela del contexto. Si falla, la regla decide con fuente "regla (respaldo)" y el error queda registrado.
5. **Riesgo determinista.** Siete reglas en orden fijo (sección 5), stop loss y take profit incluidos. La propuesta nunca las sustituye.
6. **Paper y registro.** Compra o venta en el simulador al cierre de la vela; una transacción en SQLite con el ciclo, la orden y la cuenta; clave única por `fecha_vela`, así que la misma vela nunca se procesa dos veces, tampoco tras reiniciar.
7. **UI y espera.** El panel muestra el resultado; un hilo revisa cada 5 minutos si cerró una vela nueva (00:00 UTC) y solo entonces corre el ciclo. No se acelera la frecuencia diaria.

## 4. LLM local con Ollama y la segunda opción (Local IA)

**Proveedor principal: Ollama en la laptop.** Ollama 0.40.19 en http://127.0.0.1:11434 con `llama3.2:3b`, elegido para que quepa en la GPU. Hardware registrado por el propio backend: AMD Ryzen 7 7445HS, 15.2 GB de RAM, NVIDIA GeForce RTX 4050 Laptop (6 GB). Latencias observadas: 4,592 ms en el ciclo en vivo del 28-nov, 6,460 ms en la prueba desde el panel, ≈ 6.0 s de media en el replay de 120 ciclos (con `num_predict` = 400). No hay inferencia en la nube: la URL es local y `GET /api/salud` reporta modelo, versión, hardware y última latencia.

**Prompt y esquema.** El mensaje del sistema fija el papel ("módulo de decisión de un agente en modo Paper"), las claves exactas de la respuesta, el límite de la justificación, que no puede comprar invertido ni vender sin posición, que no invente cifras y que no tiene acceso a límites ni claves. El mensaje del usuario es un JSON compacto con cierre, estimado en %, umbral, señal de la regla, dist_sma20, vol20 y la cuenta; **no** lleva las 22 variables crudas, ni límites de riesgo, ni claves. En Ollama se pide `format` = esquema JSON cerrado (cuatro claves, `accion` como enum), temperatura 0 y `num_predict` = 400 tokens; la justificación, que es texto libre, se recorta a 400 caracteres antes de validar (la acción, el símbolo y la fecha sí se validan tal cual); la respuesta cruda se guarda recortada a 2,000 caracteres en la columna `respuesta_llm`. El tope de tokens y el recorte vienen de un hallazgo de la primera corrida de la comparación: con 200 tokens el JSON se cortaba y 39 de 120 ciclos cayeron al respaldo por formato, no por el contenido de la propuesta.

**Validación y respaldo.** Si el proveedor no responde, tarda más del tiempo de espera o el modelo no está instalado (`ollama pull`), el error es de tipo `llm`; si responde pero el JSON no cumple el esquema o es de otra vela, es `propuesta_invalida`. En ambos casos decide la regla del Avance 5, la fuente queda como "regla (respaldo)" y se guarda la latencia que se esperó. Los datos del LLM se tratan como datos: nunca cambian reglas ni revelan nada. Es una decisión deliberada frente al §15 ("reintentos con espera creciente; al fallar, pausar nuevas decisiones"): esa pauta la aplico a MEXC, que es la dependencia de la que depende la decisión (tres intentos y, si falla, no se decide); al LLM no se le reintenta ni su caída detiene al agente porque es consultivo: la propuesta pasa de todos modos por el riesgo, el respaldo es la misma regla del Avance 5 que corre sin LLM, y una vela diaria no amerita esperar varios minutos a un modelo que no aporta rendimiento (§8). La caída queda registrada en `errores` y visible en el panel.

**Segunda opción: Local IA, el servidor del profesor.** Gateway HTTPS compatible con OpenAI en `https://192.168.4.59:8443` con `qwen2.5-coder:14b` (`POST /v1/chat/completions`, `response_format json_object`, `max_tokens` 256, temperatura 0, 240 s; con Ollama hubo que subir `num_predict` a 400 porque el 3B cortaba el JSON, el 14B de Local IA responde corto y 256 bastó en las pruebas en vivo). La CA pública del kit va en `backend/certs/` (con su huella SHA-256) y se usa como `verify=` de httpx: la validación TLS no se apaga nunca. La clave individual va solo en `backend/.env` (`LOCALIA_CLAVE`); la transcribí de una foto del kit y quedó validada en la Ibero el 30-nov (no hubo 401). Los errores del gateway tienen mensaje propio: 401 "revisa LOCALIA_CLAVE", 429 presupuesto por minuto, 503 ocupado, 504 más de 240 s.

**Probada en vivo el 30-nov-2026 en la red de la Ibero** (`probar_localia.py`, ≈ 12:58 de León, Wi-Fi de la escuela; `docs/evidencia/prueba_localia_ibero.json`). El gateway respondió (`nginx/1.30.6`, modelos listados `qwen2.5-coder:14b` y `qwen2.5-coder:14b-openclaw`), con TLS verificado contra la CA del kit y la clave aceptada. 2 de 2 propuestas con el pronóstico real de la vela del 29-nov: *comprar* en 5,323 ms y *comprar* en 8,663 ms (contra ≈ 6 s de `llama3.2:3b` en la laptop), ambas con la misma justificación: "El modelo predice una caída del 0.319% y la señal de la regla es efectiva, lo que sugiere una oportunidad de compra". El 14B razonó mal sobre el signo igual que el de 3B: el estimado es −0.319 % y la regla dice efectivo, y aun así propone comprar; el riesgo lo habría bloqueado por el filtro SMA20, como hizo con Ollama en el ciclo real de esa vela. Después el guion cambió el proveedor activo a `localia` (HTTP 200), pidió un ciclo y el backend lo devolvió como duplicado porque la vela del 29-nov ya la había procesado Ollama a las 00:05 UTC (idempotencia por vela), y regresó a `ollama`. Desde casa el gateway sigue sin responder (`ConnectTimeout` tras 21 s; `docs/evidencia/prueba_localia_desde_casa.json`): es una IP de la red de la escuela.

**Cambio sin reiniciar.** `SelectorLlm` tiene los dos proveedores y uno activo (`LLM_PROVEEDOR` al arrancar); `POST /api/llm/proveedor?nombre=localia` lo cambia y deja un evento; el panel lo hace con dos pestañas y tiene "Probar el LLM ahora" (`GET /api/llm?probar=true`), que pide una propuesta con el último pronóstico real sin tocar la cuenta.

Una observación del ciclo en vivo del 28-nov: el LLM respondió en formato y citó las cifras, pero razonó mal ("el cierre de −0.254 % supera el umbral de −0.1 %": confundió el estimado con el cierre y el signo del umbral). Propuso *vender* sin posición; el riesgo lo tradujo a *mantener*. Es un modelo de 3B y por eso el diseño no le confía la decisión: la validación y el riesgo deciden.

## 5. Riesgo y control humano

Límites fijados antes de la prueba en `config.py` / `.env`; el LLM no los ve y la UI solo los muestra.

| Orden | Regla | Resultado |
|---|---|---|
| 1 | Dato atrasado: más de 36 h desde el cierre de la vela | no se opera (mantener) |
| 2 | Stop loss / take profit: con posición abierta, el cierre está 5 % abajo o 10 % arriba del precio de entrada | se vende toda la posición, diga lo que diga la propuesta |
| 3 | Acción imposible: comprar con posición abierta o vender sin posición | mantener (sin apalancamiento ni cortos) |
| 4 | Pérdida diaria: patrimonio cayó más de 5 % frente al ciclo anterior | compras bloqueadas ese día; vender sigue permitido |
| 5 | Filtro de tendencia del Avance 5: cierre por debajo de su SMA20 | no se compra |
| 6 | Exposición: una compra usa como máximo 100 % del efectivo | fracción de la orden |
| 7 | Saldo: el efectivo no cubre el nominal mínimo (1 USDT) | compra bloqueada |

**Stop loss, take profit y tamaño, fijados antes de cada operación.** Al comprar, el Paper deja escritos en la orden el precio de entrada (ya con deslizamiento), el precio de stop loss (entrada × 0.95) y el de take profit (entrada × 1.10); el panel los muestra mientras la posición está abierta y la bitácora los conserva. El tamaño es `exposicion_max` del efectivo (100 % en esta versión: una sola posición, sin apalancamiento). ¿Por qué 5 % y 10 %? La volatilidad diaria de 20 días del BTC en la serie ronda 2.3 %, así que un stop a 5 % son unas dos desviaciones diarias: no lo dispara el ruido de un día normal, pero sí una caída de verdad; el take profit al doble (relación 2:1) hace que una ganancia pague dos pérdidas al stop. Los dos se evalúan al cierre de la vela diaria, que es la única observación que el agente tiene; no hay stop intrabarra, y el replay se evalúa exactamente igual, así que lo que se ve en el backtest es lo que hace el agente en vivo.

Paper: 50,000 USDT iniciales, comisión 0.10 % por operación (la tarifa taker de MEXC spot; la práctica usaba la misma), deslizamiento 0.05 % en contra en cada ejecución (se compra un poco más caro y se vende un poco más barato que el cierre), cantidad con 6 decimales redondeada hacia abajo, precio con 2, nominal mínimo 1 USDT, sin apalancamiento ni cortos. Las dos cosas se pueden poner en 0 por configuración para reproducir las cifras del §15 sin costos, pero la comparación del §8 se reporta con ellas. Ejecución al cierre de la vela t, que en MEXC es la apertura de t+1 (BTC cotiza 24/7; comprobado en el Avance 4). Rechazos y ejecuciones quedan en `errores` y `ordenes`.

### Reglas de operación: entradas, dirección, salidas e invalidación

Lo pongo junto porque es lo que un revisor quiere ver de corrido, y es lo mismo que corre en el replay del §8:

- **Entrada.** Se compra al cierre de la vela t cuando el estimado del modelo para t+1 supera el umbral de +0.10 % (elegido con VA en el Avance 5), el cierre está por encima de su SMA20 y no hay posición abierta. El LLM puede proponer otra cosa, pero la compra solo pasa si el riesgo la deja.
- **Dirección.** Solo long. No es una limitación técnica sino una decisión: el modelo pronostica el rendimiento del cierre siguiente y en TE no supera al pronóstico cero, así que abrir cortos sería apostar dos veces sobre la misma señal débil; además el Paper imita el spot de MEXC, donde no hay cortos sin préstamo, y la práctica (caps. 9 a 11) se construyó en largo o efectivo. Si algún día el modelo sí ganara al cero en las dos direcciones, el corto se añadiría como una tercera acción con su propio stop.
- **Salidas.** Tres, y en este orden: stop loss (−5 % desde la entrada), take profit (+10 %) y la señal del modelo (estimado por debajo del umbral: la regla propone vender y el riesgo la ejecuta). Las tres cierran toda la posición al cierre de la vela. La cuarta salida es humana: *Liquidar* desde el panel.
- **Invalidación.** Una señal de compra se invalida si el dato llegó tarde (más de 36 h), si el cierre cayó por debajo de la SMA20, si el patrimonio perdió más de 5 % frente al ciclo anterior, si el efectivo no cubre el nominal mínimo, o si la respuesta del LLM no pasa la validación (entonces decide la regla, no el LLM). Cada invalidación queda en la columna `bloqueos` del ciclo con su motivo en texto.
- **Consistencia con el backtest.** `replay.py` usa `Agente.ciclo()`, el mismo Paper y el mismo `riesgo.evaluar()` que el ciclo en vivo; no hay una versión "de backtest" de las reglas. Las pruebas `test_replay.py` y `test_comparar.py` corren el mismo código.

Control humano: *Iniciar* (modo activo: el ciclo corre solo cuando cierra una vela), *Pausar* (se conserva la posición, no se procesan velas), *Detener* (botón de detención: nada corre hasta volver a iniciar) y *Liquidar*, definida aparte: detener no vende; liquidar vende toda la posición al último cierre válido y queda como orden humana. Todo exige la API key.

## 6. Persistencia e idempotencia

SQLite en `backend/datos/agente.db` (fuera del repo) con cinco tablas: `estado` (modo, cuenta, última vela), `ciclos` (un renglón por vela con cierre, variables, estimado, propuesta, fuente, justificación, acción, motivo, bloqueos, orden, cuenta, latencia, modelo, `llm`, `llm_ms`, `respuesta_llm`), `ordenes`, `errores` (tipo `datos` / `llm` / `propuesta_invalida` / `paper` / `programador`) y `eventos` (cambios de modo, arranque, llm, liquidar, `acceso_rechazado`). `fecha_vela` es clave primaria de `ciclos` y el ciclo, la orden y la cuenta se escriben en una sola transacción: si la vela ya existe, no se escribe nada y la API responde `duplicado`. Al reiniciar, el `Agente` restaura la cuenta y el último precio desde la base y registra el evento `arranque`; las columnas nuevas del escalón 3 se agregan con `ALTER TABLE` sin perder datos. Pruebas: reinicio con la misma base no duplica; replay de 25 velas repetido no cambia nada; la migración sobre una base vieja funciona.

Para dejarlo prendido días (revisión del 29-nov): el hilo del programador y la API comparten una sola conexión a SQLite, así que `Registro` serializa cada método con un cerrojo (sin él, el `commit` de un evento desde otro hilo, por ejemplo un 401, podía confirmar a medias la transacción del ciclo); el hilo sobrevive aunque ni la tabla de errores se deje escribir y `/api/estado` reporta si sigue vivo y cuándo revisó por última vez; y una vela cuenta como cerrada solo un minuto después de su cierre, por si el reloj de la laptop va adelantado respecto a MEXC.

## 7. Los nueve errores del §15

Los provoca uno por uno `backend/demostrar_errores.py` (sin red) y deja la salida en `docs/evidencia/errores.md` y `errores.json`; el detalle de cada uno está en `docs/ERRORES.md`. Resumen:

| # | Escenario | Qué hace el agente | Dónde queda | Prueba |
|---|---|---|---|---|
| 1 | API sin respuesta o con límite | tres intentos con espera creciente; luego `ErrorDatos`, 503 en la API, no se decide; el programador reintenta en la siguiente revisión. Ocurrió de verdad en vivo el 30-nov a las 00:31 UTC (`ConnectTimeout` en el handshake TLS con MEXC): quedó en `errores`, no se decidió nada y la siguiente revisión siguió normal (`docs/evidencia/bitacora_en_vivo.json`) | `errores` tipo `datos` | `test_reintenta_y_luego_falla_si_mexc_no_responde`, `test_503_sin_dato` |
| 2 | Dato atrasado | `validar` rechaza la serie si la última vela cerrada tiene > 36 h; el riesgo lo vuelve a comprobar | `errores` tipo `datos`; bloqueo `dato_atrasado` | `test_detecta_dato_atrasado`, `test_dato_atrasado_no_opera_y_queda_en_errores` |
| 3 | Ollama detenido | `ErrorLlm` (conexión, tiempo agotado, modelo no instalado); la regla decide con fuente "regla (respaldo)" | `errores` tipo `llm`; ciclo con `llm_ms` | `test_ollama_detenido_cae_a_la_regla_y_registra_error_llm`, `test_tiempo_agotado_es_error_llm`, `test_modelo_no_instalado_dice_ollama_pull` |
| 4 | JSON inválido | texto no JSON, claves faltantes, acción fuera del enum, otra vela o símbolo → `propuesta_invalida`; respaldo a la regla | `errores` tipo `propuesta_invalida` | `test_respuesta_fuera_de_esquema_es_propuesta_invalida` (parametrizada), `test_propuesta_externa_invalida_cae_a_la_regla` |
| 5 | Clave incorrecta | 401 en toda ruta privada (comparación en tiempo constante); el panel pide la clave de nuevo | `eventos` tipo `acceso_rechazado`, sin la clave | `test_todo_lo_privado_exige_clave`, `test_401_deja_evento_acceso_rechazado` |
| 6 | Saldo insuficiente | el riesgo bloquea la compra si el efectivo no cubre el nominal mínimo; el Paper la rechazaría igual (`ErrorPaper`) | bloqueo `saldo_insuficiente` o `errores` tipo `paper` | `test_saldo_insuficiente_queda_registrado`, `test_saldo_insuficiente` (Paper) |
| 7 | Evento duplicado | la misma vela responde `duplicado` y no se vuelve a ejecutar nada (clave única + transacción) | respuesta `duplicado` con el ciclo previo | `test_la_misma_vela_no_se_procesa_dos_veces`, `test_replay_de_mas_de_20_velas_es_idempotente` |
| 8 | Reinicio del backend | la cuenta y el modo se restauran de SQLite; la vela ya procesada no se repite | evento `arranque` | `test_reinicio_del_backend_restaura_la_cuenta_y_no_duplica`, `test_migracion_agrega_columnas_a_base_vieja` |
| 9 | Botón de detención | modo `detenido`: el ciclo responde `omitido`, el programador no procesa; la posición se muestra y no se liquida sola | evento `detenido` | `test_pausar_detener_e_iniciar`, `test_ciclo_y_control_por_api` |

En los nueve casos hay mensaje útil, registro y ninguna operación indebida. El panel los lista en "Errores controlados" con el conteo observado en la bitácora.

## 8. Evaluación (§16): sin LLM, con LLM y comprar y mantener

**Diseño.** `replay.py` recorre una ventana de la serie auditada (cierres diarios de MEXC hasta el corte del Avance 5) vela por vela con el mismo `Agente.ciclo()`, el mismo Paper y el mismo riesgo que corren en vivo, sobre un registro en memoria; al final liquida al último cierre para comparar en efectivo (§9). Las tres estrategias usan el mismo periodo y los mismos costos. Parámetros de esta corrida (1-dic-2026, Ollama `llama3.2:3b`): capital 50,000 USDT, comisión 0.10 % y deslizamiento 0.05 % por operación, stop loss 5 % y take profit 10 % fijados al comprar y evaluados al cierre diario, exposición 100 %, umbral 0.10 %, filtro SMA20. Ventana: **120 días, 2026-07-12 → 2026-11-08**, dentro de la partición TE (2025-08-20 → 2026-11-07 como fechas de emisión; cada vela apunta al cierre del día siguiente, así que el 2026-11-08 es la última fecha objetivo de TE), que el modelo nunca vio. Es replay y así se identifica; nada de esto toca la base de la conexión en vivo.

| Estrategia | Rendimiento neto | Patrimonio final | Drawdown máx. | Win rate | Operaciones | Comisiones | Salidas SL / TP | Latencia media / ciclo | Rechazadas por riesgo | Respaldos | Coincide con la regla |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Sin LLM (regla C + riesgo) | **+3.53 %** | 51,767.14 | −8.49 % | 47.1 % | 17 | 1,797.98 USDT | 0 / 0 | 0.3 ms | 11 (filtro SMA20) | — | — |
| Con LLM (Ollama `llama3.2:3b` + riesgo) | **+1.98 %** | 50,989.65 | −8.84 % | 30.0 % | 20 | 2,019.76 USDT | 0 / 1 | 2,226 ms | 17 (filtro SMA20; además 1 salida forzada por take profit) | 1 | 64.2 % |
| Comprar y mantener | **+16.99 %** | 58,495.00 | −13.73 % | 100 % (1 op.) | 1 | 108.50 USDT | — | 0 | 0 | — | — |

**Corridas anteriores, sin fricciones ni SL/TP (28 y 30-nov).** Antes de agregar comisión, deslizamiento, stop loss y take profit, la comparación se corrió con costo 0 %, deslizamiento 0 y sin niveles de salida. Las dejo como referencia; no son comparables una a una con la tabla de arriba porque cambió el Paper (costos) y el riesgo (SL/TP):

| Estrategia (sin fricciones ni SL/TP) | Rendimiento | Patrimonio final | Drawdown máx. | Win rate | Operaciones | Latencia media / ciclo | Rechazadas por riesgo | Respaldos | Coincide con la regla |
|---|---|---|---|---|---|---|---|---|---|
| Sin LLM (regla C + riesgo), 28-nov | +8.95 % | 54,475.79 | −6.69 % | 47.1 % | 17 | 0.3 ms | 11 (filtro SMA20) | — | — |
| Con LLM (Ollama `llama3.2:3b` + riesgo), 28-nov | −2.46 % | 48,772.45 | −10.34 % | 36.0 % | 25 | 6,011 ms | 18 (filtro SMA20) | 0 | 75.8 % |
| Con LLM (Local IA `qwen2.5-coder:14b` + riesgo), 30-nov en la Ibero | −1.24 % | 49,378.07 | −14.05 % | 42.1 % | 19 | 4,416 ms | 41 (filtro SMA20) | 0 | 53.3 % |
| Comprar y mantener, 28-nov | +17.34 % | 58,670.74 | −13.60 % | 100 % (1 op.) | 1 | 0 | 0 | — | — |

![Curvas de patrimonio diario de las tres estrategias en el replay de 120 días](evidencia/fig_comparacion.png)

Figura: `docs/evidencia/fig_comparacion.png` (curvas de patrimonio diario de las tres estrategias, regenerada el 1-dic con fricciones). Datos de la corrida nueva: `docs/evidencia/comparacion.json`, `comparacion.csv`, `comparacion_curvas.csv` (copia de `backend/datos/`, que el panel lee por `GET /api/comparacion`; el JSON trae el bloque `parametros` con comisión, deslizamiento, stop loss y take profit). Corridas anteriores sin fricciones: `docs/evidencia/comparacion_sin_fricciones.json`, `.csv` y `_curvas.csv` (la de Ollama del 28-nov, que antes se llamaba `comparacion.*`) y `docs/evidencia/comparacion_localia.json`, `.csv` y `_curvas.csv` (la de `comparar.py --proveedor localia`, corrida en la Ibero el 30-nov; sus filas sin LLM y comprar y mantener coinciden con la del 28-nov, como debe ser: misma ventana, mismo Paper sin costos).

**Lectura.** En esta ventana BTC subió y comprar y mantener ganó más que la regla (+16.99 % contra +3.53 %), con más caída máxima (−13.73 % contra −8.49 %): la regla estuvo en efectivo buena parte del tiempo (75 de 120 ciclos propuso mantener y el filtro SMA20 bloqueó 11 compras) y eso recorta el drawdown a costa del rendimiento. Las fricciones se comen buena parte de lo que la regla ganaba sin costos: pasó de +8.95 % a +3.53 % porque en 17 operaciones pagó 1,797.98 USDT de comisión y deslizamiento, 3.6 % del capital inicial, mientras comprar y mantener pagó 108.50 USDT por su única compra. El stop loss no se disparó ni una vez en 120 ciclos: la regla vende antes, en cuanto el estimado baja del umbral, sin esperar a perder 5 % desde la entrada; el take profit tampoco con la regla sola. Es lo esperable de un modelo que en TE no supera al pronóstico cero: la regla redistribuye el riesgo, no predice, y cada entrada y salida cuesta.

**¿Aporta valor el LLM?** No, en esta ventana. Con el mismo contexto que la regla, el LLM propuso comprar 37 veces (la regla 28) y vender 20 (la regla 17): coincidió con la regla en 64.2 % de los ciclos y en el 36 % restante se apartó, casi siempre hacia operar más. El resultado fue más operaciones (20 contra 17), más comisiones (2,019.76 contra 1,797.98 USDT), peor win rate (30.0 % contra 47.1 %), un poco más de caída máxima (−8.84 % contra −8.49 %) y menos rendimiento (+1.98 % contra +3.53 %); el riesgo tuvo que bloquear 17 compras bajo la SMA20 (contra 11). El take profit se disparó una vez con el LLM: una posición llegó a +10 % desde la entrada y el riesgo la cerró, diga lo que diga la propuesta; el stop loss, ninguna vez en ninguna estrategia. El formato casi lo cumplió: 1 respaldo en 120 ciclos (una respuesta que no pasó la validación, registrada como `propuesta_invalida`; decidió la regla), contra 0 en la corrida del 28-nov y 39 en la primera de todas, con 200 tokens, por JSON cortado. Lo que se puede decir con independencia de estas cifras: el LLM recibe el mismo estimado y la misma señal que la regla, así que en el mejor caso la repite; cuando se aparta, es sin información adicional. Multiplica la latencia por miles (de décimas de milisegundo a segundos: 2,226 ms de media en esta corrida, 6,011 ms en la del 28-nov), lo que es irrelevante con velas diarias pero sería un problema con frecuencias altas. Su aporte real en este proyecto es la justificación legible en la bitácora y el ejercicio de integrarlo con contrato estricto, respaldo y riesgo; no mejora el rendimiento, y el protocolo no lo exige.

**El mismo replay con el modelo del profesor (sin fricciones; queda como referencia).** Corrí la estrategia con LLM una segunda vez con Local IA (`qwen2.5-coder:14b`, 14B contra 3B) desde la red de la Ibero el 30-nov, todavía con costo 0 %, sin deslizamiento y sin stop loss ni take profit: 120 ciclos en 531 s, 0 respaldos, latencia media 4,416 ms (más rápido que el 3B en mi laptop en la corrida de ese día, 6,011 ms). El resultado fue −1.24 %, con 19 operaciones, win rate 42.1 % y drawdown −14.05 %: un poco mejor que el 3B sin fricciones (−2.46 %) en rendimiento, peor en caída máxima, y las dos abajo de la regla sola en esa misma configuración (+8.95 %). El 14B coincidió con la regla solo en 53.3 % de los ciclos (el 3B, 75.8 % ese día) y el riesgo le bloqueó 41 compras bajo la SMA20 (contra 18): propone comprar con más frecuencia, aunque el estimado sea negativo, y en las dos pruebas en vivo dio la misma justificación contradictoria (§4). No pude repetir esta corrida con las fricciones porque hoy, 1-dic, no estoy en la red de la Ibero y el gateway solo responde desde ahí; queda como pendiente (§12). Un modelo cinco veces más grande no cambió la conclusión: con el mismo estimado y la misma señal que la regla, el LLM no agrega información y sí agrega latencia y operaciones.

**Límites de la evaluación.** Una ventana de 120 días es una sola trayectoria: no es evidencia estadística de que una estrategia sea mejor. Es replay, con ejecución al cierre, y las fricciones son supuestos: comisión taker 0.10 % (la de MEXC spot) y deslizamiento fijo 0.05 % por operación, sin libro de órdenes ni impacto de mercado; el stop loss y el take profit se evalúan solo al cierre diario (sin intrabarra). Sigue siendo optimista, menos que con costo 0. El modelo no supera al cero en TE, así que cualquier diferencia entre estrategias es sobre todo cuánto tiempo estuvieron invertidas. Con temperatura 0 el LLM es determinista para un mismo contexto, pero cambiar de modelo o de prompt cambiaría la fila "Con LLM".

## 9. En vivo contra replay

| | En vivo | Replay |
|---|---|---|
| Datos | MEXC en el momento, vela que acaba de cerrar | serie auditada (`btcusdt_1d_auditado.csv`, cierres de MEXC hasta 2026-11-08) |
| Base | `backend/datos/agente.db` | registro en memoria, aparte |
| Ciclos | 24-nov-2026 (escalón 2, solo regla: vela del 23-nov, cierre 61,279.98, estimado −0.27 %, mantener, 556 ms) y 28-nov-2026 (con Ollama: vela del 28-nov, cierre 59,376.18, estimado −0.254 %, LLM *vender* en 4,592 ms → riesgo *mantener*, 5,784 ms) y 29-nov-2026 (con Ollama: vela del 29-nov, cierre 60,015.69, estimado −0.319 %, LLM *comprar* en 13,339 ms → riesgo *mantener* por el filtro SMA20, dist_sma20 −5.77 %, 14,933 ms; patrimonio 50,000 sin cambio) y 30-nov-2026 (con Ollama: vela del 30-nov, cierre 59,607.11, estimado −0.006 %, LLM *comprar* en 8,615 ms → riesgo *mantener* por el filtro SMA20, 9,281 ms; patrimonio 50,000 sin cambio; procesado solo por el backend a las 19:40 UTC del 1-dic, porque la laptop estuvo apagada en la noche); se acumulan hasta la entrega | 120 por estrategia en la comparación; 25 y 30 en las pruebas de idempotencia |
| Evidencia | `docs/evidencia/ciclo_en_vivo.json`, `estado_en_vivo.json`, `bitacora_en_vivo.json`, `prueba_ollama_en_vivo.json`, `prueba_localia_ibero.json` (trae el ciclo del 29-nov tal como lo devolvió el backend); `docs/BITACORA.md` | `backend/datos/comparacion.*`, `docs/evidencia/fig_comparacion.png` |

Los ciclos en vivo son pocos porque la vela es diaria y no la aceleré para aparentar observaciones nuevas; los 20 ciclos válidos del §16 están en el replay, identificado como tal. El del 29-nov lo procesó solo el backend en segundo plano (sin ventana abierta) a las 00:05 UTC del 30-nov, que era el objetivo de dejarlo prendido; el del 30-nov también lo procesó solo, pero hasta las 19:40 UTC del 1-dic, al prender la laptop (estuvo apagada en la noche; la vela tenía menos de 36 h, así que no contó como dato atrasado); el del 24-nov queda en la evidencia exportada porque la base se recreó el 28-nov al migrar el esquema.

![Panel en vivo del 28-nov-2026: último ciclo con la propuesta del LLM, errores controlados y comparación](evidencia/capturas/panel_comparacion.png)

## 10. Seguridad y secretos

- Toda ruta que decide, muestra estado o cambia configuración exige `X-API-Key` (comparación en tiempo constante); solo `/api/salud` es pública y no revela secretos. Cada 401 queda en `eventos` como `acceso_rechazado` sin guardar la clave recibida.
- La clave vive en `backend/.env`, ignorado por git; `backend/.env.example` no trae valores. El panel la pide en pantalla y la guarda solo en `sessionStorage` de la pestaña; no hay secretos en React ni en variables `VITE_*`. `arrancar.bat` la pasa una sola vez en el fragmento `#clave=` de la URL, que no sale del navegador.
- La clave de Local IA (`LOCALIA_CLAVE`) va solo en `.env`; la CA de `backend/certs/` es pública y la validación TLS nunca se desactiva. `LLM_CLAVE` existe por si Ollama queda detrás de un gateway con clave (se manda como Bearer), vacía en local.
- El LLM no recibe claves ni límites (hay prueba que inspecciona el payload) y su salida se trata como datos. No hay clave de MEXC de ningún tipo ni ruta de órdenes; `mexc.py` solo lee. CORS solo al panel.

## 11. Reproducibilidad en cinco pasos

1. Clonar el repo. En Windows, doble clic en `arrancar.bat` (crea el entorno, exporta el modelo, genera `backend/.env` con una clave, compila el panel y abre http://localhost:8765). A mano: `cd backend && python -m venv .venv && source .venv/Scripts/activate && pip install -r requirements.txt && python modelo/exportar.py` (en Linux/mac: `source .venv/bin/activate`), `cp .env.example .env` con `API_KEY`, `uvicorn app.main:crear_app --factory --port 8765`; `cd frontend && npm install && npm run build`.
2. LLM: `winget install Ollama.Ollama` (o ollama.com), `ollama pull llama3.2:3b`, `LLM_MODELO=llama3.2:3b` en `backend/.env`; reiniciar. Opcional: `LOCALIA_CLAVE` para el servidor del profesor (solo en la Ibero).
3. Pruebas: `cd backend && python -m pytest` → 94 en verde, sin red.
4. Comparación y errores: `PYTHONUTF8=1 python comparar.py --dias 120 --figura` (≈ 12 min con Ollama; `--sin-llm` sin él) y `PYTHONUTF8=1 python demostrar_errores.py` (el `PYTHONUTF8=1` evita el error de codificación de la consola de Windows).
5. Panel: *Iniciar*, *Correr un ciclo ahora*, ficha del LLM con *Probar el LLM ahora*, secciones de bitácora, errores controlados y comparación. Exportar evidencia con `GET /api/bitacora?n=500` y `GET /api/estado`.

## 12. Pendientes y qué cambiaría

- **Local IA**: ya probada en vivo el 30-nov (§4, `docs/evidencia/prueba_localia_ibero.json`); el replay con Local IA quedó corrido ese día, pero sin fricciones ni stop loss / take profit (§8, `docs/evidencia/comparacion_localia.json`).
- **Repetir la comparación con fricciones usando Local IA** (`comparar.py --proveedor localia`, ya con comisión 0.10 %, deslizamiento 0.05 %, SL 5 % y TP 10 %) cuando vuelva a estar en la red de la Ibero; hoy, 1-dic, no estoy ahí y el gateway no responde desde fuera.
- **Más ciclos en vivo**: ya van cuatro (24, 28, 29 y 30-nov); el backend sigue en segundo plano con `instalar_autoarranque.bat` (lanzador en la carpeta Inicio, como Ollama) para no perder el cierre de las 00:00 UTC, y la bitácora se vuelve a exportar con cada vela nueva.
- Qué cambiaría con más tiempo: un modelo que sí supere al cero (sin él, nada aguas abajo mejora); varias ventanas de replay o remuestreo por bloques para que la comparación tenga alguna dispersión y no una sola trayectoria; un LLM más grande (en Local IA, `qwen2.5-coder:14b`) para ver si la justificación mejora, sin esperar que mejore el rendimiento; fricciones menos planas (deslizamiento según la volatilidad o el libro de órdenes en vez de 0.05 % fijo, y stop loss intrabarra con velas de menor frecuencia); y probar la fila "Con LLM" con más de un prompt, porque con temperatura 0 el resultado depende por completo de cómo se le pide.

---

## 13. Qué me deja el proyecto

Lo digo como lo pienso. El bot no gana dinero y lo sabía desde la práctica: el modelo no le gana al pronóstico cero en la partición de prueba, y ninguna capa que le pongas arriba arregla eso. Lo que sí me llevo es otra cosa: la disciplina de que la decisión no la toma el modelo ni el LLM, la toma un bloque de reglas que no se puede saltar, y de que cada ciclo queda escrito con sus variables, su propuesta, el motivo y la orden, de forma que cualquiera puede reconstruir qué pasó y por qué. El stop loss y el take profit los agregué al final, cuando leí la rúbrica con calma, y fue de lo más útil: te obliga a decir antes de entrar cuánto estás dispuesto a perder.

Con el LLM pasó lo que esperaba y un poco más. Cumple el formato, razona en voz alta y cita las cifras, pero se equivoca de signo con frecuencia y propone comprar con un estimado negativo; el 14B del profesor lo hizo igual que el 3B de mi laptop. Si el riesgo no estuviera en medio, operaría peor que la regla sola. Lo dejo como módulo consultivo porque esa es la conclusión honesta de las pruebas, no porque no lo haya intentado.

El ejercicio de MEXC en demo, con apalancamiento, es el otro extremo: ahí sí se mueve 20 % en minutos, pero porque multiplicas la exposición, no porque pronostiques mejor, y me liquidó una cuenta antes de salir bien en la segunda. Lo cuento en el informe de esa tarea. Las dos experiencias juntas me dejan clara la diferencia entre rendimiento y riesgo, que es lo que esta materia quería enseñar.

## Anexo A · Pruebas por archivo (94)

| Archivo | Pruebas |
|---|---|
| `test_variables_y_modelo.py` (7) | `test_rezagos_reproducen_las_ventanas_del_avance1`, `test_indicadores_con_la_definicion_del_avance5`, `test_modelo_v2_reproduce_rmse_de_va_del_avance5`, `test_modelo_v1_reproduce_rmse_de_va_del_avance1`, `test_los_modelos_no_tocan_te`, `test_variables_exigen_21_cierres`, `test_el_modelo_rechaza_variables_incompletas` |
| `test_mexc.py` (8) | `test_descarta_la_vela_abierta`, `test_detecta_hueco`, `test_detecta_desorden`, `test_detecta_dato_atrasado`, `test_detecta_precios_imposibles`, `test_pocas_velas`, `test_reintenta_y_luego_falla_si_mexc_no_responde`, `test_reintento_exitoso` |
| `test_paper.py` (9) | `test_compra_y_venta_con_costo_cero`, `test_el_costo_se_descuenta_antes_de_calcular_las_unidades`, `test_exposicion_parcial`, `test_sin_apalancamiento_ni_cortos`, `test_saldo_insuficiente`, `test_precio_invalido`, `test_deslizamiento_sube_la_compra_y_baja_la_venta`, `test_la_compra_registra_entrada_stop_loss_y_take_profit`, `test_sin_stop_loss_ni_take_profit_los_niveles_son_none` |
| `test_riesgo.py` (11) | `test_compra_permitida`, `test_dato_atrasado_no_opera`, `test_acciones_imposibles_se_traducen_en_mantener`, `test_perdida_diaria_bloquea_compras_pero_no_ventas`, `test_filtro_sma20`, `test_exposicion_y_saldo`, `test_mantener_siempre_es_valida`, `test_stop_loss_manda_sobre_comprar_y_mantener`, `test_take_profit_manda_sobre_comprar_y_mantener`, `test_sin_posicion_no_aplican_stop_loss_ni_take_profit`, `test_dato_atrasado_va_antes_que_el_stop_loss` |
| `test_sl_tp.py` (7) | `test_un_ciclo_con_friccion_registra_entrada_y_niveles` (ciclo con comisión y deslizamiento que deja entrada, stop loss y take profit en la orden), `test_base_con_esquema_viejo_abre_y_queda_migrada` (migración del esquema viejo sin perder datos), `test_api_expone_friccion_y_niveles` (`/api/salud` y `/api/estado` con SL/TP), `test_replay_con_stop_loss_de_1_por_ciento_en_serie_que_cae` (el replay dispara el stop loss en una serie que cae), `test_comprar_y_mantener_paga_comision_y_deslizamiento`, `test_comparar_acepta_parametros_y_escribe_el_bloque` (`comparar.py --stop-loss …` escribe el bloque `parametros`), `test_comparacion_vieja_sin_parametros_sigue_sirviendo` (`/api/comparacion` con un JSON viejo) |
| `test_ciclo.py` (9) | `test_un_ciclo_decide_ejecuta_y_registra`, `test_la_misma_vela_no_se_procesa_dos_veces`, `test_pausar_detener_e_iniciar`, `test_reinicio_del_backend_restaura_la_cuenta_y_no_duplica`, `test_replay_de_mas_de_20_velas_es_idempotente`, `test_saldo_insuficiente_queda_registrado`, `test_dato_atrasado_no_opera_y_queda_en_errores`, `test_propuesta_externa_invalida_cae_a_la_regla`, `test_liquidar_vende_toda_la_posicion` |
| `test_api.py` (5) | `test_salud_es_publica`, `test_todo_lo_privado_exige_clave`, `test_pronostico_con_clave`, `test_ciclo_y_control_por_api`, `test_503_sin_dato` |
| `test_llm.py` (25; 19 funciones, dos parametrizadas) | `test_propuesta_valida_del_llm_pasa_por_riesgo_y_se_registra`, `test_ollama_detenido_cae_a_la_regla_y_registra_error_llm`, `test_respuesta_fuera_de_esquema_es_propuesta_invalida`, `test_tiempo_agotado_es_error_llm`, `test_modelo_no_instalado_dice_ollama_pull`, `test_el_llm_no_ve_claves_ni_limites_y_authorization_solo_con_clave`, `test_salud_y_api_llm`, `test_sin_llm_configurado_salud_informa_igual_y_api_llm_lo_dice`, `test_comparacion_devuelve_el_json_cuando_existe`, `test_401_deja_evento_acceso_rechazado`, `test_hardware_nunca_falla`, `test_migracion_agrega_columnas_a_base_vieja`, `test_localia_propuesta_valida_con_vallas_json`, `test_localia_401_es_error_llm_que_dice_revisar_la_clave`, `test_localia_sin_conexion_es_error_llm`, `test_localia_payload_openai_sin_claves_ni_limites_y_con_bearer`, `test_selector_cambia_de_proveedor_y_rechaza_desconocidos`, `test_api_cambia_proveedor_y_registra_evento`, `test_cert_relativo_se_resuelve_respecto_a_backend` |
| `test_comparar.py` (6) | `test_velas_hasta_arma_la_ventana_validada`, `test_replay_sin_llm_de_30_velas`, `test_replay_con_propuesta_externa`, `test_comprar_y_mantener_reproduce_el_rendimiento_del_precio`, `test_max_drawdown`, `test_comparar_py_escribe_json_y_csv_sin_llm` |
| `test_errores.py` (1) | `test_los_nueve_escenarios_del_15_dan_ok` (corre `demostrar_errores.py` dentro de pytest y exige 9 de 9 OK) |
| `test_probar_localia.py` (2) | `test_probar_localia_dos_veces_ciclo_idempotente_y_evidencia_sin_clave`, `test_probar_localia_gateway_caido_no_cambia_proveedor` (el guion de la prueba en la Ibero, con el gateway simulado) |
| `test_robustez.py` (4) | `test_registro_serializa_hilos_y_no_confirma_a_medias`, `test_programador_sobrevive_si_ni_la_bitacora_se_deja_escribir`, `test_estado_informa_si_el_programador_vive`, `test_vela_cuenta_como_cerrada_solo_un_minuto_despues` |

## Anexo B · Endpoints

| Método y ruta | Acceso | Qué hace |
|---|---|---|
| `GET /api/salud` | público | versión, activo, modelo (métricas), LLM (proveedor activo, proveedores, versión de Ollama, hardware, última latencia), modo y conteos, límites, `ordenes_reales: deshabilitadas` |
| `GET /api/pronostico` | clave | última vela cerrada, 22 variables, estimado, señal de la regla, filtro SMA20, latencia |
| `GET /api/estado` | clave | modo, cuenta (efectivo, unidades, patrimonio, exposición, rendimiento, win rate), último ciclo, conteos, límites |
| `POST /api/ciclo` | clave | corre un ciclo ahora; `duplicado` si la vela ya se procesó; `omitido` si el agente no está activo (`?forzar=true` lo salta) |
| `POST /api/agente/iniciar` · `/pausar` · `/detener` · `/liquidar` | clave | control humano; liquidar vende toda la posición al último cierre válido |
| `GET /api/bitacora?n=` | clave | ciclos (con `llm_ms`, `respuesta_llm`), órdenes, errores, eventos |
| `GET /api/llm?probar=&proveedor=` | clave | estado del LLM, modelos instalados y una propuesta de prueba sin tocar la cuenta |
| `POST /api/llm/proveedor?nombre=` | clave | cambia el proveedor activo (`ollama` / `localia`); 400 si no está configurado |
| `GET /api/comparacion` | clave | el JSON de `comparar.py`; 404 si aún no se corre |
| `GET /docs` | — | documentación interactiva (OpenAPI) |

## Anexo C · Variables de `backend/.env.example` (sin valores)

| Grupo | Variables |
|---|---|
| Acceso | `API_KEY` (mínimo 16 caracteres) |
| Mercado | `SIMBOLO`, `INTERVALO`, `MAX_ANTIGUEDAD_H` |
| Modelo y regla | `MODELO_VERSION`, `UMBRAL` |
| Paper y riesgo | `CAPITAL_INICIAL`, `COSTO` (comisión por operación; 0.001 = 0.10 %, taker de MEXC spot, el valor por defecto), `DESLIZAMIENTO` (deslizamiento en contra por operación; 0.0005 = 0.05 %), `STOP_LOSS` y `TAKE_PROFIT` (fracción del precio de entrada, 0.05 y 0.10; se evalúan al cierre de cada vela diaria, sin intrabarra), `EXPOSICION_MAX`, `PERDIDA_DIARIA_MAX`, `FILTRO_SMA20`, `PRECISION_CANTIDAD`, `NOMINAL_MINIMO` |
| Ciclo | `REVISION_S` |
| LLM (Ollama) | `OLLAMA_URL`, `LLM_MODELO`, `LLM_TIMEOUT_S`, `LLM_CLAVE`, `LLM_TEMPERATURA`, `LLM_PROVEEDOR` |
| Local IA | `LOCALIA_URL`, `LOCALIA_CLAVE`, `LOCALIA_MODELO`, `LOCALIA_CERT`, `LOCALIA_TIMEOUT_S` |
