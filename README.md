# agente-btc-mexc · agente de IA financiero (BTC/USDT en MEXC, modo Paper)

**Autor:** Juan Pablo Escalera Boites · Ciencia de Datos Aplicada a la Economía · Prof. Rubén Miguel Rodríguez Rangel · Universidad Iberoamericana León · otoño 2026.

Proyecto final de la práctica *Deep Learning para Finanzas con Agente de IA*. El agente observa velas diarias públicas de MEXC,
consulta el modelo predictivo de la práctica, pide una propuesta a un LLM local (Ollama), la valida, la pasa por controles de
riesgo deterministas, ejecuta en un simulador propio (Paper) y registra todo en SQLite. **Nunca manda órdenes reales**: no existe esa ruta en el código.

El modelo viene de la práctica que hice en equipo con Luis Enrique López Salazar (Avances 1–5, capítulos 7–11): regresión lineal
sobre los 20 rendimientos diarios más recientes, elegida en el Avance 2 (corrida en Colab con Tesla T4) por encima de MLP y LSTM; en el
Avance 5 se le añadieron dos indicadores (distancia a la SMA20 y volatilidad de 20 días) y quedó como versión final **v2** (22 variables), con la
regla de señal elegida con VA (comprar si el rendimiento estimado supera 0.10 %, si no efectivo) y el filtro de la SMA20 como control de riesgo.
El agente es individual. Informe de entrega en `docs/INFORME.md`; índice de la evidencia en `docs/EVIDENCIA.md`; autoevaluación contra las dos rúbricas en `docs/AUTOEVALUACION.md`. Entrega del 1-dic-2026 = etiqueta git `entrega-1dic`.

## Así se ve (sin compilar nada)

Capturas del panel tomadas el 1-dic-2026 con el backend corriendo en la laptop (Playwright sobre Edge; están en `docs/evidencia/capturas/`).

**La decisión de hoy y el ciclo paso por paso.** Arriba, la última vela cerrada, el pronóstico del modelo y la decisión final del agente; abajo, los siete pasos del ciclo (observar, validar, pronosticar, proponer, riesgo, ejecutar, registrar) con el dato real de cada uno y la justificación del LLM.

![Panel: la decisión de hoy, botones del agente, cuenta Paper y el ciclo de siete pasos](docs/evidencia/capturas/panel_01_arriba.png)

![Ciclo de decisión paso por paso con la propuesta del LLM y el veredicto del riesgo](docs/evidencia/capturas/seccion_01_el_agente_en_paper.png)

**Bitácora, errores controlados y comparación de estrategias.** Una línea por vela procesada (con la respuesta cruda del LLM expandible), la tabla de órdenes con stop loss y take profit, los nueve escenarios del §15 contados desde la base, y la comparación del §16 con comisión, deslizamiento y stop/take.

![Bitácora: una línea por vela, con propuesta, fuente, acción final y motivo](docs/evidencia/capturas/seccion_03_bitacora__una_linea_por_vela_procesada.png)

![Errores controlados: los nueve escenarios del §15 con su conteo real](docs/evidencia/capturas/seccion_04_errores_controlados__los_nueve_escenario.png)

![Comparación de estrategias: tabla, curvas de patrimonio y lectura](docs/evidencia/capturas/seccion_05_comparacion_de_estrategias.png)

**Fichas del modelo, del Paper y riesgo, y del LLM** (Ollama local y Local IA del profesor, con hardware y latencias), y la versión para celular.

![Fichas: modelo versionado, Paper y riesgo (comisión, deslizamiento, stop loss, take profit), LLM con dos proveedores](docs/evidencia/capturas/seccion_06_modelo.png)

<img src="docs/evidencia/capturas/panel_420_celular.png" alt="El panel completo en un celular de 420 px de ancho" width="320">

La página completa a 1280 px: [`panel_1280_completo.png`](docs/evidencia/capturas/panel_1280_completo.png).

## Versiones exactas de lo que uso (1-dic-2026)

| Componente | Versión | Dónde se ve |
|---|---|---|
| Python | 3.14.3 (venv en `backend/.venv`) | `python --version` |
| FastAPI / Starlette / Uvicorn | 0.163.2 / 1.10.0 / 0.54.0 | `pip list` |
| pydantic / pydantic-settings | 2.14.3 / 2.16.3 | `pip list` |
| httpx | 0.28.1 (cliente de MEXC, Ollama y Local IA; `MockTransport` en pruebas) | `pip list` |
| pandas / numpy / matplotlib | 3.1.1 / 2.5.5 / 3.11.2 | `pip list` |
| pytest | 9.2.0 (94 pruebas) | `pip list` |
| SQLite | 3.50.4 (módulo `sqlite3` de Python) | `sqlite3.sqlite_version` |
| Node / npm | 24.13.0 / 11.6.2 | `node --version` |
| React / react-dom | 19.3.1 | `frontend/package.json`, `npm ls` |
| TypeScript | 6.0.3 (`tsc -b` en el build) | `npm ls` |
| Vite / @vitejs/plugin-react | 8.3.8 / 6.3.0 | `npm ls` |
| Ollama | 0.40.19, modelo `llama3.2:3b` (GPU NVIDIA RTX 4050, 6 GB) | `GET /api/salud` |
| Local IA (servidor del profesor) | gateway `nginx/1.30.6`, modelo `qwen2.5-coder:14b` | `GET /api/salud` (solo en la Ibero) |
| Sistema | Windows 11 Home 10.0.26200 · Git 2.54.0 · Edge 158 (capturas y PDF) | — |

Las dependencias exactas también están en `backend/requirements.txt` y `frontend/package-lock.json`.

## Tecnologías

| Capa | Qué uso | Para qué |
|---|---|---|
| UI | **React 19 + TypeScript + Vite** | panel: activo, fecha de datos, pronóstico, variables, acción propuesta (con fuente y justificación del LLM), motivo del riesgo, posición y patrimonio; botones iniciar / pausar / detener / correr ciclo / liquidar; bitácora; ficha del LLM con cambio de proveedor; errores controlados; comparación de estrategias |
| Backend | **Python 3.14 · FastAPI 0.163 · Uvicorn · pydantic 2** | API documentada (`/docs`), carga el modelo y el escalador, valida entradas, coordina el ciclo |
| Datos de mercado | **MEXC API pública** `GET /api/v3/klines` (httpx, reintentos con espera creciente) | velas diarias BTC/USDT; se descarta la vela abierta; se valida orden, continuidad, precios y antigüedad |
| Modelo | **numpy** en producción; **scikit-learn** solo para exportar | regresión lineal con StandardScaler de X y de y, versionada: `v1` (20 rezagos, Avance 2) y **`v2`** (20 rezagos + dist_sma20 + vol20, Avance 5), en `backend/modelo/<v>/modelo.json` con contrato de variables, huella de datos y métricas |
| LLM local | **Ollama** con `llama3.2:3b` en esta misma laptop (principal) · **Local IA**, el servidor del profesor (gateway HTTPS compatible con OpenAI, `qwen2.5-coder:14b`, solo en la red de la Ibero) como segunda opción | propone comprar / mantener / vender en JSON con esquema cerrado; se cambia de proveedor desde el panel sin reiniciar; nunca ve claves ni límites; si falla, el ciclo cae a la regla y lo registra |
| Riesgo y Paper | Python puro (`riesgo.py`, `paper.py`) | siete límites deterministas: dato atrasado, stop loss 5 % / take profit 10 % (fijados al comprar y escritos en la orden), acción imposible, pérdida diaria, filtro SMA20, exposición, saldo; simulador con 50,000 USDT, comisión 0.10 % y deslizamiento 0.05 % por operación, cantidad con 6 decimales, nominal mínimo 1 USDT, sin apalancamiento ni cortos |
| Persistencia | **SQLite** (`registro.py`) | estado y cuenta, un renglón por vela procesada (clave única: no se repite ni tras reinicio) con latencia y respuesta cruda del LLM, órdenes, errores y eventos de control |
| Ciclo | `ciclo.py` + hilo programador | velas → variables → modelo → propuesta validada (pydantic) → riesgo → Paper → registro; revisa cada 5 min si cerró una vela nueva; iniciar / pausar / detener / liquidar |
| Replay y comparación | `replay.py`, `comparar.py` (+ matplotlib solo para la figura) | el mismo ciclo sobre una ventana de la serie auditada, sin red: sin LLM / con LLM / comprar y mantener (§16) |
| Seguridad | API key en cabecera `X-API-Key`, `.env` fuera del repo, CORS solo al panel, cada 401 queda en la bitácora | la UI pide la clave al usuario; nada en variables `VITE_*`; la clave de Local IA solo en `.env`; TLS siempre verificado con la CA pública del kit |
| Pruebas | **pytest** (backend, sin red: Ollama y Local IA se simulan con `httpx.MockTransport`) · **tsc** (tipos del panel) | 94 pruebas: contrato de variables, modelo, validación de velas, autenticación, API, Paper, riesgo, ciclo, LLM, replay y comparación, los nueve escenarios de corrido, la prueba de Local IA y la robustez para días prendido (cerrojo de SQLite entre hilos, programador que no muere, margen al cierre de la vela) |

## Arquitectura

![Arquitectura del agente: los siete pasos del ciclo (observar, validar, pronosticar, proponer, riesgo, ejecutar en Paper, registrar), la API privada, el panel y la evidencia](docs/evidencia/diagrama_arquitectura.png)

```
React + TS (panel)  ──X-API-Key──▶  FastAPI (backend)
                                       ├─ mexc.py       velas públicas de MEXC, validadas (§15 paso 1)
                                       ├─ variables.py  20 rezagos + dist_sma20 + vol20 con la definición del entrenamiento (paso 2)
                                       ├─ modelo.py     modelo v2 (numpy) → rendimiento estimado
                                       ├─ llm.py        ProponenteOllama (local) · ProponenteLocalIA (servidor del profe) · SelectorLlm (paso 3)
                                       ├─ ciclo.py      el ciclo: propuesta validada con pydantic, respaldo a la regla (pasos 3–4)
                                       ├─ riesgo.py     límites deterministas (paso 5)
                                       ├─ paper.py      simulador: saldo, posición, patrimonio, precisión del par (paso 6)
                                       ├─ registro.py   SQLite: estado, ciclos (uno por vela), órdenes, errores, eventos (paso 7)
                                       └─ replay.py     el mismo ciclo sobre la serie auditada, sin red (§16)
backend/comparar.py            sin LLM / con LLM / comprar y mantener → datos/comparacion.json + csv + docs/evidencia/fig_comparacion.png
backend/demostrar_errores.py   los nueve errores del §15 provocados uno por uno → docs/evidencia/errores.md y errores.json
backend/certs/                 CA pública de Local IA (no es secreta; la clave individual va en .env)
```

## Prenderlo (Windows): doble clic en `arrancar.bat`

Hace todo solo: crea el entorno de Python e instala dependencias la primera vez, exporta el modelo si falta, genera `backend/.env`
con una clave nueva, instala y compila el panel, arranca el backend en http://localhost:8765 y abre el navegador ya con la clave
puesta (la clave viaja una sola vez en el fragmento `#clave=…` de la URL, que nunca sale del navegador; el panel la guarda en la
pestaña y la borra de la barra). Para apagarlo, cierra la ventana negra. Necesita Python 3.11+ y Node 20+ instalados. En el panel: *Iniciar* deja al agente revisando MEXC cada 5 minutos; *Correr un ciclo ahora* procesa la última vela cerrada de inmediato (una sola vez por vela).

Sin Ollama el agente arranca igual y decide solo con la regla (la ficha del LLM lo dice). Para que proponga el LLM, sigue la sección siguiente.

### Dejarlo prendido días (ciclos en vivo)

El ciclo corre cuando cierra la vela diaria (00:00 UTC, 18:00 en León), así que el backend tiene que estar vivo a esa hora. Para no depender de una ventana abierta:

| Archivo | Qué hace |
|---|---|
| `arrancar_fondo.vbs` | arranca el backend oculto, sin navegador ni recompilar (salida en `backend/datos/agente.log`); si ya está corriendo no hace nada |
| `instalar_autoarranque.bat` | copia un lanzador a la carpeta Inicio del usuario (igual que hace Ollama) y lo arranca ya: el agente vuelve solo cada vez que inicias sesión. Sin permisos de administrador |
| `quitar_autoarranque.bat` | quita ese lanzador |
| `detener_fondo.bat` | apaga el backend en segundo plano (la cuenta Paper queda en SQLite y se restaura al volver) |
| `arrancar.bat` | si detecta el backend ya corriendo, solo abre el panel con la clave puesta |

`GET /api/estado` trae `programador.vivo` y `ultima_revision_utc`: si `vivo` es `false`, el hilo murió y no se van a procesar velas (en las pruebas se verifica que sobrevive aunque ni la bitácora se deje escribir). Si la laptop estuvo dormida, al despertar procesa la última vela cerrada si tiene menos de 36 h; si no, lo registra como dato atrasado y no decide.

### Probar Local IA en la Ibero (`probar_localia.bat`)

Conectado a la red de la escuela, doble clic en `probar_localia.bat`: pide dos propuestas al gateway del profesor con el pronóstico real, cambia el proveedor activo a `localia`, intenta un ciclo (si la vela de hoy ya se procesó, lo dice y no la repite), regresa a `ollama`, escribe `docs/evidencia/prueba_localia_ibero.json` y agrega el apartado a `docs/BITACORA.md`. Opciones: `--veces 3`, `--sin-ciclo`, `--sin-bitacora`. Si responde 401, revisar `LOCALIA_CLAVE` en `backend/.env`.

Ya se corrió el 30-nov-2026 desde la red de la Ibero: 2 de 2 propuestas respondieron (`qwen2.5-coder:14b` propuso *comprar* en 5,323 ms y en 8,663 ms para la vela del 29-nov), TLS verificado con la CA del kit y clave aceptada (sin 401); el cambio a `localia` dio HTTP 200 y el ciclo salió como duplicado porque la vela del 29-nov ya la había procesado Ollama. Resultado en `docs/evidencia/prueba_localia_ibero.json` y en la bitácora.

## El LLM local (Ollama) y la segunda opción (Local IA)

1. Instalar Ollama: `winget install Ollama.Ollama` (o el instalador de https://ollama.com). Queda escuchando en http://127.0.0.1:11434.
2. Bajar el modelo: `ollama pull llama3.2:3b` (≈ 2 GB; en esta laptop, con RTX 4050 de 6 GB, tarda ≈ 4.5–6.5 s por propuesta).
3. En `backend/.env` poner `LLM_MODELO=llama3.2:3b`. Las demás `LLM_*` tienen valor por defecto: `OLLAMA_URL`, `LLM_TIMEOUT_S`, `LLM_TEMPERATURA` (0 = determinista), `LLM_CLAVE` (solo si Ollama está detrás de un gateway con clave) y `LLM_PROVEEDOR` (`ollama` o `localia`, el activo al arrancar).
4. Local IA (opcional, servidor del profesor): poner `LOCALIA_CLAVE=<clave individual>` en `.env`; `LOCALIA_URL`, `LOCALIA_MODELO`, `LOCALIA_CERT` y `LOCALIA_TIMEOUT_S` ya traen el valor del kit. Solo responde dentro de la red de la Ibero.
5. Reiniciar el backend. `GET /api/salud` muestra proveedor activo, modelo, versión de Ollama, hardware y última latencia.

Cambiar de proveedor sin reiniciar: en el panel, ficha **LLM**, pestañas *Ollama local* / *Local IA (servidor del profe)*; o por API
`POST /api/llm/proveedor?nombre=localia` (vuelve con `nombre=ollama`). **Probar el LLM ahora** en el panel (o `GET /api/llm?probar=true&proveedor=…`)
pide una propuesta de prueba con el último pronóstico real sin tocar la cuenta ni la bitácora.

## Instalar y correr a mano (o en Linux / mac)

Backend (Python 3.11 o más nuevo):
```bash
cd backend
python -m venv .venv && source .venv/Scripts/activate     # en Windows con Git Bash; en Linux/mac: source .venv/bin/activate
pip install -r requirements.txt    # añade -r requirements-dev.txt si quieres la figura de la comparación (matplotlib)
python modelo/exportar.py          # regenera modelo/v1 y v2 y comprueba que reproducen el RMSE de VA de la práctica (v1 0.024277, v2 0.024243)
python -m pytest                   # 94 pruebas, sin red (Ollama y Local IA simulados)
cp .env.example .env               # poner API_KEY (mínimo 16 caracteres) y, si hay Ollama, LLM_MODELO; el .env no se sube
uvicorn app.main:crear_app --factory --port 8765      # API en /api/*, docs en /docs; si existe frontend/dist sirve el panel en /
```
Panel:
```bash
cd frontend
npm install
npm run build                      # genera dist/, que el backend sirve en http://localhost:8765
npm run dev                        # o modo desarrollo en http://localhost:5173 (reenvía /api al backend)
```
Probar a mano (docs interactivas en http://localhost:8765/docs):
```bash
curl localhost:8765/api/salud                                                   # pública: modelo, LLM (proveedor, versión, hardware), límites, modo
curl -H "X-API-Key: <tu clave>" localhost:8765/api/pronostico                   # última vela cerrada, 22 variables, estimado, señal
curl -X POST -H "X-API-Key: <tu clave>" localhost:8765/api/agente/iniciar       # también /pausar, /detener, /liquidar
curl -X POST -H "X-API-Key: <tu clave>" localhost:8765/api/ciclo                # corre un ciclo ahora (idempotente por vela)
curl -H "X-API-Key: <tu clave>" localhost:8765/api/estado                       # modo, cuenta, patrimonio, último ciclo, límites
curl -H "X-API-Key: <tu clave>" "localhost:8765/api/bitacora?n=30"              # ciclos (con llm_ms y respuesta_llm), órdenes, errores, eventos
curl -H "X-API-Key: <tu clave>" "localhost:8765/api/llm?probar=true"            # estado del LLM, modelos instalados y una propuesta de prueba
curl -X POST -H "X-API-Key: <tu clave>" "localhost:8765/api/llm/proveedor?nombre=localia"   # cambia el proveedor activo
curl -H "X-API-Key: <tu clave>" localhost:8765/api/comparacion                  # el JSON de comparar.py (404 si aún no se corre)
```
Con el agente *activo*, un hilo revisa cada 5 minutos si MEXC ya cerró una vela nueva (00:00 UTC) y corre el ciclo una sola vez por vela.
La base queda en `backend/datos/agente.db` (fuera del repo); al reiniciar el backend la cuenta se restaura de ahí.

Exportar la bitácora (evidencia): `curl -H "X-API-Key: <tu clave>" "localhost:8765/api/bitacora?n=500" > docs/evidencia/bitacora_en_vivo.json`
(y `/api/estado` a `estado_en_vivo.json`); la base misma se puede copiar con el backend apagado.

## Comparación de estrategias (§16) y los nueve errores (§15)

```bash
cd backend
PYTHONUTF8=1 python comparar.py --dias 120 --figura             # sin LLM / con LLM (proveedor activo) / comprar y mantener sobre los últimos 120 días de la serie auditada
PYTHONUTF8=1 python comparar.py --dias 120 --proveedor localia --salida datos/comparacion_localia.json  # con el servidor del profesor (solo en la Ibero; corrido el 30-nov sin fricciones: −1.24 %, docs/evidencia/comparacion_localia.json)
PYTHONUTF8=1 python comparar.py --dias 120 --sin-llm --figura   # sin Ollama: solo dos estrategias y el motivo en el JSON
PYTHONUTF8=1 python demostrar_errores.py                        # provoca los nueve errores uno por uno (sin red) y escribe docs/evidencia/errores.md y errores.json
```
`comparar.py` escribe `datos/comparacion.json` (lo lee el panel por `GET /api/comparacion`), `comparacion.csv`, `comparacion_curvas.csv` y, con
`--figura`, `docs/evidencia/fig_comparacion.png`. Con `--dias 120` la ventana es 2026-07-12 → 2026-11-08, dentro de la partición TE del Avance 5
(el modelo nunca la vio). Resultado del 1-dic-2026 (Ollama `llama3.2:3b`): sin LLM **+3.53 %** (17 operaciones, win rate 47.1 %, drawdown −8.49 %, 1,797.98 USDT de comisiones, 0 salidas por SL/TP), con LLM **+1.98 %** (20 operaciones, win rate 30.0 %, drawdown −8.84 %, 1 salida por take profit, 1 respaldo, coincide con la regla 64.2 %), comprar y mantener **+16.99 %** (drawdown −13.73 %). Pie: comisión 0.10 %, deslizamiento 0.05 %, SL 5 %, TP 10 %; todo neto. Las corridas anteriores sin fricciones (28-nov: +8.95 % / −2.46 % / +17.34 %; 30-nov con Local IA: −1.24 %) quedan en `docs/evidencia/comparacion_sin_fricciones.*` y `comparacion_localia.*` como referencia. La lectura de las cifras está en `docs/INFORME.md`; qué cubre cada error, en `docs/ERRORES.md`.

## Qué es replay y qué es en vivo

- **En vivo**: ciclos que el backend corrió contra MEXC en el momento, con la vela diaria que acababa de cerrar. Quedan en `backend/datos/agente.db`
  y se exportan a `docs/evidencia/` (`ciclo_en_vivo.json`, `bitacora_en_vivo.json`, `estado_en_vivo.json`). Son pocos porque la vela es diaria y no
  se acelera la frecuencia: 24-nov (escalón 2, solo regla) y 28-nov (con Ollama); se siguen acumulando hasta la entrega.
- **Replay**: `replay.py` recorre una ventana de la serie auditada (`modelo/datos_entrenamiento/btcusdt_1d_auditado.csv`, cierres de MEXC hasta el
  corte del Avance 5) vela por vela con el *mismo* `Agente.ciclo()`, el mismo Paper y el mismo riesgo, pero sin red y con un Registro aparte en memoria.
  Es lo que usan la comparación del §16 (120 ciclos por estrategia) y la prueba de ≥ 20 ciclos idempotentes. Sus resultados nunca se mezclan con la base
  de la conexión en vivo y en todos los documentos se identifican como replay.

## Estado (bitácora en `docs/BITACORA.md`)

**Escalón 1 · listo (17-nov-2026):** repo, modelo versionado, datos de MEXC validados, pronóstico detrás de API key, panel que lo muestra, 16 pruebas.
**Escalón 2 · listo (24-nov-2026):** modelo v2 del Avance 5, motor Paper, riesgo determinista, SQLite, ciclo programado e idempotente, iniciar / pausar / detener / liquidar por API y desde el panel (React + TypeScript); 42 pruebas.
**Escalones 3–5 · listo (28-nov-2026):** Ollama local (`llama3.2:3b`) y Local IA como segundo proveedor, propuesta JSON validada con respaldo a la regla, latencia y hardware registrados; replay y comparación del §16; los nueve errores demostrados; informe y evidencia; 74 pruebas.
**Cierre · listo (30-nov-2026):** robustez para días prendido (cerrojo de SQLite, programador que no muere, margen al cierre de la vela), arranque en segundo plano, Local IA probada en vivo en la Ibero (2 de 2), evidencia re-exportada; 80 pruebas.
**Rúbrica de Moodle · listo (1-dic-2026):** stop loss 5 % y take profit 10 % fijados en cada compra, comisión 0.10 % y deslizamiento 0.05 % en el Paper y en la comparación, reglas de operación escritas (entrada, solo long, salidas, invalidación), panel rediseñado (la decisión de hoy + ciclo de siete pasos), capturas y versiones en este README, autoevaluación en `docs/AUTOEVALUACION.md`; 94 pruebas. Entrega del 1-dic = etiqueta git `entrega-1dic`.
Ciclo en vivo del 28-nov-2026 (vela del 28-nov, cierre 59,376.18 USDT): estimado −0.254 %, el LLM propuso *vender* en 4,592 ms, el riesgo lo tradujo a *mantener* en efectivo (no había posición); ciclo completo 5,784 ms. El del 29-nov (vela del 29-nov, cierre 60,015.69): estimado −0.319 %, Ollama propuso *comprar* en 13,339 ms, el riesgo lo dejó en *mantener* por el filtro SMA20 (dist_sma20 −5.77 %); lo procesó solo el backend en segundo plano a las 00:05 UTC del 30-nov. El del 24-nov (solo regla): estimado −0.27 %, *mantener*, 556 ms.

| Escalón | Qué | Estado |
|---|---|---|
| 1 | MEXC validado + modelo versionado + `/pronostico` con API key + panel | listo |
| 2 | Modelo v2 + Paper (50,000 USDT; desde el 1-dic con comisión 0.10 % y deslizamiento 0.05 %) + riesgo determinista + SQLite + ciclo diario idempotente + iniciar / pausar / detener / liquidar en API y panel (React) | listo |
| 3 | Ollama local con propuesta JSON validada y respaldo a la regla; Local IA (gateway con clave) como segunda opción; cambio sin reiniciar | listo (Local IA probada en vivo en la Ibero el 30-nov: 2 de 2) |
| 4 | Los nueve errores del §15 demostrados; replay de ≥ 20 ciclos; comparación sin LLM / con LLM / comprar y mantener (§16) | listo |
| 5 | Informe breve (`docs/INFORME.md`), evidencia (`docs/EVIDENCIA.md`) y entrega (30-nov y 1-dic-2026) | listo |

## Lo que dice el protocolo y cómo lo cubro (`docs/RUBRICA.md`)

Modelo y escalador versionados · Ollama realmente local · UI con TypeScript · API privada con rechazo de claves inválidas · secretos solo
en el servidor · datos de MEXC válidos y fechados · simulador con saldo, costos y precisión · bloqueo de operaciones reales · ciclo
programado con evidencia · límites deterministas · iniciar, pausar y detener · nueve escenarios de error · recuperación sin duplicados ·
bitácora trazable · comparación con y sin LLM y contra comprar y mantener.

## Supuestos fijos
- Activo BTC/USDT, velas diarias (UTC), API pública de MEXC sin cuenta. Sin clave de MEXC de ningún tipo.
- Objetivo del modelo: rendimiento simple del día siguiente, `y = close(t+1) / close(t) − 1`. Entradas: `r_lag0 … r_lag19`, `dist_sma20`, `vol20`.
- Paper: 50,000 USDT iniciales, comisión 0.10 % por operación (taker de MEXC spot) y deslizamiento 0.05 % en contra en cada ejecución (los dos se pueden poner en 0 por configuración para reproducir el §15 sin costos), sin apalancamiento ni cortos, cantidad con 6 decimales (redondeo hacia abajo), nominal mínimo 1 USDT.
- Decisión al cierre de la vela *t*, ejecución al precio de ese cierre (en MEXC es exactamente la apertura de *t+1*: BTC cotiza 24/7, comprobado en el Avance 4), valoración al mismo cierre.
- Límites de riesgo (siete), en este orden: dato atrasado (> 36 h) → no se opera; stop loss 5 % / take profit 10 % desde el precio de entrada (fijados al comprar, evaluados al cierre diario) → se vende toda la posición; comprar con posición o vender sin ella → mantener; pérdida diaria > 5 % → sin compras ese día; cierre bajo la SMA20 → sin compras (Avance 5); exposición máxima 100 % del efectivo; nominal mínimo.
- El LLM solo elige entre las acciones posibles; las reglas de riesgo y la configuración no se tocan desde el LLM ni desde la UI.

## Supuestos y límites que conviene tener presentes
- **El modelo no supera al pronóstico cero en TE** (RMSE 0.022435 contra 0.022378). La regla y el filtro SMA20 redistribuyen el riesgo; no hay evidencia de que ganen a comprar y mantener. El agente es un ejercicio de ingeniería del ciclo, no una estrategia rentable.
- **El LLM es de 3 mil millones de parámetros** (`llama3.2:3b`, elegido para que quepa en 6 GB de GPU). Responde con el esquema y cita cifras, pero su razonamiento es flojo (en el ciclo del 28-nov confundió el estimado con el cierre); por eso la propuesta pasa siempre por pydantic y por el riesgo, que son quienes deciden.
- **Ejecución al cierre = apertura siguiente** es un supuesto del §9 y de la práctica, válido para BTC en MEXC (24/7); la comisión 0.10 % y el deslizamiento fijo 0.05 % son supuestos (sin libro de órdenes), y el stop loss y el take profit se evalúan solo al cierre diario, así que el resultado sigue siendo optimista.
- **Paper, nunca órdenes reales**: no hay ruta de órdenes ni clave de MEXC; el simulador solo mueve números en memoria y SQLite.
- **Local IA ya se probó en vivo** el 30-nov-2026 en la red de la Ibero: 2 de 2 propuestas con `qwen2.5-coder:14b` (5,323 y 8,663 ms), TLS verificado con la CA del kit y la clave del `.env` aceptada; evidencia en `docs/evidencia/prueba_localia_ibero.json`. Su replay de 120 días (−1.24 %, `docs/evidencia/comparacion_localia.*`) fue sin fricciones ni stop loss / take profit; no se pudo repetir con fricciones el 1-dic porque el gateway solo responde desde la red de la Ibero. Desde casa sigue sin responder porque es una IP de la red de la escuela (`docs/evidencia/prueba_localia_desde_casa.json`); en las pruebas automatizadas se cubre con transporte simulado. El 14B también razonó mal el signo del estimado (propuso comprar con −0.319 %), así que la decisión la siguen tomando la validación y el riesgo.
- La comparación del §16 es **replay sobre 120 días** (una sola trayectoria), con comisión 0.10 %, deslizamiento 0.05 %, SL 5 % y TP 10 %: sirve para ver qué hace cada estrategia con el mismo riesgo y los mismos costos, no para afirmar que una es mejor.
