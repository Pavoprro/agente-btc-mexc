# Los nueve escenarios de error del §15: cómo se provocan, cómo se detectan y qué hace el agente

El protocolo pide demostrar nueve fallas con respuesta correcta. Este documento dice, para cada una, cómo ocurre en la vida real,
en qué módulo y función la detecta el backend, qué hace (la respuesta que exige el §15), dónde queda registrada en SQLite y qué
prueba de `backend/tests/` la cubre. La salida real del script que las provoca de corrido y sin red está en
[`docs/evidencia/errores.md`](evidencia/errores.md) (y `errores.json`); se regenera con:

```bash
cd backend && PYTHONUTF8=1 ./.venv/Scripts/python -X utf8 demostrar_errores.py     # sale con código 0 solo si los nueve dan OK
```

El script usa el mismo código que corre en vivo (`Agente.ciclo()`, `velas_cerradas()`, `ProponenteOllama`, `crear_app()`) con velas
reales de la serie auditada; MEXC y el LLM se simulan con `httpx.MockTransport`, "Ollama detenido" apunta a un puerto cerrado de
localhost y cada escenario tiene su propia base SQLite (en memoria o en un archivo temporal). No toca `datos/agente.db` ni `.env`.
La prueba `tests/test_errores.py::test_los_nueve_escenarios_del_15_dan_ok` corre los nueve dentro de pytest.

## Resumen

| N.º | Escenario | Lo detecta | Respuesta del agente | Queda en SQLite | Prueba |
|---|---|---|---|---|---|
| 1 | API de MEXC sin respuesta o con límite (429) | `mexc.descargar()` (3 intentos, espera 0.5 / 1 / 2 s) → `ErrorDatos` | no se decide; `ciclo()` termina sin tocar la cuenta; la API responde **503** | `errores` tipo `datos` | `test_mexc.py::test_reintenta_y_luego_falla_si_mexc_no_responde`, `test_api.py::test_503_sin_dato` |
| 2 | Dato atrasado | `mexc.validar()` (antigüedad > 36 h) → `ErrorDatos`; segunda barrera `riesgo.evaluar()` regla 1 | no se decide (capa 1); si llegara, **mantener** con bloqueo `dato_atrasado` (capa 2) | `errores` tipo `datos` / `ciclos` con bloqueo `dato_atrasado` | `test_mexc.py::test_detecta_dato_atrasado`, `test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores` |
| 3 | Ollama detenido | `llm.ProponenteBase.__call__` (`httpx.ConnectError` → `ErrorLlm`); `ciclo.Agente._propuesta` | el ciclo sigue con la regla del Avance 5, fuente **`regla (respaldo)`**; se guarda modelo y tiempo esperado | `errores` tipo `llm` + `ciclos` con fuente `regla (respaldo)` | `test_llm.py::test_ollama_detenido_cae_a_la_regla_y_registra_error_llm` |
| 4 | JSON inválido del LLM | `llm.parsear_propuesta()` (`ValueError`) y `Propuesta` de pydantic (`ValidationError`) en `Agente._propuesta` | respaldo a la regla, fuente `regla (respaldo)`; la acción final siempre es comprar / mantener / vender | `errores` tipo `propuesta_invalida` | `test_llm.py::test_respuesta_fuera_de_esquema_es_propuesta_invalida` (6 casos) |
| 5 | Clave de API incorrecta | `auth.exigir_clave()` (`secrets.compare_digest`) | **401** en toda ruta privada, sin filtrar la clave; nada se ejecuta; `/api/salud` sigue pública | `eventos` tipo `acceso_rechazado` (sin la clave recibida) | `test_api.py::test_todo_lo_privado_exige_clave`, `test_llm.py::test_401_deja_evento_acceso_rechazado` |
| 6 | Saldo insuficiente | `riesgo.evaluar()` regla 6; segunda barrera `paper.Paper.comprar()` → `ErrorPaper` | **mantener** con bloqueo `saldo_insuficiente` (riesgo) o `paper` (simulador); sin orden | `ciclos` con el bloqueo; `errores` tipo `paper` si fue el simulador | `test_ciclo.py::test_saldo_insuficiente_queda_registrado`, `test_paper.py`, `test_riesgo.py` |
| 7 | Evento duplicado (misma vela dos veces) | `Agente.ciclo()` → `registro.ciclo_existe()`; `PRIMARY KEY (fecha_vela)` en `ciclos` | devuelve `duplicado=True` con el ciclo original; ni orden ni cambio de cuenta | nada nuevo (ese es el punto): 1 fila en `ciclos`, 1 en `ordenes` | `test_ciclo.py::test_la_misma_vela_no_se_procesa_dos_veces` |
| 8 | Reinicio del backend | `Agente.__init__` → `registro.cuenta()` y `registro.modo()`; `ciclo_existe()` | cuenta, posición y modo restaurados desde SQLite; la vela ya procesada no se repite; la siguiente sí se encadena | `eventos` tipo `arranque` ("cuenta restaurada de SQLite …") | `test_ciclo.py::test_reinicio_del_backend_restaura_la_cuenta_y_no_duplica` |
| 9 | Botón de detención | `Agente.ciclo()` lee `registro.modo()` (persistido por `detener()`) | `omitido=True`: ni `ciclo()` ni el hilo `Programador` procesan velas hasta `iniciar()` | `estado.modo = 'detenido'`, `eventos` tipo `detenido` | `test_ciclo.py::test_pausar_detener_e_iniciar`, `test_api.py::test_ciclo_y_control_por_api` |

**Recuperación sin duplicados.** La tabla `ciclos` tiene `fecha_vela TEXT PRIMARY KEY` (`registro.py`, esquema): una vela diaria
solo puede tener un renglón. `Agente.ciclo()` pregunta primero `ciclo_existe(fecha)` (`ciclo.py` ~l. 127) y, si dos hilos o dos
clics pasaran esa revisión a la vez, `Registro.guardar_ciclo()` escribe ciclo + orden + cuenta **en una sola transacción**
(`with self.con:`, ~l. 90–108) y devuelve `False` ante el `IntegrityError`, con lo que el segundo ciclo también sale como
`duplicado`. Tras un reinicio, `Agente.__init__` reconstruye el `Paper` con `registro.cuenta()` (efectivo, unidades, costos,
base de compra, operaciones) y el modo con `registro.modo()`, así que ni la posición se pierde ni la vela ya procesada se repite
(escenarios 7 y 8 de la evidencia).

**Bitácora trazable.** Todo lo que pasa queda en cuatro tablas de `datos/agente.db`: `ciclos` (una fila por vela: cierre,
estimado, 22 variables, propuesta y fuente, justificación, acción final y motivo, bloqueos, orden, cuenta, latencia, modelo,
LLM, `llm_ms`, `respuesta_llm`), `ordenes` (origen `ciclo` o `liquidar`), `errores` (`tipo` ∈ {`datos`, `llm`,
`propuesta_invalida`, `paper`, `programador`}, `fecha_vela`, detalle) y `eventos` (`arranque`, `activo`, `pausado`, `detenido`,
`liquidar`, `llm`, `acceso_rechazado`). `GET /api/bitacora?n=…` las devuelve juntas (hasta 500 filas por tabla) y el panel las
muestra; `comparar.py` exporta además `datos/comparacion.csv` y `comparacion_curvas.csv`. Toda fila lleva `creado_utc`.

## 1. API de MEXC sin respuesta o con límite (429)

- **En la vida real:** MEXC está caída, hay un corte de red, o el endpoint público `GET /api/v3/klines` responde `429 Too Many
  Requests` (límite por IP) o un 5xx.
- **Cómo lo detecta:** `app/mexc.py` → `descargar()` (l. 46–72). Un 429 o un 5xx no se acepta como respuesta; una excepción de red
  (`httpx.ConnectError`, `ReadTimeout`…) tampoco. Reintenta `cfg.reintentos` veces (3) con espera creciente `0.5 · 2^i` s y, si agota los
  intentos, levanta `ErrorDatos("MEXC sin respuesta válida tras 3 intentos (…)")`. También rechaza un cuerpo que no sea lista de velas.
- **Qué hace:** `Agente.ciclo()` (`ciclo.py` l. 121–125) atrapa el `ErrorDatos`, lo registra y lo relanza: **no se calculan variables, no se
  llama al modelo ni al LLM y no se toca la cuenta**. El hilo `Programador` lo ignora y vuelve a intentar en la siguiente revisión
  (l. 187–188); `POST /api/ciclo` y `GET /api/pronostico` responden **503** con el motivo (`main.py` l. 86–88 y 105–107).
- **Dónde queda:** `errores` con `tipo = 'datos'` y el detalle ("MEXC respondió 429" o "ConnectError: …"); `fecha_vela` vacía porque no
  hubo vela válida.
- **Pruebas:** `test_mexc.py::test_reintenta_y_luego_falla_si_mexc_no_responde` (3 intentos ante 429), `test_mexc.py::test_reintento_exitoso`
  (503 y luego 200), `test_api.py::test_503_sin_dato`, `test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores` (segunda mitad).

## 2. Dato atrasado

- **En la vida real:** MEXC responde, pero la última vela cerrada tiene más de 36 h (una caché vieja, un reloj mal puesto, un
  servidor que devuelve datos rezagados) o el backend estuvo apagado y al despertar valora con un cierre viejo.
- **Cómo lo detecta (dos capas):** (1) `app/mexc.py` → `validar()` (l. 75–101): descarta la vela aún abierta, exige orden, continuidad
  diaria y precios coherentes, y si la última vela cerrada tiene `antiguedad_h > cfg.max_antiguedad_h` (36 h) levanta
  `ErrorDatos("dato atrasado: …")` (l. 96–99). (2) `app/riesgo.py` → `evaluar()` regla 1 (l. 46–47): el ciclo calcula la antigüedad con su
  propio reloj (`ciclo.py` l. 135–136) y, si supera el límite, la acción final es `mantener` con bloqueo `dato_atrasado`, aunque la
  propuesta haya sido comprar o vender.
- **Qué hace:** en la capa 1, igual que en el escenario 1: no se decide y la API responde 503. En la capa 2 se registra el ciclo con
  `accion = 'mantener'` y sin orden: **nunca se opera con un dato viejo**.
- **Dónde queda:** `errores` tipo `datos` (capa 1) o `ciclos` con `bloqueos = ["dato_atrasado"]` (capa 2).
- **Pruebas:** `test_mexc.py::test_detecta_dato_atrasado`, `test_riesgo.py` (regla de dato atrasado),
  `test_ciclo.py::test_dato_atrasado_no_opera_y_queda_en_errores`.

## 3. Ollama detenido

- **En la vida real:** el servicio de Ollama no está corriendo (se cerró, la máquina se reinició), escucha en otro puerto, o
  tarda más de `llm_timeout_s` (60 s) porque el modelo se está cargando; también si el modelo no está instalado (404).
- **Cómo lo detecta:** `app/llm.py` → `ProponenteBase.__call__` (l. 164–177): cualquier `httpx.HTTPError` (`ConnectError`, `ReadTimeout`…)
  se convierte en `ErrorLlm` **con la latencia medida**; un 404 de Ollama se traduce a "modelo no instalado: corre `ollama pull …`"
  (l. 223–226) y otro 4xx/5xx a `ErrorLlm` (l. 179–181). `ErrorLlm` no hereda de `ValueError` a propósito. En el ciclo,
  `Agente._propuesta()` (`ciclo.py` l. 82–102) atrapa la excepción en la rama `except Exception` (l. 95–98).
- **Qué hace:** **el ciclo no se detiene**: decide la regla del Avance 5 con `fuente = 'regla (respaldo)'` y una justificación que empieza
  con "Ollama sin respuesta (ConnectError); regla del Avance 5: …"; en la fila del ciclo quedan `llm = 'ollama:llama3.2:3b'`,
  `llm_ms` (cuánto se esperó) y `respuesta_llm = NULL`. `/api/salud` muestra `llm.disponible = false` (sonda `GET /api/version`
  con 2 s de espera, cacheada 60 s).
- **Dónde queda:** `errores` con `tipo = 'llm'`, la fecha de la vela y el detalle (`ErrorLlm: Ollama sin respuesta en … (ConnectError): …`),
  más la fila de `ciclos` con fuente `regla (respaldo)`.
- **Pruebas:** `test_llm.py::test_ollama_detenido_cae_a_la_regla_y_registra_error_llm`, `test_llm.py::test_tiempo_agotado_es_error_llm`,
  `test_llm.py::test_modelo_no_instalado_dice_ollama_pull`, `test_llm.py::test_localia_sin_conexion_es_error_llm` (mismo camino con Local IA).
  En `demostrar_errores.py` se usa un `ProponenteOllama` real apuntando a `http://127.0.0.1:1` (puerto cerrado).

## 4. JSON inválido del LLM

- **En la vida real:** el modelo responde prosa en vez de JSON, un JSON truncado, una lista, un objeto sin `justificacion`, una acción que
  no existe ("apalancar"), o un JSON correcto pero de otra vela u otro símbolo (alucinación).
- **Cómo lo detecta:** `app/llm.py` → `parsear_propuesta()` (l. 109–122): quita vallas ```` ```json ```` si vienen, `json.loads` y exige un
  objeto; si no, `ValueError("JSON inválido: …")`. Luego `Propuesta(**datos)` (`ciclo.py` l. 25–34, esquema cerrado de pydantic:
  `accion` ∈ {comprar, mantener, vender}, `simbolo`, `fecha_vela` con patrón, `justificacion` de 3 a 400 caracteres) levanta
  `ValidationError` ante cualquier desviación. Por último `Agente._propuesta()` (l. 89–90) rechaza una propuesta de otro símbolo u otra
  vela. Las tres caen en la rama `except (ValidationError, ValueError, TypeError)` (l. 92–94).
- **Qué hace:** respaldo a la regla del Avance 5 con `fuente = 'regla (respaldo)'` y justificación "propuesta del LLM inválida
  (ValueError|ValidationError); regla del Avance 5: …". La acción final siempre es una de las tres permitidas y pasa por los mismos
  controles de riesgo. Además, a Ollama se le manda `format = ESQUEMA_PROPUESTA` (l. 21–26) para que, en lo posible, solo pueda
  responder ese objeto.
- **Dónde queda:** `errores` con `tipo = 'propuesta_invalida'`, la fecha de la vela y el motivo exacto (el texto recibido, recortado).
- **Pruebas:** `test_llm.py::test_respuesta_fuera_de_esquema_es_propuesta_invalida` (6 casos: prosa, acción fuera del enum, otra vela, otro
  símbolo, sin justificación, lista), `test_ciclo.py::test_propuesta_externa_invalida_cae_a_la_regla`, `test_llm.py::test_localia_propuesta_valida_con_vallas_json`.

## 5. Clave de API incorrecta

- **En la vida real:** alguien abre el panel sin conocer la clave, la teclea mal, usa una clave vieja tras regenerar el `.env`, o un
  script externo pega a `/api/*` sin cabecera.
- **Cómo lo detecta:** `app/auth.py` → `exigir_clave()` (l. 25–29): toda ruta privada depende de ella (`dependencies=[Depends(exigir_clave)]`
  en `main.py`); si falta `X-API-Key` o no coincide (`secrets.compare_digest`, en tiempo constante) levanta `HTTPException(401)`.
- **Qué hace:** responde **401** con "falta la cabecera X-API-Key" o "clave incorrecta", **sin incluir la clave buena ni repetir la
  recibida**; la ruta no llega a ejecutarse (ningún ciclo, ningún cambio de modo). `/api/salud` sigue siendo pública y no revela secretos.
  La clave vive solo en `backend/.env` (ignorado por git); la UI la pide al usuario.
- **Dónde queda:** `_rechazar()` (l. 15–22) escribe en `eventos` una fila `tipo = 'acceso_rechazado'` con "clave ausente o incorrecta
  en /api/…" (solo la ruta, nunca la clave). Registrar nunca impide el 401.
- **Pruebas:** `test_api.py::test_todo_lo_privado_exige_clave` (8 rutas × sin clave / clave mala), `test_llm.py::test_401_deja_evento_acceso_rechazado`,
  `test_llm.py::test_salud_y_api_llm` (401 en `/api/llm`), `test_llm.py::test_api_cambia_proveedor_y_registra_evento`.

## 6. Saldo insuficiente

- **En la vida real:** después de pérdidas (o con un capital inicial pequeño) el efectivo no cubre el nominal mínimo del par (1 USDT), o
  al redondear la cantidad a 6 decimales hacia abajo la orden se queda por debajo del mínimo.
- **Cómo lo detecta (dos capas):** (1) `app/riesgo.py` → `evaluar()` regla 6 (l. 60–61): si `efectivo × exposicion_max < nominal_minimo`
  la compra se bloquea. (2) `app/paper.py` → `Paper.comprar()` (l. 71–92): calcula la cantidad con `floor` a 6 decimales y, si
  `cantidad ≤ 0` o `monto < nominal_minimo`, levanta `ErrorPaper("saldo insuficiente: …")`; `Agente.ciclo()` lo atrapa (l. 140–145).
- **Qué hace:** acción final **`mantener`**, sin orden: con bloqueo `saldo_insuficiente` si lo frenó el riesgo, o con motivo "orden rechazada
  por el simulador: saldo insuficiente…" y bloqueo `paper` si lo frenó el Paper. La cuenta no cambia y el ciclo queda registrado.
- **Dónde queda:** `ciclos` con `accion = 'mantener'` y el bloqueo; si fue el simulador, además `errores` con `tipo = 'paper'`.
- **Pruebas:** `test_ciclo.py::test_saldo_insuficiente_queda_registrado`, `test_paper.py` (rechazo por nominal mínimo), `test_riesgo.py` (regla 6).

## 7. Evento duplicado (la misma vela dos veces)

- **En la vida real:** el hilo revisa cada 5 min y la vela diaria sigue siendo la misma; el operador aprieta dos veces "Correr un ciclo
  ahora"; dos pestañas del panel; un reintento del navegador.
- **Cómo lo detecta:** `Agente.ciclo()` (`ciclo.py` l. 126–129) pregunta `registro.ciclo_existe(fecha_vela)` antes de calcular nada;
  y, por si dos hilos pasan esa revisión a la vez, `Registro.guardar_ciclo()` (`registro.py` l. 90–108) inserta dentro de una
  transacción contra `fecha_vela TEXT PRIMARY KEY` y devuelve `False` ante `IntegrityError` (`ciclo.py` l. 153–154). Todo el ciclo corre
  además bajo `self.cerrojo` (un `threading.Lock`).
- **Qué hace:** responde `{"duplicado": true, "motivo": "la vela … ya se procesó; no se repite", "ciclo": <el original>}`; **no hay segunda
  orden ni cambio de cuenta**, ni con `forzar=True`. La idempotencia es por vela, no por hora.
- **Dónde queda:** nada nuevo: sigue habiendo una fila en `ciclos` y una en `ordenes` para esa vela.
- **Pruebas:** `test_ciclo.py::test_la_misma_vela_no_se_procesa_dos_veces`, `test_ciclo.py::test_replay_de_mas_de_20_velas_es_idempotente`
  (25 velas, cada una repetida), `test_api.py::test_ciclo_y_control_por_api`.

## 8. Reinicio del backend

- **En la vida real:** se cierra la ventana de `arrancar.bat`, se reinicia la laptop, se actualiza el código; al volver, el agente debe
  seguir con la misma cuenta y posición y no repetir la vela que ya procesó.
- **Cómo lo detecta:** no hay nada que "detectar": el estado nunca vive solo en memoria. `Agente.__init__` (`ciclo.py` l. 38–45) construye
  el `Paper` con `cuenta=registro.cuenta()` (efectivo, unidades, costos acumulados, base de compra, operaciones cerradas y ganadoras,
  `registro.py` l. 58–60), toma el último cierre de `ultimo_ciclo()` y registra el evento `arranque` con el modo y los ciclos previos.
  La vela ya procesada la frena `ciclo_existe()` como en el escenario 7.
- **Qué hace:** la cuenta restaurada es idéntica a la de antes de apagar; el modo (`activo` / `pausado` / `detenido`) se conserva; la vela
  repetida devuelve `duplicado`; la vela siguiente se procesa y el patrimonio se encadena con la posición restaurada
  (`patrimonio = efectivo + unidades × cierre`).
- **Dónde queda:** `estado` (una sola fila con cuenta y modo, actualizada en la misma transacción del ciclo), `eventos` tipo `arranque`
  ("backend arriba; cuenta restaurada de SQLite (modo activo, N ciclos previos)"). Las columnas nuevas del escalón 3 (`llm_ms`,
  `respuesta_llm`) se agregan a bases viejas con `ALTER TABLE` sin perder nada (`Registro._migrar`).
- **Pruebas:** `test_ciclo.py::test_reinicio_del_backend_restaura_la_cuenta_y_no_duplica`, `test_llm.py::test_migracion_agrega_columnas_a_base_vieja`.

## 9. Botón de detención

- **En la vida real:** el operador aprieta *Detener* en el panel (o `POST /api/agente/detener`) porque quiere que el agente deje de operar;
  mientras tanto cierran velas nuevas y el hilo sigue revisando cada 5 min.
- **Cómo lo detecta:** `Agente.detener()` (`ciclo.py` l. 56–58) persiste `modo = 'detenido'` en la tabla `estado` y escribe el evento.
  `Agente.ciclo()` (l. 116–119) lee `registro.modo()` **en cada llamada** y, si no es `activo`, devuelve `{"omitido": true, "motivo":
  "agente detenido: no se procesan velas"}` sin pedir velas ni decidir. El hilo `Programador` (l. 169–190) llama a `ciclo()` cada
  `revision_s` y recibe ese `omitido`.
- **Qué hace:** ni `ciclo()` ni el hilo procesan velas nuevas; la cuenta no cambia; `pausar` hace lo mismo conservando la posición. Solo
  `iniciar()` vuelve a `activo`, y entonces la vela pendiente se procesa una sola vez. `forzar=True` (ruta `POST /api/ciclo?forzar=true`)
  es una orden explícita del operador para un ciclo aislado y no cambia el modo. Como el modo está en SQLite, sobrevive a un reinicio.
- **Dónde queda:** `estado.modo = 'detenido'` y `eventos` tipo `detenido` ("detener: botón de detención; el ciclo no corre hasta volver a
  iniciar"); después, `eventos` tipo `activo` al reanudar.
- **Pruebas:** `test_ciclo.py::test_pausar_detener_e_iniciar`, `test_api.py::test_ciclo_y_control_por_api`,
  `test_ciclo.py::test_un_ciclo_decide_ejecuta_y_registra` (arranca detenido: el primer `ciclo()` sale omitido).
