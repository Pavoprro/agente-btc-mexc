# Bitácora del proyecto

## 2026-11-17 · escalón 1
- Repo creado. Estructura: `backend/` (FastAPI) y `frontend/` (Vue 3 + TS + Vite).
- `backend/modelo/exportar.py` reajusta la regresión lineal de 20 rezagos con los datos del Avance 1 (TR: 2,069 ejemplos,
  2018-09-13 → 2024-06-03) y exporta `modelo/v1/modelo.json` (coeficientes, intercepto, medias y desviaciones de X y de y, contrato
  de variables, sha256 de los datos). Reproduce el RMSE de VA de la práctica: 0.024277 (cero: 0.024354).
- `app/mexc.py`: velas públicas de MEXC con 3 intentos (0.5 s, 1 s, 2 s). Se descarta la vela abierta; se rechazan huecos,
  desorden, precios imposibles y dato atrasado (> 36 h). Si no hay dato válido, `/pronostico` responde 503 y no se decide.
- `app/variables.py` reproduce las ventanas del Avance 1 (prueba con 200 fechas al azar, diferencia < 1e-12).
- `/pronostico` exige `X-API-Key` (401 si falta o es incorrecta). `/salud` es pública y no revela secretos.
- Panel: muestra backend, modelo, última vela cerrada, estimado, señal de la regla y las 20 variables. Pide la clave al usuario.
- 16 pruebas en pytest, sin red. Consulta en vivo: vela del 2026-11-16, cierre 64,875.64, estimado +0.0908 %, señal comprar, 797 ms.

## 2026-11-17 · panel y arranque
- La API queda bajo `/api/*` y el backend sirve `frontend/dist` en `/`: un solo proceso para todo.
- `arrancar.bat`: prepara entorno, modelo, `.env` con clave generada, panel compilado, arranca y abre el navegador con la clave en el fragmento de la URL.
- Panel rediseñado: dos cifras grandes (última vela cerrada y pronóstico), tira SVG de los 20 rendimientos que ve el modelo más la barra rayada del estimado y la marca del umbral, fichas de modelo y de Paper/riesgo. IBM Plex Sans + Mono. Sin librerías de gráficas.
- Se revisó en 1280 px y en ancho de celular; los errores 401 y 503 se muestran con texto que dice qué hacer.

## 2026-11-24 · escalón 2 (backend)
- La práctica quedó completa (Avance 5, cap. 11): la versión final es **v2** = 20 rezagos + dist_sma20 + vol20 (RMSE VA 0.024243 frente a 0.024277 de v1;
  en TE 0.022435, no supera al cero 0.022378). `modelo/exportar.py` exporta v1 y v2 y verifica VA y TE contra la práctica; `app/variables.py` calcula los
  indicadores con la definición del Avance 5 (prueba contra la serie auditada, diferencia < 1e-12). Regla de señal: comprar si el estimado > 0.10 % (C del Avance 5).
- `app/paper.py`: simulador con 50,000 USDT, costo 0 %, cantidad con 6 decimales hacia abajo, nominal mínimo 1 USDT; sin apalancamiento ni cortos; ganancia por operación y Win Rate.
- `app/riesgo.py`: seis controles deterministas en orden (dato atrasado, acción imposible, pérdida diaria 5 %, filtro SMA20 del Avance 5, exposición, saldo). La propuesta nunca manda.
- `app/registro.py`: SQLite con estado, ciclos (clave única por vela), órdenes, errores y eventos. Una transacción por ciclo.
- `app/ciclo.py`: `Agente` (iniciar / pausar / detener / liquidar, `ciclo()` idempotente, propuesta validada con pydantic y respaldo a la regla si la externa falla)
  y `Programador` (hilo que revisa cada 5 min si cerró una vela). Precio de ejecución = cierre de la vela cerrada (= apertura de la siguiente en MEXC).
- API: `/api/estado`, `POST /api/ciclo`, `POST /api/agente/{iniciar,pausar,detener,liquidar}`, `/api/bitacora`; todo privado salvo `/api/salud`.
- 42 pruebas sin red: Paper (6), riesgo (7), ciclo (9: replay de 25 velas idempotente, reinicio con la misma base restaura la cuenta y no duplica,
  saldo insuficiente, dato atrasado, MEXC caída, propuesta inválida y LLM caído con respaldo, liquidar), API (5), variables y modelos (7), MEXC (8).
- Ciclo en vivo (24-nov, 14:21 León): vela del 2026-11-23, cierre 61,279.98, estimado −0.27 %, dist_sma20 −10.7 % → mantener en efectivo, 556 ms; repetir → duplicado; sin clave → 401.
- De los nueve errores del §15 ya quedan demostrados en pruebas: API sin respuesta, dato atrasado, JSON inválido (propuesta), clave incorrecta, saldo insuficiente, evento duplicado, reinicio del backend, botón de detención. Falta Ollama detenido (escalón 3), que ya tiene su ruta de respaldo.

## 2026-11-24 · escalón 2 (panel)
- Panel migrado de Vue a **React 19 + TypeScript** (la rúbrica dice "UI React y TypeScript"; la recomendación de Vue fue verbal) con el mismo diseño: `App.tsx`, `components/TiraDias.tsx`, `api.ts` con todos los endpoints, `tsc -b` en el build.
- Nueva ficha "El agente en Paper": modo (activo / pausado / detenido), patrimonio, efectivo, posición, operaciones y Win Rate, último ciclo (propuesta → acción de riesgo → motivo), botones Iniciar / Pausar / Detener / Correr un ciclo ahora / Liquidar posición (con confirmación). Estado y bitácora se refrescan cada minuto.
- Nueva sección de bitácora: una línea por vela procesada (cierre, estimado, propuesta y fuente, acción, motivo, posición, patrimonio) y los últimos errores.
- Revisado en 1280 px y en ancho de celular con el backend sirviendo `dist/`.

## 2026-11-28 · escalón 3 (LLM local y Local IA)
- Ollama 0.40.19 instalado en esta laptop (AMD Ryzen 7 7445HS, 15.2 GB RAM, NVIDIA RTX 4050 Laptop 6 GB) con `llama3.2:3b`; el modelo cabe en la GPU y responde en ≈ 4.5–6.5 s por propuesta.
- `app/llm.py`: `ProponenteOllama` (`POST /api/chat` con `format` = esquema JSON cerrado de cuatro claves, temperatura 0, `num_predict` acotado, tiempo de espera 60 s) y
  `ProponenteLocalIA` (gateway del profesor compatible con OpenAI: `POST /v1/chat/completions` con `response_format json_object`, `max_tokens` 256, Bearer con la clave
  individual, `verify=` la CA pública del kit, 240 s; 401 / 429 / 503 / 504 con mensaje propio). Comparten `ProponenteBase`: prompt del sistema, mensaje de usuario compacto
  (cierre, estimado, umbral, señal de la regla, dist_sma20, vol20 y cuenta: sin las 22 variables crudas, sin límites, sin claves), parseo que quita vallas ```json, latencia medida
  aunque falle, disponibilidad cacheada 60 s e `info()` con proveedor, modelo, url, versión, hardware (CPU por registro de Windows, RAM por `GlobalMemoryStatusEx`, GPU por `nvidia-smi`) y última latencia.
  `SelectorLlm` tiene a los dos y uno activo; se cambia sin reiniciar.
- `app/ciclo.py`: `Propuesta` gana `latencia_ms`, `modelo_llm` y `respuesta_cruda`; `fuente` es "regla" | "llm" | "regla (respaldo)"; el contexto incluye señal de la regla, dist_sma20, vol20 y patrimonio.
  Si el proveedor no responde o tarda → error tipo `llm`; si el JSON no cumple el esquema o es de otra vela/símbolo → `propuesta_invalida`; en ambos casos la regla del Avance 5 decide y queda la latencia que se esperó.
- `app/registro.py`: columnas `llm_ms` y `respuesta_llm` en `ciclos`, con migración `ALTER TABLE` para bases viejas. `app/auth.py`: cada 401 queda como evento `acceso_rechazado` (sin la clave).
- API: `salud.llm` con proveedor activo, `proveedores`, `version_ollama`, hardware y última latencia; `GET /api/llm?probar=true&proveedor=` (modelos instalados + propuesta de prueba sin tocar la cuenta);
  `POST /api/llm/proveedor?nombre=` (evento `llm`); `GET /api/comparacion`. Backend 0.3.0.
- Local IA: kit del profesor (18-nov) con CA pública (`backend/certs/`, huella en `HUELLA-SHA256.txt`) y clave individual, que transcribí de una foto y va solo en `.env`. Desde casa el gateway no
  responde (`ConnectTimeout` tras 21 s, `docs/evidencia/prueba_localia_desde_casa.json`): queda probado solo con transporte simulado; pendiente probarlo en la Ibero.
- Panel: chip de fuente (regla / LLM / regla (respaldo)) y justificación del LLM en la ficha del agente, fila expandible en la bitácora (justificación, respuesta cruda, bloqueos),
  ficha "LLM: Ollama local y Local IA" (`FichaLlm.tsx`) con los dos proveedores, pestañas para elegir el activo, hardware y "Probar el LLM ahora".
- Pruebas: `tests/test_llm.py` (25, con Ollama y Local IA simulados por `httpx.MockTransport`): propuesta válida pasa por riesgo, Ollama detenido / tiempo agotado / modelo no instalado → respaldo y error `llm`,
  JSON fuera de esquema → `propuesta_invalida`, el LLM no ve claves ni límites, Local IA con vallas ```json, 401 y sin conexión, selector y cambio por API, 401 deja evento, migración. Total 67 en ese momento.
- Ciclo en vivo (28-nov, 18:58 León): vela del 2026-11-28 (cerrada 00:00 UTC del 29), cierre 59,376.18, estimado −0.254 %, dist_sma20 −7.9 %. El LLM (`ollama:llama3.2:3b`) propuso *vender* en 4,592 ms con una
  justificación que cita las cifras pero las confunde (llama "cierre" al estimado); el riesgo lo tradujo a *mantener* en efectivo (no había posición). Ciclo completo 5,784 ms. Un 401 provocado quedó como `acceso_rechazado`.

## 2026-11-28 · escalón 4 (nueve errores, replay y comparación)
- `app/replay.py`: `velas_hasta` arma la ventana como la respuesta cruda de MEXC (con vela abierta) y la pasa por `validar`; `replay` recorre la ventana vela por vela con el mismo `Agente.ciclo()`, el mismo Paper y el
  mismo riesgo sobre un `Registro` en memoria (nunca la base en vivo), liquida al último cierre (§9) y cuenta métricas sobre la bitácora que deja el ciclo (rendimiento neto, drawdown máximo, win rate, operaciones,
  latencia media, propuestas, rechazadas por motivo, respaldos, coincidencia con la regla); `comprar_y_mantener` con el mismo Paper.
- `backend/comparar.py`: `--dias` / `--desde` / `--hasta`, `--proveedor ollama|localia`, `--sin-llm`, `--figura`; escribe `datos/comparacion.json` (contrato que lee el panel), `comparacion.csv`, `comparacion_curvas.csv`,
  `docs/evidencia/fig_comparacion.png` y un párrafo de lectura con las cifras. La ventana por defecto (120 días: 2026-07-12 → 2026-11-08) cae dentro de la partición TE del Avance 5, que el modelo nunca vio.
- Resultado del replay (mismo periodo, 50,000 USDT, costo 0 %): sin LLM +8.95 % (17 operaciones, win rate 47.1 %, drawdown −6.69 %, 11 propuestas cambiadas por el filtro SMA20, 0.3 ms por ciclo);
  comprar y mantener +17.34 % (drawdown −13.60 %); con LLM (Ollama `llama3.2:3b`, corrida corregida de las 19:18) −2.46 % (25 operaciones, win rate 36.0 %, drawdown −10.34 %, 18 compras bloqueadas por el filtro SMA20, 0 respaldos,
  coincide con la regla en 75.8 % de los ciclos, 6,011 ms por ciclo). El LLM no aporta valor en rendimiento; sí cumple el formato. Lectura completa en `docs/INFORME.md` §8.
- Hallazgo de la primera corrida con LLM: 39 de 120 ciclos cayeron al respaldo de la regla por un defecto de formato (el JSON de Ollama se cortaba en 200 tokens y la justificación pasaba de 400 caracteres,
  así que pydantic la rechazaba). Se corrigió subiendo el tope de tokens y recortando la justificación a 400 caracteres antes de validar; la comparación se volvió a correr.
- Los nueve errores del §15: `backend/demostrar_errores.py` los provoca uno por uno sin red y escribe `docs/evidencia/errores.md` y `errores.json`; `docs/ERRORES.md` explica qué hace el agente en cada uno;
  las pruebas que los cubren están en `docs/RUBRICA.md`. Ollama detenido ya está demostrado (escalón 3), con lo que los nueve quedan completos.
- Pruebas: `tests/test_comparar.py` (6: ventana validada, replay de 30 velas sin LLM, replay con propuesta externa y con Ollama caído = exactamente la regla, comprar y mantener reproduce el precio, drawdown, el script escribe JSON y CSV). Total 74 (con `tests/test_errores.py`, que corre los nueve escenarios de `demostrar_errores.py` dentro de pytest).
- Panel: sección "Errores controlados" (`ErroresControlados.tsx`: los nueve escenarios con conteo observado) y "Comparación de estrategias" (`Comparacion.tsx` + `CurvasComparacion.tsx`: tabla, curvas SVG y lectura).

## 2026-11-28 · escalón 5 (informe y evidencia)
- `README.md` actualizado (LLM, Local IA, comparación, errores, replay vs en vivo, límites); `docs/RUBRICA.md` con el estado real de cada subcriterio; `docs/INFORME.md` (informe breve para la entrega del 1-dic);
  `docs/EVIDENCIA.md` (índice de la evidencia: pruebas, comparación, errores, LLM, ciclos en vivo, capturas, modelo).
- Evidencia en `docs/evidencia/`: `ciclo_en_vivo.json`, `estado_en_vivo.json`, `bitacora_en_vivo.json`, `prueba_ollama_en_vivo.json`, `prueba_localia_desde_casa.json`, `fig_comparacion.png`, `errores.md|json`, capturas del panel a 1280 px, en celular y de la ficha del LLM.
- Se verificó `python -m pytest`: 74 pruebas en verde, sin red.

## 2026-11-29 · revisión, robustez para días prendido y guion de Local IA
- Revisión de código con dos lectores independientes (backend; panel y docs). Hallazgos corregidos en el backend: la conexión de SQLite la compartían el hilo del
  programador y la API sin cerrojo (un `commit` de un evento, p. ej. el de un 401, podía confirmar a medias la transacción de `guardar_ciclo`) → `Registro` serializa
  cada método con un `RLock`; el hilo del programador moría si fallaba hasta el registro del error (base bloqueada, disco lleno) → ahora sobrevive y `/api/estado`
  trae `programador.vivo` y `ultima_revision_utc`; una vela cuenta como cerrada solo un minuto después de su cierre (reloj local adelantado); `TypeError` dentro del
  proveedor ya no se clasifica como `propuesta_invalida` sino como `llm`. Pruebas nuevas en `tests/test_robustez.py` (4).
- Panel: el sondeo cada 5 s ya muestra el error (y cierra sesión si la clave deja de valer) en vez de tragárselo; `salir()` limpia avisos y descarta respuestas en vuelo;
  al cambiar de proveedor se recarga la ficha del LLM; tipos de `api.ts` alineados con el backend (`prueba` puede ser null; la comparación puede venir de Local IA);
  422 legibles; `role="alert"`/`"status"` en los avisos; botones de enlace con área táctil. Docs: `PYTHONUTF8=1` en los comandos, secuencia del venv corregida
  en el informe, 0.3 ms de latencia sin LLM (como el JSON), captura de la comparación listada en la evidencia, conteos de pruebas del escalón 2 corregidos aquí.
- Nota honesta: la base `backend/datos/agente.db` se creó de nuevo el 28-nov al migrar el esquema, así que el ciclo en vivo del 24-nov solo queda en la bitácora y en la
  evidencia exportada; en la base en vivo cuenta a partir del 28-nov.
- Para acumular ciclos sin depender de una ventana abierta: `arrancar_fondo.vbs` (backend oculto, salida en `backend/datos/agente.log`), `instalar_autoarranque.bat`
  (lanzador en la carpeta Inicio del usuario, sin administrador), `quitar_autoarranque.bat`, `detener_fondo.bat`; `arrancar.bat` detecta el backend ya corriendo y solo
  abre el panel. El backend quedó corriendo así desde las 13:31 (León) del 29-nov.
- `backend/probar_localia.py` + `probar_localia.bat`: el guion para la Ibero (dos propuestas al gateway, ciclo con el proveedor cambiado, vuelta a Ollama, evidencia y
  apartado automático en esta bitácora). Probado con el gateway simulado (`tests/test_probar_localia.py`, 2).
- Total: 80 pruebas en verde; panel compilado (`tsc -b && vite build`).

## 2026-11-30 · Local IA (servidor del profesor) probada en la red de la Ibero con `probar_localia.py`
- Ciclo en vivo del 29-nov, procesado solo por el backend en segundo plano a las 00:05 UTC del 30-nov (sin ventana abierta, que era la idea de dejarlo prendido el 29): vela del 2026-11-29, cierre 60,015.69, estimado −0.319 %, dist_sma20 −5.77 %. Ollama (`llama3.2:3b`) propuso *comprar* en 13,338.6 ms (volvió a razonar mal el signo), el riesgo lo dejó en *mantener* por el filtro SMA20; patrimonio 50,000 sin cambio; ciclo completo 14,933 ms. Con este son dos ciclos en la base actual (28 y 29-nov) y tres documentados (el del 24-nov queda en la evidencia exportada).
- ~12:58 de León (18:58 UTC), Wi-Fi de la Ibero (IP 192.168.44.x). Pruebas al gateway: 2 de 2 respondieron. intento 1: `qwen2.5-coder:14b` propuso *comprar* en 5,323 ms para la vela 2026-11-29; intento 2: `qwen2.5-coder:14b` propuso *comprar* en 8,663 ms para la vela 2026-11-29. Clave `LOCALIA_CLAVE` válida (no hubo 401).
- Justificación del 14B en los dos intentos: "El modelo predice una caída del 0.319% y la señal de la regla es efectiva, lo que sugiere una oportunidad de compra." Razona mal el signo igual que el de 3B (estimado negativo y regla en efectivo → propone comprar); el riesgo lo habría bloqueado por el filtro SMA20.
- Ciclo con el proveedor cambiado a localia (HTTP 200): la vela 2026-11-29 ya se procesó; no se repite (idempotencia por vela). Proveedor activo al terminar: ollama.
- Gateway: https://192.168.4.59:8443 (nginx/1.30.6), modelos listados: qwen2.5-coder:14b-openclaw, qwen2.5-coder:14b; TLS verificado con la CA del kit.
- Evidencia: `docs/evidencia/prueba_localia_ibero.json`. Documentos actualizados (README, INFORME, EVIDENCIA, RUBRICA).
- `comparar.py --proveedor localia` (120 días, 531 s, 0 respaldos): con LLM Local IA −1.24 % (19 op., WR 42.1 %, DD −14.05 %, 4,416 ms, 41 bloqueadas, coincide con la regla 53.3 %) contra −2.46 % del 3B; sin LLM y comprar y mantener idénticos a la corrida de Ollama. Guardado en `docs/evidencia/comparacion_localia.*`; la comparación de Ollama también se copió a `docs/evidencia/` porque `backend/datos/` está fuera del repo.
- Error real en vivo: 30-nov 00:31 UTC, `MEXC sin respuesta válida tras 3 intentos (ConnectTimeout …)` (escenario 1 del §15): quedó en `errores`, no se decidió nada y la siguiente revisión siguió normal. Evidencia re-exportada (`bitacora_en_vivo.json`, `estado_en_vivo.json`, `agente_export.json`).
- Revisión final contra el protocolo (§14–16 y rúbrica): todo listo; se añadió al informe la justificación de por qué el LLM no detiene al agente al fallar (es consultivo; MEXC sí detiene la decisión). Etiqueta git `entrega-1dic` para el zip de la entrega.

## 2026-12-01 · rúbrica de Moodle: stop loss, take profit, comisiones y deslizamiento; panel rediseñado; README con capturas y versiones
- Lo que pidió el profe hoy (foto del pizarrón): autoevaluación contra la rúbrica grande (la del protocolo, §16) con la evidencia de cada punto, y el README con pantallas del sistema y las versiones exactas de lo que uso. Y la rúbrica de Moodle (cinco criterios) pide stop loss, take profit y tamaño antes de cada operación, resultados con comisiones y deslizamiento, y las reglas de operación escritas (entrada, long/short, salidas, invalidación).
- Backend: `app/riesgo.py` pasa de seis a **siete reglas** en orden fijo (dato atrasado, stop loss 5 % / take profit 10 %, acción imposible, pérdida diaria, filtro SMA20, exposición, saldo); los niveles se fijan al comprar (entrada × 0.95 y × 1.10, con el precio ya deslizado), se escriben en la orden y se evalúan al cierre de cada vela diaria, sin intrabarra. `app/paper.py` cobra **comisión 0.10 %** (taker de MEXC spot) y **deslizamiento 0.05 %** en contra por operación; son los defaults nuevos de `config.py` (`COSTO=0.001`, `DESLIZAMIENTO=0.0005`, `STOP_LOSS=0.05`, `TAKE_PROFIT=0.10`; antes costo 0 y sin deslizamiento). `registro.py` migra el esquema viejo (`precio_mercado`, `stop_loss_precio` y `take_profit_precio` en `ordenes`; `precio_entrada` en `estado`) sin perder datos; `/api/salud` y `/api/estado` exponen fricciones y niveles; `comparar.py` acepta `--costo`, `--deslizamiento`, `--stop-loss`, `--take-profit` y escribe el bloque `parametros` en el JSON; `/api/comparacion` sigue sirviendo un JSON viejo sin ese bloque.
- Pruebas: de 80 a **94** en verde, sin red: `tests/test_sl_tp.py` nuevo (7: ciclo con fricción y niveles, migración del esquema viejo, API con SL/TP, replay que dispara el stop loss en una serie que cae, comprar y mantener con comisión, `comparar.py --stop-loss`, `/api/comparacion` con JSON viejo), `test_paper.py` +3 (deslizamiento, niveles en la orden, sin niveles → None) y `test_riesgo.py` +4 (stop loss y take profit mandan sobre comprar y mantener, sin posición no aplican, dato atrasado va antes que el stop loss).
- Comparación nueva (`comparar.py --dias 120 --figura`, Ollama `llama3.2:3b`, 20:07 UTC; ventana 2026-07-12 → 2026-11-08, 50,000 USDT, comisión 0.10 %, deslizamiento 0.05 %, SL 5 %, TP 10 %, exposición 100 %, umbral 0.10 %, filtro SMA20): sin LLM **+3.53 %** (patrimonio 51,767.14, 17 op., WR 47.1 %, DD −8.49 %, comisiones 1,797.98 USDT, 0 salidas por SL y 0 por TP, 0.3 ms, 11 rechazadas por el filtro SMA20); con LLM **+1.98 %** (50,989.65, 20 op., WR 30.0 %, DD −8.84 %, comisiones 2,019.76 USDT, 0 salidas por SL y 1 por TP, 2,226 ms, 17 rechazadas, 1 respaldo por `propuesta_invalida`, coincide con la regla 64.2 %); comprar y mantener **+16.99 %** (58,495.00, DD −13.73 %, comisiones 108.50 USDT). Guardada en `docs/evidencia/comparacion.*` y `fig_comparacion.png` regenerada.
- Frente a las corridas anteriores sin fricciones ni SL/TP (28-nov: sin LLM +8.95 %, con LLM −2.46 %, comprar y mantener +17.34 %; 30-nov con Local IA: −1.24 %), que quedan renombradas como `docs/evidencia/comparacion_sin_fricciones.*` y `comparacion_localia.*`: no son comparables una a una porque cambió el Paper (costos) y el riesgo (SL/TP). Lo que se ve: las comisiones se comen buena parte de la regla (1,798 USDT en 17 operaciones, 3.6 % del capital, de +8.95 % a +3.53 %); el stop loss nunca se disparó porque la regla vende antes; el take profit se disparó una vez con el LLM; el LLM sigue sin aportar rendimiento (menos ganancia, peor win rate, más operaciones) y esta vez tuvo 1 respaldo. No pude repetir la corrida con Local IA con fricciones porque hoy no estoy en la red de la Ibero; queda pendiente.
- Ciclo en vivo del 30-nov: vela del 2026-11-30, cierre 59,607.11, estimado −0.006 %. Ollama propuso *comprar* en 8,615 ms, el riesgo lo dejó en *mantener* por el filtro SMA20; ciclo 9,281 ms; patrimonio 50,000 sin cambio. Lo procesó solo el backend a las 19:40 UTC del 1-dic porque la laptop estuvo apagada en la noche (la vela tenía menos de 36 h, así que no contó como dato atrasado). Con este son cuatro ciclos en vivo (24, 28, 29 y 30-nov).
- Panel rediseñado: arriba "la decisión de hoy" (última vela cerrada, pronóstico, decisión final del agente, botones y cuenta Paper) y debajo el **ciclo de siete pasos** (`Ciclo7.tsx`: observar, validar, pronosticar, proponer, riesgo, ejecutar, registrar) con el dato real de cada paso y la justificación del LLM escribiéndose como si la tecleara; la tabla de órdenes muestra entrada, stop loss y take profit; la comparación muestra comisiones y salidas por SL/TP; chips comunes en `chips.tsx` y hooks en `hooks.ts`. Capturas con Playwright sobre Edge en `docs/evidencia/capturas/` (`panel_01_arriba.png`, `panel_1280_completo.png`, `panel_420_celular.png` y `seccion_01…08_*.png`), incrustadas en el README junto con la tabla de versiones exactas.
- Docs: `docs/AUTOEVALUACION.md` (rúbrica grande punto por punto con evidencia y mi lectura de la de Moodle); `docs/INFORME.md` con la tabla de siete reglas, la justificación de SL/TP y costos, la subsección "Reglas de operación", el §8 con la corrida con fricciones y las anteriores como referencia, y un §13 de reflexión; `docs/EVIDENCIA.md`, `docs/RUBRICA.md` y `README.md` actualizados a 94 pruebas y a las cifras nuevas.

## Siguiente
- Subir la entrega a Moodle hoy (1-dic).
- Repetir la comparación con fricciones usando Local IA (`comparar.py --proveedor localia`) cuando vuelva a estar en la red de la Ibero.
