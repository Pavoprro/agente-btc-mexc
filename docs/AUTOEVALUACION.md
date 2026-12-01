# Autoevaluación del agente contra las dos rúbricas

**Autor:** Juan Pablo Escalera Boites · Ciencia de Datos Aplicada a la Economía · Prof. Rubén Miguel Rodríguez Rangel · Ibero León  
**Fecha:** 1 de diciembre de 2026 · repositorio https://github.com/Pavoprro/agente-btc-mexc (rama `main`, etiqueta `entrega-1dic`)  
**Qué es esto:** lo que pidió el profesor para hoy: cuánto saco de la rúbrica grande (la del protocolo, §16, PDF de la semana pasada) y dónde está la evidencia de cada punto. La rúbrica pequeña (la de Moodle, cinco criterios) la evalúa él; aquí dejo mi lectura para que sea fácil revisarla. Me califico como calificaría a otro: si algo no está, lo digo.

## 1. Rúbrica grande (protocolo §16, 100 puntos)

Regla del protocolo: puntaje completo si cumple y se demuestra, mitad si es parcial, cero si falta o es inválido. Las pruebas se corren con `cd backend && python -m pytest` (94 pruebas, sin red).

| Criterio | Subcriterio | Pts | Lo que hay | Me pongo |
|---|---|---|---|---|
| Integración y modelo | Modelo y escalador versionados | 5 | `backend/modelo/v1/` y `v2/modelo.json` con coeficientes, medias y desviaciones, contrato de variables y huella sha256 de los datos; `test_variables_y_modelo.py` reproduce los RMSE de VA y TE | 5 |
| | Ollama realmente local | 5 | `app/llm.py` contra `http://127.0.0.1:11434`; `/api/salud` reporta versión, modelo, CPU/GPU y última latencia; `docs/evidencia/prueba_ollama_en_vivo.json` | 5 |
| | UI React y TypeScript funcional | 5 | `frontend/` (React 19.3, TypeScript 6.0, Vite 8.3): activo, fecha, pronóstico, variables, propuesta con fuente y justificación, motivo del riesgo, posición, patrimonio, iniciar/pausar/detener/liquidar; capturas en el README | 5 |
| API privada y secretos | Autenticación y rechazo de acceso inválido | 5 | `app/auth.py` (`X-API-Key`, comparación en tiempo constante); cada 401 queda como evento; `test_api.py` | 5 |
| | Secretos solo en servidor | 5 | `.env` ignorado por git, `.env.example` sin valores, clave en `sessionStorage` del panel, nada en `VITE_*`; el LLM nunca ve claves (`test_llm.py`) | 5 |
| Datos MEXC y Paper | Datos de MEXC válidos y fechados | 5 | `app/mexc.py`: vela abierta descartada, orden, continuidad, precios, antigüedad ≤ 36 h, margen de 60 s al cierre; `test_mexc.py` | 5 |
| | Simulador con saldo, costos y precisión | 5 | `app/paper.py`: 50,000 USDT, comisión 0.10 %, deslizamiento 0.05 %, 6 decimales hacia abajo, nominal mínimo, stop loss y take profit escritos en la orden; `test_paper.py`, `test_sl_tp.py` | 5 |
| | Bloqueo de operaciones reales | 5 | no hay cliente ni ruta de órdenes; `/api/salud.paper.ordenes_reales = "deshabilitadas (no existe la ruta)"`; `test_api.py` | 5 |
| Ciclo del agente | Observación, herramientas y propuesta estructurada | 5 | `app/ciclo.py` (`contexto()` con vela, estimado, umbral, señal, SMA20, vol20, cuenta y niveles) y `Propuesta` con esquema cerrado; `test_ciclo.py` | 5 |
| | Validación de acciones | 5 | pydantic sobre la respuesta del LLM (acción en enum, símbolo y vela correctos, justificación acotada); inválida → regla con registro; `test_llm.py` | 5 |
| | Ciclo programado con evidencia | 5 | hilo `Programador` (cada 5 min, una vez por vela, idempotente); en vivo: 24, 28, 29 y 30-nov; 120 ciclos por estrategia en replay identificado como tal (`docs/evidencia/comparacion.json`) | 5 |
| Riesgo y control humano | Límites deterministas | 5 | `app/riesgo.py`: siete reglas en orden fijo (dato atrasado, stop loss/take profit, acción imposible, pérdida diaria, SMA20, exposición, saldo); el LLM no las ve; `test_riesgo.py` | 5 |
| | Iniciar, pausar y detener efectivos | 5 | `/api/agente/{iniciar,pausar,detener,liquidar}` y botones del panel; detener no liquida; `test_ciclo.py` | 5 |
| Errores y persistencia | Nueve escenarios con respuesta correcta | 5 | `backend/demostrar_errores.py` → `docs/evidencia/errores.md` (9 de 9), `test_errores.py`; el escenario 1 además ocurrió en vivo el 30-nov | 5 |
| | Recuperación sin duplicados | 5 | `fecha_vela` como clave primaria, transacción única por ciclo, cerrojo entre hilos; `test_robustez.py`, pruebas de reinicio en `test_ciclo.py` | 5 |
| | Bitácora trazable | 5 | tablas `ciclos` (variables, estimado, propuesta, fuente, justificación, respuesta cruda, acción, motivo, bloqueos, latencias), `ordenes`, `errores`, `eventos`; exportación en `docs/evidencia/agente_export.json` | 5 |
| Evaluación | Comparación sin LLM, con LLM y pasiva | 5 | `app/replay.py` + `comparar.py`: misma ventana de 120 días en TE, mismo Paper, mismos costos; dos LLM (Ollama 3B y Local IA 14B) | 5 |
| | Métricas y límites interpretados | 5 | `docs/INFORME.md` §8: rendimiento neto, drawdown, win rate, operaciones, latencia, rechazadas, salidas por SL/TP; se dice que el modelo no supera al cero y que una ventana es una sola trayectoria | 5 |
| Entrega reproducible | README y configuración sin secretos | 5 | `README.md` (instalación en cinco pasos, versiones exactas, capturas), `backend/.env.example` | 5 |
| | Demostración y evidencia completa | 5 | `docs/EVIDENCIA.md`, `docs/evidencia/` (comparaciones, errores, ciclos en vivo, prueba de Local IA, capturas), `docs/BITACORA.md` | 5 |
| **Total** | | **100** | | **100** |

Donde un revisor estricto podría quitar: en "ciclo programado con evidencia", los ciclos en vivo son cuatro porque la vela es diaria y no la aceleré; los 20 ciclos válidos están en el replay, identificado como tal, que es lo que el protocolo permite. Si eso cuenta como parcial, serían 97.5.

## 2. Rúbrica pequeña (Moodle, 100 puntos, la evalúa el profesor)

| Criterio | Pts | Mi lectura | Me pongo |
|---|---|---|---|
| Interfaz, servidor y seguridad | 20 | UI + API + MEXC integrados, claves protegidas, solo simulación, componentes separados, nueve errores manejados, sin ruta de órdenes reales | 20 |
| Estrategia financiera y control de riesgo | 25 | stop loss 5 %, take profit 10 % y tamaño fijados antes de cada compra; comisión 0.10 % y deslizamiento 0.05 % en resultados; límites justificados (§5) y análisis de rentabilidad, drawdown y consistencia (§8) | 25 |
| Modelo de aprendizaje automático y predicciones | 20 | validación temporal sin información futura y referencia (pronóstico cero), pero **no la supera** en TE y después de costos pierde contra comprar y mantener; está explicado | 15 |
| Integración de IA en las decisiones | 15 | el LLM explica, respeta el riesgo, deja registro completo y se reconstruye cada decisión; respuestas inválidas y caídas manejadas | 15 |
| Reglas de operación: entradas, long/short y salidas | 20 | entrada, solo long justificado, tres salidas, invalidación, mismo código en backtest y en vivo, cumplimiento en simulación | 20 |
| **Total** | **100** | | **95** |

El punto que no alcanzo es el del modelo, y no hay forma honesta de alcanzarlo con esta serie: la práctica lo dice desde el Avance 5.

## 3. Lo que pidió el profesor para hoy y dónde está

1. Cuánto saco de la rúbrica grande: este documento (también en `docs/RUBRICA.md`, con el detalle por subcriterio).
2. La rúbrica pequeña: sección 2, para que la revisión sea rápida.
3. Git actualizado: `README.md` con imágenes de las pantallas (`docs/evidencia/capturas/`) y las versiones exactas de los frameworks (tabla "Versiones exactas"); último commit en `main` y etiqueta `entrega-1dic`.
